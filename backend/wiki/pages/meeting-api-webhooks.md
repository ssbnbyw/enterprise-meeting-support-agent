---
id: meeting-api-webhooks
title: 开放 API 与 Webhook 集成
type: concept
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- API
- Webhook
- 集成
- 开放平台
aliases:
- 开放接口怎么用
- Webhook 回调
- API 权限
- 事件订阅
related:
- account-login-and-sso
- data-retention-and-deletion
- meeting-capacity-limits
source_url: https://meeting.tencent.com/open-api/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/open-api/
---

本页介绍企业会议开放 API 与 Webhook 事件订阅的常见接入步骤与排错方向。API 能力面向具备开发能力的企业管理员，不等同于普通成员功能。

## 接入基本流程

- 企业管理员在开放平台创建应用，获取应用凭证并按需申请会议、录制、成员等接口权限。
- 通过服务端换取访问令牌后调用对应 API；凭证与令牌不得写入前端代码或普通工单描述。
- Webhook 需配置可公网访问的回调地址并验证签名，事件可能重试投递，接收方应保证幂等。

## 常见排错

- 接口返回鉴权失败：检查凭证是否过期、应用是否被停用、接口权限是否已审批、请求时间戳是否偏差过大。
- 收不到 Webhook：检查回调地址可达性、防火墙白名单、签名校验代码与订阅的事件类型；查看平台投递日志定位失败原因。
- 回调重复：属于正常重试机制，应按事件 ID 去重处理。
- 数据删除与保留要求见 [[data-retention-and-deletion]]。
