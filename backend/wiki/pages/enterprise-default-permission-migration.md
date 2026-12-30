---
id: enterprise-default-permission-migration
title: 权限升级后的默认权限变化
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 企业设置
- 权限升级
- 默认权限
- 迁移
aliases:
- 升级后权限变了
- 旧权限怎么转换
- 仅登录成员可查看变成什么
related:
- recording-link-permissions
- recording-share-default-settings
- recording-admin-assignment
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

企业云录制权限升级后，旧版默认权限会自动映射到新版权限选项。

## 自动转换规则

若升级前默认权限为“仅登录成员可查看”，且未开启云录制观看密码，会自动转为“同企业可查看”；若开启了观看密码，则转为“同企业需输入密码查看”。

## 保留与替代选项

“仅参会成员可查看”会保留，其他选项变更为新版权限；若仍想只让参会成员查看，可通过指定用户分享中的“参会成员”实现，指定后参会成员可直接访问，无需审批或密码验证。“获取微信特邀链接的成员可查看”同样保留，也可用指定用户分享中的“微信好友”实现。
