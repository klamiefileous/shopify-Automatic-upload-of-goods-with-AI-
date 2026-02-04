# shopify-Automatic-upload-of-goods-with-AI-
此项目旨在输入电商竞品链接，利用playwright爬取商品信息，并利用AI大型语言模型进行理解 ，分析，生成属于自己的相似风格的商品信息，导出为csv文件，一键上传至shopify

这个脚本解决的问题：
- 批量抓取竞品商品信息
- 用 LLM 优化标题和描述
- 自动生成 Shopify 可导入 CSV

设计原则：
- 数据不可信 → 强制清洗
- 模型会幻觉 → 强约束 prompt
- 平台规则第一 → CSV 结构对齐
