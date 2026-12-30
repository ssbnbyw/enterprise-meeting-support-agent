---
id: transcript-view-permission
title: 查看录制转写的权限
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 转写
- 权限
- 安全设置
aliases:
- 看不到转写
- 有录制但没转写
- 允许成员查看录制转写
related:
- recording-security-settings
- transcript-availability
- recording-link-permissions
source_url: https://meeting.tencent.com/support/topic/2070/index.html
sources:
- title: 如何分享云录制
  url: https://meeting.tencent.com/support/topic/2070/index.html
---

能打开云录制不代表能看到转写：分享安全设置中有单独的“允许成员查看录制转写”开关，它可能限制转写内容的展示。

## 常见组合

- 用户可以播放录制，但转写区域为空：先检查分享安全设置是否允许成员查看录制转写。
- 用户无法打开录制：属于分享权限或链接问题，分别参考 [[recording-link-permissions]] 与 [[recording-link-expiry]]。
- 所有人都看不到转写：更可能是会议未开启转写或转写尚未生成。

## 处理建议

请创建者或云录制管理员核对分享安全设置；若是企业统一关闭了转写展示，普通成员无法通过个人设置恢复，需要管理员处理。
