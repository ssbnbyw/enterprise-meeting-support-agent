---
id: meeting-security-settings
title: 会议安全与防打扰设置
type: policy
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 安全
- 会议设置
- 防打扰
aliases:
- 防止陌生人进入会议
- 会议安全设置
- 如何避免会议被扰
- 入会审批
related:
- meeting-password-and-encryption
- waiting-room-and-host-controls
- meeting-security-settings
- account-login-and-sso
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页汇总主持人可用的会议安全选项，用于避免会议被无关人员打扰或误入。安全策略由会议创建者、企业管理员和会议进行中的主持人分别控制。

## 常用安全开关

- 会议密码：创建会议时设置，或在会中开启并要求新成员输入密码；密码可通过邀请链接附带。
- 等候室：所有成员先进入等候区再由主持人放行，适合外部协作与敏感会议。
- 入会审批与白名单：仅允许企业成员、指定成员或已登录成员加入；外部成员需要审批。
- 锁定会议：会议达到预期参会人数或正式开始后锁定，阻止后续成员加入。

## 权限与边界

- 主持人可在会中修改多数安全设置；已入会成员不会被安全设置自动移出，需要主持人手动移出。
- 企业管理员可以在后台强制默认开启等候室或密码策略，普通成员无法自行关闭。
- 会议被陌生人加入时的处置顺序：移出成员、锁定会议、检查入会链接或会议号是否外泄、必要时重置链接并通知参会者。密码与加密细节见 [[meeting-password-and-encryption]]。
