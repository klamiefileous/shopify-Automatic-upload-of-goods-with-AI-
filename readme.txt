1.首先competitor.csv文件用来存放竞争商品的网址，比如amazon里的商品链接
2.通过调用llm (openrouter里的api或者本地部署的ollama来进行分析）
3.大语言模型自动根据竞品商品重新ai生成自己店铺的类似的商品，并导出为csv格式的文件（csv文件的列名是根据shopify官方导入的模版来制定）
4.一键上传至shopify店铺平台，实现一个点击导入就可一小时上传几百条商品信息的功能



注意事项：  首先要下载需要的库
uv pip install playwright
playwright install chromium     这个如果网络安装不了的话就先下载再连接 ：浏览器打开这个链接（用手机热点或换网络试）：
https://cdn.playwright.dev/chrome-for-testing-public/145.0.7632.6/win64/chrome-headless-shell-win64.zip
下载成功后，解压到任意文件夹，比如 D:\playwright-browsers\chrome-headless-shell-win64
然后设置环境变量（CMD 管理员模式）：
set PLAYWRIGHT_BROWSERS_PATH=D:\playwright-browsers
playwright install chromium