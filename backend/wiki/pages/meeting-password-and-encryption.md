---
id: meeting-password-and-encryption
title: 会议密码与加密说明
type: concept
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 密码
- 加密
- 安全
- 会议
aliases:
- 会议密码设置
- 会议加密方式
- 密码忘了
- 入会密码
related:
- meeting-security-settings
- meeting-id-and-link
- meeting-security-settings
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页解释会议密码与加密的关系。密码是入会前的身份校验措施，加密是传输与内容保护机制，两者不能互相替代。

## 会议密码如何生效

- 创建者可在预定会议时设置密码，或选择自动生成；部分企业策略要求所有会议必须带密码。
- 修改密码只影响之后尝试入会的成员；已经进入会议的成员不会因改密码被移出。
- 参会者忘记密码时应联系会议创建者或组织者获取，客服无权查看或重置具体会议密码。

## 加密与合规边界

- 会议通信通常采用传输加密，企业版可按管理员策略启用更高等级的加密能力；具体可用范围以企业后台为准。
- 端到端加密能力是否开放取决于版本、会议类型与管理员开关，不能在未核实企业策略时承诺已开启。
- 不要在知识库或工单中记录用户密码；涉及密码泄露疑虑时建议修改会议密码并锁定入会链接。
