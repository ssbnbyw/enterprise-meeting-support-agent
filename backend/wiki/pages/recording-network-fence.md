---
id: recording-network-fence
title: 云录制网络围栏
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 录制
- 安全
- 网络
- IP
aliases:
- 网络围栏
- IP 限制
- 仅允许企业内网访问录制
related:
- enterprise-recording-settings
- recording-share-disabled
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

企业可开启云录制网络围栏，仅允许来自指定地址的请求访问云录制。

## 围栏规则

管理员可以填写单个 IP、IP 范围或 CIDR 格式的地址段，同时支持 IPv4 与 IPv6。来自企业内网围栏内的访问请求可以正常使用；来自围栏外的访问请求按配置的限制处理。权限限制可设为“仅禁止下载”或“禁止查看和下载”。

## 排查提示

若用户在企业内网可查看、离开内网后无法查看或无法下载，应优先怀疑网络围栏，而不是分享权限或链接过期。
