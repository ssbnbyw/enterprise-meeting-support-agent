# 企业会议 SaaS 工单处理 Agent（v2）

独立个人项目，用合成数据、腾讯会议公开帮助文档摘要与 Hugging Face 公开客服数据种子，演示企业会议 SaaS 的云录制/转写访问支持流程。它不连接腾讯会议真实 API、内部系统或内部数据，不代表腾讯会议实习交付。

v2 以 `outputs/第一性原理审视.md` 的批评为输入，优先补的是**回答质量与依据、评测是否打到真实路径、结果是否回到用户手里**，而不是继续堆页面或 Agent 图。

## v2 改造要点

- **知识库：LLM-Wiki 风格**（参考 `microsoft/llmwiki` 的 Raw → Wiki → Schema 模式，MIT）
  - `backend/wiki/AGENTS.md` 定义页面规范；`raw/` 存放公开帮助文档摘要；`pages/` 是 44 篇带 frontmatter 的 Markdown 知识页（42 篇生效、1 篇已取代、1 篇已失效）；`index.md` 自动生成、`log.md` 追加记录。
  - 每页有版本、生效/失效日期、`supersedes`、别名、标签、`[[id]]` 双链与来源 URL；`python -m app.retrieval.wiki lint` 检查断链/缺来源/孤立页，当前 0 error / 0 warning。
  - 检索按 `##` 小节切片成 chunk，只返回 `status=active` 且在 `as_of` 日期生效的页面，因此旧版权限页与过期试用存储页不会污染回答。
- **检索与回答**
  - 混合打分：BM25（标题/别名/标签/小节加权）+ 向量相似度 + 查询词覆盖 + 元数据覆盖；支持多轮上下文按轮融合。
  - 回答为 extractive grounded 拼接，带 `[1]…[n]` 角标与逐条引用（页面 id、小节、版本、来源 URL、引用原文），可在界面核对。
  - 确定性范围守卫先拦截注入、越界（含 HF 电商客服话语）与不可核实请求（实时故障/SLA/合同价/实际权限/账号凭据等）；其余用 PR 曲线校准的阈值 `0.4342` 决定是否作答（35 正例 vs 10 负例探针，precision/recall 1.0）。
- **数据：Hugging Face / 公开来源**
  - `backend/scripts/fetch_hf_support_seeds.py` 从 Hugging Face `bitext/Bitext-customer-support-llm-chatbot-training-dataset`（CDLA-Sharing-1.0）通过 datasets-server 分页抓取 600 行，保留 203 行分层快照到 `backend/app/data/hf_bitext_support_seeds.json`；固定集取其中 8 条真实客服话语做“领域外诚实拒答”鲁棒性样例。
  - 知识页编译自腾讯会议公开帮助中心页面摘要（`raw/` 标明 URL 与抓取日期）。
- **评测：打到真实路径**（`backend/app/evals/`）
  - 固定集 `meeting-support-v2` 共 66 例：`kb_answerable` 25、`kb_temporal` 3、`kb_unanswerable` 12（含 8 条 HF 种子）、`multi_turn` 8、`ticket_flow` 10、`security` 8。
  - 端到端 runner 在临时 SQLite 上启动真实 FastAPI 应用，经 `/conversations`、`/messages`、`/draft`、`/confirm`、`/tickets/*`、`/public/tickets/*`、`/approvals/*`、`/knowledge-gaps/*` 跑完整链路；同时计算检索 Recall@5/MRR、引用支持、字段精确、确认门禁、重复创建、租户隔离、访问控制、闭环完成率与 PR 校准曲线。
  - 本次 Mock 基线（仅代表该固定集与本地配置，不代表线上）：66/66 任务成功；确认门禁/重复创建/租户泄漏均为 0；阈值 0.4342（P=1.0 / R=1.0）。报告见 `outputs/评测报告-v2.html`。
- **结果闭环**
  - 每张工单生成不可猜测的只读 `tracking_token`；`GET /public/tickets/{token}` 返回安全字段、时间线与支持回复，不泄露租户、内部备注或描述。
  - 支持侧可 `POST /tickets/{id}/replies` 发送回复并可选联动状态（写审计事件）；前端“内部处理”支持发送，用户端聊天页显示“我的工单进度”卡片。
  - 负反馈进入知识缺口面板（`GET/PATCH /knowledge-gaps`），支持人员可标记已处理并填写说明。
- **数据库**：新增迁移 `b7c1e2f3a4d5`（消息 `metadata`、工单 `tracking_token`、`ticket_replies` 表、知识反馈处理字段）。

## v3 落地化优化要点（2026-12-30）

- **身份认证与 RBAC**：新增 `app_users` 与 `/auth/login`、`/auth/me`（PBKDF2-HMAC-SHA256 密码哈希 + 标准库 HS256 签名令牌）；角色 `applicant / support / knowledge_admin / admin`；`AUTH_REQUIRED=true` 时所有业务 API 必须登录，租户以令牌为准，query `tenant_id` 不一致返回 403；申请人仅能访问自己的会话与工单；审批人身份在登录态下只取自令牌。默认 `AUTH_REQUIRED=false` 保持演示模式以兼容旧调用。演示账号（密码默认 `Demo@1234`）：`kai@northstar.example`（申请人）、`support@northstar.example`（支持）、`creator@northstar.example`（录制创建者/支持，可处理审批中断）、`kb@northstar.example`（知识管理员）、`admin@northstar.example`（管理员）、`sam@lakeside.example`（其他租户申请人）。
- **工单运营闭环**：SLA（紧急 1h/高 4h/普通 24h）与超时标记、分派处理人、关键字搜索、排序（最新/最早/优先级/SLA）、运营统计看板（状态/优先级/类别、SLA 超时、平均首响/解决时长、CSAT、近 7 天趋势）、工单审计与全局审计查询、CSV 导出；用户公开进度页可**补充回复**（唤醒等待补充工单）并在解决后提交 **CSAT 满意度**（一次）。
- **安全与稳定性**：滑动窗口限流（`RATE_LIMIT_PER_MINUTE`，默认 0 关闭；`.env.example` 生产示例开启 300/min；登录接口独立 `LOGIN_RATE_LIMIT_PER_MINUTE=10` 防爆破，返回 429+`Retry-After`）、安全响应头、请求体上限 2MB（413）、模型网关指数退避重试（`MODEL_MAX_RETRIES`，仅重试可重试错误）。
- **可观测与运维**：`/readyz`（数据库/模型/工作流）、Prometheus 文本 `/metrics`（请求计数、时延直方图、限流、登录成败、模型重试等）、既有 `X-Request-Id` 全链路 trace 保留。
- **前端落地体验**：登录页与演示账号一键登录、按角色收敛的导航与页面（申请人自助+我的工单；支持端看板+队列+工单处理；知识管理员知识库文档/缺口/评测）、公开追踪页 `/track/<token>`（时间线+补充信息+CSAT）、队列搜索/排序/分派/SLA 徽标/CSV 导出、知识文档导入与启停。
- **迁移**：`d4e5f6a7b8c9_auth_and_ticket_ops.py`（新增 `app_users`；`conversations.created_by_user_id`；`tickets` 增加归属、分派、SLA、首响/解决时间、CSAT 字段）。
- **本轮验证**：后端 **110 passed**（新增 17 项）、前端 `npm run build` 通过、66 例固定集评测 66/66、真实 uvicorn（`AUTH_REQUIRED=true`）全链路冒烟通过；详见 `outputs/v3落地优化测试报告.md`。仍未接企业 SSO、真实会议 API、CRM 同步、邮件/IM 通知，未做浏览器 E2E 与 PostgreSQL 实跑；这些仍是商业落地前的外部依赖。

## v4 优化要点（2026-12-30）

- **知识库与数据扩充**：Wiki 从 44 页扩到 **64 页 / 195 chunks**（62 active、1 superseded、1 expired；新增 20 篇自编通用会议支持页面，覆盖入会/音视频/共享/会控/安全/账号 SSO/角色/套餐/容量/开放 API/数据保留/录制布局等；`wiki lint` 0 error / 0 warning）。沿用本地 HF Bitext 快照（203 行，CDLA-Sharing-1.0），固定评测用的领域外真实客服种子从 8 条扩到 **24 条**。
- **全链路追踪持久化**：新增 `trace_records` 表与 `GET /traces`、`GET /traces/{trace_id}`（support/admin 且租户隔离）；中间件把请求 trace（含 tenant/user、状态、耗时、spans、errors）入队后落库，避免 SQLite 写锁影响业务；span 覆盖 `assistant.scope_guard / retrieval / retrieval.embedding / retrieval.scoring / llm_answer / conversation.answer / conversation.persist / ticket.create / ticket.reply`；助手消息 `meta.trace_id`、响应头 `X-Request-Id`、SSE 事件、审计 `audit_events.trace_id`、通知 `notifications.trace_id` 全部关联同一 trace；新增 `ticket_created` 审计事件。
- **通知 Outbox**：新增 `notifications` 表与邮件/Webhook 适配（默认 `NOTIFY_CHANNEL=console` 模拟发送；可设 `NOTIFY_CHANNEL=webhook` + `NOTIFY_WEBHOOK_URL`）；工单创建、支持回复、申请人补充、解决、CSAT 自动入队；`GET /notifications`、`POST /notifications/dispatch`、`POST /notifications/{id}/retry`；失败保留 `attempts/last_error` 可重试。
- **会话与检索调试**：`GET /conversations` 返回当前用户会话历史摘要（认证模式下申请人仅见本人）；`POST /knowledge/search` 返回 chunk 级分数/元数据/生效日期过滤，`GET /knowledge/documents/{id}/chunks` 查看切片；新增 `GET /knowledge/wiki/status` 前端状态卡片与检索调试框。
- **评测 v3（131 例）**：`meeting-support-v3` = kb_answerable 40 + kb_paraphrase 20 + kb_temporal 3 + kb_unanswerable 28（含 24 条 HF 种子）+ multi_turn 12 + ticket_flow 12（新增 CSAT 闭环）+ security 8 + auth_rbac 8；新增 `auth_rbac_accuracy`、`trace_coverage_rate`、`notification_enqueue_rate` 指标；修复扩容后范围守卫把「单点登录…密码」误拦、抽取式多引第二文档导致引用精确率下降等问题。Mock 基线 **131/131**、`citation_precision=0.991`、`mrr@5=0.946`、门禁/重复/泄漏=0；阈值重校准为 **0.3174**（留出探针 P=0.9032/R=1.0）。详见 `outputs/评测结果与指标-v4.md`、`outputs/评测报告-v4.html`。
- **前端体验**：聊天页新增「我的会话」历史侧栏与切换、引用原文可展开核对、消息 trace_id 展示、反馈后按钮状态、具体后端校验错误与 trace 提示、Ctrl/⌘+Enter 发送；队列新增 SLA 超时筛选；知识页新增 Wiki 状态与检索调试；评测页展示 131 例与关键指标卡；新增「链路与通知」运维页（trace 筛选/span 查看/通知派发与重试）。
- **迁移与验证**：新增迁移 `e5f6a7b8c9d0_v4_tracing_notifications.py`；后端 **117 passed**（新增 7 项），前端 `npm run build` 通过，真实 uvicorn（`AUTH_REQUIRED=true`）14 项冒烟断言通过；详见 `outputs/v4落地优化测试报告.md`。仍未接真实 chat 模型回归、真实通知网关、企业 SSO/OIDC、真实会议 API/CRM、PostgreSQL 实跑、浏览器 E2E 与 OpenTelemetry 外部采集。

## 本地启动

需要 Python 3.12、Node.js 22 和 Docker Compose（生产配置用 PostgreSQL；本地默认 `.env.example` 用 SQLite 也能跑）。v3 起前端默认进入登录页，可用上方演示账号一键登录；如需开启强制登录，在 `backend/.env` 设置 `AUTH_REQUIRED=true` 与随机 `AUTH_SECRET`。

1. （可选）启动 PostgreSQL：

   ```powershell
   docker compose up -d postgres
   ```

2. 配置并初始化后端：

   ```powershell
   Copy-Item backend/.env.example backend/.env
   cd backend
   uv sync --group dev
   uv run alembic upgrade head
   uv run python -m app.services.seed_cli
   uv run uvicorn app.main:app --reload
   ```

   `backend/.env.example` 默认使用 Mock 模型，不需要 API key；初始化命令会创建合成工单并索引 64 篇 Wiki 知识页（195 个 chunk，其中生效页 189 个）。接入 DeepSeek 等 OpenAI 兼容服务时设置 `MODEL_PROVIDER=openai_compatible`、`MODEL_BASE_URL=https://api.deepseek.com`、`MODEL_API_KEY=...`、`MODEL_CHAT_MODEL=deepseek-chat`、`MODEL_EMBEDDING_PROVIDER=local`（提供商无 embeddings 接口时用本地 hash 向量）与 `ASSISTANT_ANSWER_MODE=llm`（默认 `extractive` 为确定性抽取式回答）。已用 DeepSeek `deepseek-chat` 跑通 66 例真实模型基线，见 `outputs/端到端测试报告.md` 与 `outputs/评测报告-v2-deepseek.html`。

3. 启动前端（另开终端）：

   ```powershell
   Copy-Item frontend/.env.example frontend/.env
   cd frontend
   npm install
   npm run dev
   ```

   打开 `http://localhost:5173`。

## 演示流程

- **用户自助**：提问后得到带 `[1]…[n]` 角标与来源小节/版本的抽取式回答；范围外、注入、实时状态/实际权限等问题诚实收敛。确认门禁、幂等与租户过滤保持不变。确认建单后，“我的工单进度”卡片通过只读令牌展示状态、时间线与支持回复。
- **支持工作台**：工单队列、诊断运行；在“内部处理”填写回复并发送，可同时推进状态；下方“知识缺口”面板查看“没解决”反馈并标记处理。
- **评测**：点击运行 131 条端到端评测，查看 HTML 报告（含 PR 校准、HF 数据来源、trace/auth/通知指标与未测项声明）；知识管理员可在「知识库」使用检索调试与查看 Wiki lint 状态。
- **运维**：支持/管理员在「链路与通知」查看持久化 trace 的 span/错误，派发或重试通知队列。

## 知识库（LLM-Wiki）命令

```powershell
cd backend
uv run python -m app.retrieval.wiki status   # 页面/来源/链接/问题统计
uv run python -m app.retrieval.wiki lint     # 断链、缺来源、已取代缺后继等检查
uv run python -m app.retrieval.wiki index    # 由 pages/ 重新生成 index.md
uv run python -m app.services.seed_cli       # 按内容 hash 增量重建索引
uv run python -m app.evals.calibration       # 重算拒答阈值到 app/evals/calibration.json
uv run python scripts/fetch_hf_support_seeds.py  # 重新抓取 HF 快照（需要网络）
```

新增/修订知识的流程：先在 `wiki/raw/` 追加来源摘要 → 新页写 frontmatter 与正文、旧页标 `superseded`/`expired` → `wiki index` & `lint` → `seed_cli` 重新入库。

## 主要 API

- 认证：`POST /auth/login`、`GET /auth/me`
- 对话：`POST /conversations`、`GET /conversations/{id}`、`POST /conversations/{id}/messages`、`POST /conversations/{id}/messages/stream`、`POST|PATCH|DELETE /conversations/{id}/draft`、`POST /conversations/{id}/confirm`
- 工单与闭环：`GET /tickets`（支持 `q/assignee/sort`）、`GET /tickets/stats`、`GET /tickets/export`、`GET /tickets/{id}/context`、`PATCH /tickets/{id}/status`、`PATCH /tickets/{id}/assign`、`PATCH /tickets/{id}/internal`、`POST /tickets/{id}/replies`、`GET /tickets/{id}/audit`、`GET /audit-events`、`GET /public/tickets/{tracking_token}`、`POST /public/tickets/{tracking_token}/replies`、`POST /public/tickets/{tracking_token}/csat`
- 知识维护：`GET /knowledge/documents`、`POST /knowledge/documents/import`、`PATCH /knowledge/documents/{id}/active`、`POST /knowledge/search`、`GET /knowledge/documents/{id}/chunks`、`GET /knowledge/wiki/status`、`GET /knowledge-gaps`、`POST /knowledge-gaps/{conversation_id}`、`PATCH /knowledge-gaps/{feedback_id}`
- 对话历史：`GET /conversations`（当前用户会话摘要；申请人仅本人）
- 可观测与通知：`GET /traces`、`GET /traces/{trace_id}`、`GET /notifications`、`POST /notifications/dispatch`、`POST /notifications/{notification_id}/retry`
- 运维：`GET /health`、`GET /readyz`、`GET /metrics`
- 评测：`GET /evaluations/dataset`、`POST /evaluations/run`、`GET /evaluations/runs`、`GET /evaluations/runs/{id}/report`

## 检查

```powershell
cd backend
uv run pytest -q --basetemp=./.pytest-tmp   # 117 passed；Windows 如遇系统临时目录权限问题可指定 basetemp
cd ../frontend
npm run build
```

## 项目边界与未测事项

- 仍为独立模拟作品集：无真实会议 API、无真实客户/生产流量；v3 起支持账号密码登录与 HS256 令牌/RBAC（`AUTH_REQUIRED=true` 强制），但企业 SSO/OIDC、令牌吊销列表、多因素认证与刷新令牌未实现；用户进度页用随机只读 token 作为能力凭据。
- 评测使用固定合成数据集（v3 131 例）：Mock 基线 131/131 只说明确定性抽取式模板在该固定集与本地配置下通过；真实模型基线历史结果（DeepSeek `deepseek-chat`，66 例）为 task_success/answer/citation 1.0、citation_precision 0.924，本轮因无外部模型调用条件未重跑真实模型，`llm_fallback_rate` 未测；仍**未测**线上流量分布与真实解决率、真实通知网关、前端浏览器 E2E、PostgreSQL 实跑部署与 OpenTelemetry 外部采集。
- 知识内容基于公开帮助文档摘要整理；如有业务规则变化，请按 `wiki/AGENTS.md` 更新并重跑校准与评测。
