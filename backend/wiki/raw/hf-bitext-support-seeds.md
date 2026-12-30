# 原始资料：Hugging Face 公开客服数据集（仅用于越界鲁棒性种子）

- 数据集：`bitext/Bitext-customer-support-llm-chatbot-training-dataset`
- 数据集页面：https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset
- 许可：CDLA-Sharing-1.0
- 用法：通过 Hugging Face datasets-server 的 `/rows` 接口分页采样 600 行，保存 240 行快照到 `backend/app/data/hf_bitext_support_seeds.json`。
- 用途边界：这些是电商/订单/支付等领域的真实客服话语，只用于评估“会议录制与转写支持助手面对领域外真实客服请求时是否诚实拒答并转人工”，不作为会议领域知识，不代表任何线上分布。
- 脚本：`backend/scripts/fetch_hf_support_seeds.py`
