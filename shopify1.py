import os
import re
import time
import json
import requests  # 备用
from bs4 import BeautifulSoup
import csv
import pandas as pd
from playwright.sync_api import sync_playwright

# ====================== 配置 ======================
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "llama3.1:8b"  

OUTPUT_CSV = "shopify_import.csv"

# ====================== 函数 ======================

def fetch_product_page(url):
    """用 Playwright 抓取 Amazon 页面，优化价格清洗防乱码"""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
                timezone_id="America/New_York",
            )
            page = context.new_page()
            
            print(f"正在访问: {url}")
            page.goto(url, timeout=60000, wait_until="domcontentloaded")
            
            # 等产品标题出现
            try:
                page.wait_for_selector("#productTitle", state="visible", timeout=45000)
                print("产品标题加载成功")
            except Exception as e:
                print("标题选择器超时，尝试继续:", e)
                page.wait_for_timeout(5000)
            
            # 标题（取第一个，避免 strict mode）
            title_locator = page.locator("#productTitle")
            title = title_locator.first.inner_text(timeout=10000).strip() if title_locator.count() > 0 else ""
            if not title:
                title = page.title().strip() or "Unknown Title"
            title = title.replace("Amazon.com: ", "").replace("Amazon.com", "").strip()
            
            print("抓取到的标题:", title[:80])
            
            # ------------------- 价格部分加强清洗 -------------------
            price_text = ""
            price_selectors = [
                ".a-price-whole",           # 主价格整数部分
                ".a-price-fraction",        # 小数部分
                ".a-offscreen",             # 隐藏价格（常最准）
                "span.a-price",             # 整体价格容器
                "#corePrice_feature_div .a-offscreen"
            ]
            
            # 尝试多个选择器，优先取最完整的
            for sel in price_selectors:
                locator = page.locator(sel)
                if locator.count() > 0:
                    price_text = locator.first.inner_text(timeout=10000).strip()
                    if price_text and any(c.isdigit() for c in price_text):
                        break
            
            # 如果上面都没抓到，用整个价格区
            if not price_text or not any(c.isdigit() for c in price_text):
                price_block = page.locator(".a-price, #corePriceDisplay_desktop_feature_div")
                if price_block.count() > 0:
                    price_text = price_block.first.inner_text(timeout=10000).strip()
            
            print("原始抓取价格文本:", repr(price_text))  # 用 repr 看隐藏字符
            
            # 强力清洗价格
            # 1. 只保留数字和小数点
            cleaned = re.sub(r'[^0-9.]', '', price_text)
            
            # 2. 处理多个小数点的情况（如 '145.54145.54' → 只取第一个完整数字）
            if cleaned.count('.') > 1:
                # 取第一个小数点前 + 后两位
                parts = cleaned.split('.')
                if len(parts) >= 2:
                    cleaned = parts[0] + '.' + parts[1][:2]
                else:
                    cleaned = parts[0]
            
            # 3. 去掉多余的小数点或尾巴
            cleaned = re.sub(r'\.+', '.', cleaned).strip('.')
            
            # 4. 尝试转 float
            try:
                price_value = float(cleaned) if cleaned else 0.0
            except ValueError:
                price_value = 0.0
                print("价格清洗失败，使用默认值")
            
            price = f"{price_value:.2f}" if price_value > 0 else "24.99"
            print("清洗后价格:", price)
            
            # ------------------- 其他字段（保持原样或稍优化） -------------------
            desc = " ".join([el.inner_text().strip() for el in page.locator("#feature-bullets li, #productDescription").all()])[:800] or "No description found."
            
            images = []
            img_locator = page.locator("img.a-dynamic-image, #landingImage, #imgTagWrapperId img, div#altImages img")
            for img in img_locator.all()[:5]:
                src = img.get_attribute("src") or img.get_attribute("data-old-hires")
                if src and "http" in src:
                    images.append("https:" + src if not src.startswith("https") else src)
            
            specs = "\n".join([row.inner_text().strip() for row in page.locator("#productDetails_techSpec_section_1 tr, #detailBullets_feature_div li").all() if row.inner_text().strip()])
            
            browser.close()
            
            return {
                "title": title,
                "price": price,
                "description": desc,
                "images": images,
                "specs": specs
            }
    except Exception as e:
        print(f"Playwright 抓取失败 {url}: {e}")
        return {"title": "Error", "price": "0", "description": "", "images": [], "specs": ""}

def llm_optimize(raw_title, raw_desc, raw_specs, raw_price):
    context = f"""原始标题: {raw_title}
原始描述: {raw_desc[:600]}
规格: {raw_specs[:400]}
价格参考: ${raw_price}

注意：必须严格基于以上原始产品信息生成！如果原始是铝箔容器/餐盒/Disposable Aluminum Pans，就生成相关标题和描述。禁止生成电子产品、智能音箱、阅读器、Kindle、Echo Dot 等任何无关内容！"""

    title_prompt = f"""{context}

生成一个 SEO 友好的电商标题：
品牌 + 产品类型 + 关键规格 + 2-3 个卖点
最多 85 字符，仅返回标题本身，不要加任何引号、解释、前缀。
"""

    new_title = ollama_call(title_prompt, max_tokens=80)

    desc_prompt = f"""{context}

生成一份专业、吸引人的 HTML 格式商品描述（300~450 字）：
包含以下结构：
<h2>产品亮点</h2><ul><li>...</li></ul>
<h2>规格参数</h2><ul><li>...</li></ul>
<h2>适用场景</h2><p>...</p>
<h2>为什么选择我们</h2><p>...</p>

语言自然、带销售感，仅返回完整的 HTML 代码，不要加额外说明。
"""

    new_desc = ollama_call(desc_prompt, max_tokens=1200)

    return new_title.strip(), new_desc.strip()


def ollama_call(prompt, max_tokens=500, temperature=0.35):
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
            "keep_alive": 600
        }
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=600)
        resp.raise_for_status()
        result = resp.json()
        return result["message"]["content"].strip()
    except Exception as e:
        print(f"ollama 调用失败: {e}")
        return "优化失败"


# ====================== 主流程 ====================== 
# （这里保持你原来的 process_urls_from_csv 函数，只改 fetch_product_page 调用）

def process_urls_from_csv(csv_path):
    data = []
    
    try:
        with open(csv_path, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                url = row.get("url", "").strip()
                if not url or not url.startswith(("http://", "https://")):
                    print(f"跳过无效 URL: {url}")
                    continue
                
                print(f"\n处理竞品: {url}")
                
                product = fetch_product_page(url)
                
                if product["title"] == "Error":
                    continue
                
                print("  标题:", product["title"][:80])
                
                new_title, new_desc_html = llm_optimize(
                    product["title"], product["description"], product["specs"], product["price"]
                )
                
                if "优化失败" in new_title or "优化失败" in new_desc_html:
                    print("  LLM 优化失败，跳过此商品")
                    continue
                
                # 下面是原来的生成 row_data + 多图行逻辑（保持不变）
                handle = re.sub(r'[^a-z0-9-]', '-', new_title.lower())[:100].strip('-')
                if not handle:
                    handle = "imported-" + str(int(time.time()))[-8:]
                
                tags = "disposable, aluminum-container, catering, imported, food-storage"
                vendor = "WANBAO Inspired"
                product_type = "Home & Kitchen > Kitchen & Dining > Food Storage > Food Storage Containers"
                try:
                 price_float = float(product["price"]) if product["price"] else 0.0
                 price = f"{price_float:.2f}" if price_float > 0 else "24.99"
                except (ValueError, TypeError):
                  print("价格转换失败，使用默认值 24.99")
                price = "24.99"                
                main_row = {
                    "Handle": handle,
                    "Title": new_title,
                    "Body (HTML)": new_desc_html,
                    "Vendor": vendor,
                    "Product Category": "",
                    "Type": product_type,
                    "Tags": tags,
                    "Published": "TRUE",
                    "Option1 Name": "",
                    "Option1 Value": "",
                    "Option2 Name": "",
                    "Option2 Value": "",
                    "Option3 Name": "",
                    "Option3 Value": "",
                    "Variant SKU": f"WB-{handle[:12].upper()}",
                    "Variant Grams": "500",
                    "Variant Inventory Tracker": "shopify",
                    "Variant Inventory Qty": "200",
                    "Variant Inventory Policy": "deny",
                    "Variant Fulfillment Service": "manual",
                    "Variant Price": price,
                    "Variant Compare At Price": "",
                    "Variant Requires Shipping": "TRUE",
                    "Variant Taxable": "TRUE",
                    "Variant Barcode": "",
                    "Image Src": product["images"][0] if product["images"] else "",
                    "Image Position": "1" if product["images"] else "",
                    "Image Alt Text": new_title if product["images"] else "",
                    "Gift Card": "FALSE",
                    "SEO Title": new_title,
                    "SEO Description": re.sub(r'<[^>]+>', '', new_desc_html)[:160].strip(),
                    "Status": "active"
                }
                data.append(main_row)
                
                for idx, img_url in enumerate(product["images"][1:], start=2):
                    img_row = {k: "" for k in main_row}  # 全空继承主行
                    img_row["Handle"] = handle
                    img_row["Image Src"] = img_url
                    img_row["Image Position"] = str(idx)
                    img_row["Image Alt Text"] = f"{new_title} - Image {idx}"
                    data.append(img_row)
                
                time.sleep(5)  # 防 Amazon 限流
                
    except FileNotFoundError:
        print(f"找不到文件：{csv_path}")
        return

    if data:
        df = pd.DataFrame(data)
        columns_order = [
            "Handle", "Title", "Body (HTML)", "Vendor", "Product Category", "Type", "Tags", "Published",
            "Option1 Name", "Option1 Value", "Option2 Name", "Option2 Value", "Option3 Name", "Option3 Value",
            "Variant SKU", "Variant Grams", "Variant Inventory Tracker", "Variant Inventory Qty",
            "Variant Inventory Policy", "Variant Fulfillment Service", "Variant Price", "Variant Compare At Price",
            "Variant Requires Shipping", "Variant Taxable", "Variant Barcode",
            "Image Src", "Image Position", "Image Alt Text",
            "Gift Card", "SEO Title", "SEO Description", "Status"
        ]
        available_cols = [col for col in columns_order if col in df.columns]
        df = df[available_cols]
        df.to_csv(OUTPUT_CSV, index=False, encoding='utf-8-sig')
        print(f"\n成功生成 {OUTPUT_CSV} （共 {len(data)} 行）")
    else:
        print("没有成功处理任何产品")


if __name__ == "__main__":
    print("请确保 ollama serve 已经在运行！")
    print(f"使用模型：{OLLAMA_MODEL}\n")
    
    input_csv = "competitor_urls.csv"
    process_urls_from_csv(input_csv)