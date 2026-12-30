# 知识库 Schema（LLM-Wiki 模式）

本目录采用 Karpathy 的 **LLM Wiki** 模式，并参考了微软开源项目
[`microsoft/llmwiki`](https://github.com/microsoft/llmwiki)（MIT）的三层结构：
**Raw Sources（人拥有、只读）→ Wiki（编译后的 Markdown 页面）→ Schema（本文件）**。
查询时不在原始长文里做切片检索，而是检索已经编译、互链、带版本与生效期的 Wiki 页面。

## 目录结构

```
backend/wiki/
├── AGENTS.md        # 本文件：页面规范、写入流程与检索约定
├── index.md         # 自动生成的页面目录（按 type 分组）
├── log.md           # 摄取 / 修订日志（追加写）
├── raw/             # 原始资料摘要（只读，带来源 URL 与抓取日期）
└── pages/<id>.md    # 编译后的知识页面，文件名即页面 id
```

## 页面格式

每页由 YAML frontmatter + 正文组成：

```yaml
---
id: same-company-access-request      # 唯一 id，与文件名一致
title: 同企业成员申请访问
type: policy                         # policy | concept | process | faq
status: active                       # active | superseded | expired | draft
version: "2026.12"                   # 内容版本
effective_from: 2026-09-30
effective_to: null                   # 为空表示持续有效
supersedes: []                       # 本页取代的旧页面 id
superseded_by: null                  # 被哪个新页面取代
tags: [录制, 权限, 申请]
aliases: [访问申请, 申请权限查看]      # 用户可能使用的问法
related: [recording-admin-assignment]
source_url: https://meeting.tencent.com/...
sources:
  - title: 如何分享云录制
    url: https://meeting.tencent.com/support/topic/2070/index.html
---
```

正文使用 `##` 二级标题分节，每个小节会成为一个 chunk（chunk 级引用会带小节标题）；
页面之间用 `[[page-id]]` 或 `[[page-id|显示文字]]` 互链，检索时可沿链接做一跳扩展。

## 写入规则

1. `raw/` 只追加，不改写；新增原始资料后运行 `uv run python -m app.retrieval.wiki lint` 检查引用。
2. 规则变化时不要直接覆盖旧结论：把旧页 `status` 改为 `superseded` 并填写 `superseded_by`，
   在新页填写 `supersedes`，两者保留各自的 `effective_from/effective_to`。
3. 有时效的临时策略到期后设为 `expired` 并填写 `effective_to`；检索默认只返回在指定日期仍然生效的页面。
4. 每个页面至少有一个 `source_url`（本演示项目统一指向公开帮助文档），并至少链接一个相关页面。
5. 修改页面后运行 `uv run python -m app.retrieval.wiki index` 刷新 `index.md`，
   再运行 `uv run python -m app.services.seed_cli` 重新入库（内容 hash 变化会自动重建 chunk）。

## 检索约定

- 只检索 `is_active` 且 `status=active`、`effective_from <= as_of <= effective_to` 的页面。
- 每个小节独立成 chunk，chunk 文本去掉 `[[...]]` 标记但保留可读文字；引用包含页面 id、标题、小节、版本、来源 URL。
- BM25（标题/别名/小节标题加权）与向量相似度混合打分；低于校准阈值的查询不引用知识库并诚实收敛。
- 支持一跳链接扩展：当强命中页面的 `related` 中有更具体的页面时，结果里保留链接关系供回答补充，但引用仍以实际命中的小节为准。

## Lint 检查项

- 重复 id / 文件名与 id 不一致
- `related` / `[[...]]` / `supersedes` / `superseded_by` 指向不存在的页面
- 缺少 source_url 或 sources
- active 页面缺少 effective_from；superseded 页面缺少 superseded_by；expired 页面缺少 effective_to
- 孤立页面（没有入链也没有出链）
