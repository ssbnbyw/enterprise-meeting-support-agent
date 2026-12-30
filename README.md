# 企业会议 SaaS 工单处理 Agent

独立个人项目，用合成数据演示企业会议 SaaS 的云录制与转写访问支持流程。它不连接腾讯会议真实 API、内部系统或内部数据，不代表腾讯会议实习交付。

## 本地启动

需要 Python 3.12、Node.js 22 和 Docker Compose。

1. 启动 PostgreSQL：

   ```powershell
   docker compose up -d postgres
   ```

2. 配置后端并初始化数据库：

   ```powershell
   Copy-Item backend/.env.example backend/.env
   cd backend
   uv sync --group dev
   uv run alembic upgrade head
   uv run python -m app.services.seed_cli
   uv run uvicorn app.main:app --reload
   ```

   `.env.example` 默认使用 Mock 模型，因此不需要 API key。需使用 OpenAI 兼容服务时，将 `MODEL_PROVIDER` 设为 `openai_compatible`，并配置 `MODEL_BASE_URL`、`MODEL_API_KEY`、`MODEL_CHAT_MODEL` 和 `MODEL_EMBEDDING_MODEL`。

3. 启动前端（另开一个终端）：

   ```powershell
   Copy-Item frontend/.env.example frontend/.env
   cd frontend
   npm install
   npm run dev
   ```

   打开 `http://localhost:5173`。初始化命令会创建合成工单并索引七份带来源和版本的规则快照。

## 演示流程

主入口是用户自助对话。首页可直接提问或选择示例问题；会话和消息保存在数据库，并在浏览器中记住当前会话。知识检索有结果时会展示文档来源和版本。用户选择“仍未解决？创建工单”后，可检查并编辑标题、描述、类别、紧急程度和会议号，再确认提交。取消或未确认不会写入工单；同一会话重复确认会返回原工单。

切换到“支持工作台”可查看工单队列、运行诊断，并从关联工单回看用户完整对话和知识引用。

## 对话 API

- `POST /conversations`：创建会话
- `GET /conversations/{conversation_id}`：恢复会话与消息
- `POST /conversations/{conversation_id}/messages`：发送一轮消息并检索知识
- `POST /conversations/{conversation_id}/draft`：从对话生成待确认草稿
- `PATCH /conversations/{conversation_id}/draft`：保存用户编辑
- `POST /conversations/{conversation_id}/confirm`：携带确认凭证和 `Idempotency-Key` 创建工单

## 演示流程

- 选择“无法访问会议内容”启动诊断。工作流会按当前缺项逐步询问申请人、会议号、目标内容类型和具体资源；每次提交都会恢复同一条 AgentRun，并在信息补齐后继续检索规则与检查访问策略。
- 选择“会议没有转写内容”可看到针对资源状态的诊断、知识库命中片段、公开来源、规则版本和建议回复。
- 选择“无法查看项目复盘录制”可体验同企业访问申请和授权成员审批；只有后端策略选出的创建者或指定主持人可以审批。
- 诊断完成后可审阅建议，并将工单标记为已解决；工作流会同步更新队列状态。

## 检查

```powershell
cd backend
uv run pytest -q
cd ../frontend
npm run build
```

## 项目边界

后端按 API、workflow、policies、tools、retrieval、providers、services 和 models 分层；前端按工单、Agent 运行和共享 API 模块拆分。腾讯会议业务细节仅根据公开帮助文档抽象为通用模拟策略，不宣称复刻任何内部流程。
