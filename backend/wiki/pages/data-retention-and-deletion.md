---
id: data-retention-and-deletion
title: 数据保留、导出与删除规则
type: policy
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 数据
- 保留
- 删除
- 合规
aliases:
- 数据保存多久
- 怎么彻底删除
- 导出数据
- 账号注销数据
related:
- meeting-chat-and-files
- meeting-api-webhooks
- recording-recycle-bin
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页说明会议相关数据的保留、导出与删除的一般原则。不同数据类型（录制、转写、聊天、日志）的保留策略不同，且受企业管理员配置与合规要求影响。

## 数据保留

- 云录制、转写、纪要与聊天记录按企业存储策略保留；管理员可设置自动清理周期，到期后可能无法恢复。
- 回收站仅提供有限期限的恢复窗口，超过窗口的文件被彻底清除，详见 [[recording-recycle-bin]]。
- 审计日志与接口调用记录用于安全合规，保留周期通常独立于用户内容数据。

## 删除与导出

- 成员可删除自己有权管理的录制；企业管理员可执行企业级清理，但通常需要二次确认并留存审计记录。
- 删除请求提交后，关联的转写、纪要等派生内容会一并处理；已经分享出去的副本无法由原系统收回。
- 批量导出或合规导出需由企业管理员通过后台或开放 API 申请，普通成员无法导出全企业数据。
- 客服不得承诺“永久删除后仍可恢复”或绕过管理员策略执行删除。
