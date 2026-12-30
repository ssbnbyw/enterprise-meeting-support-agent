---
id: meeting-id-and-link
title: 会议号与入会链接使用说明
type: concept
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 会议
- 会议号
- 链接
- 入会
aliases:
- 会议号格式
- 入会链接打不开
- 链接无效
- 找不到会议号
related:
- join-meeting-basics
- meeting-security-settings
- recording-sharing-options
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页解释会议号与入会链接的区别、格式以及失效时的排查顺序。会议号用于标识会议，入会链接是在会议号基础上附带入会参数的快捷方式。

## 会议号与链接的区别

- 会议号通常为 9 位数字，展示时分为三段（例如 846-210-375）；输入时可省略连字符，但客服核对时应统一记录为 `000-000-000` 格式。
- 入会链接包含会议标识与来源参数，不能只截取前半段；复制时应完整复制整条链接。
- 会议号可以长期复用（如个人会议室），但每场会议的入会链接与有效期可能不同。

## 链接打不开的排查顺序

- 先确认链接完整、没有换行或中文标点；浏览器打开异常时可改用客户端粘贴会议号入会。
- 确认会议仍在进行且未锁定；主持人锁定会议后会拒绝新成员加入。
- 确认链接是否已过期或被主持人重置；重置后的旧链接立即失效，需要向主持人或组织者获取新链接。
- 登录账号与会议所属企业不一致时，可能被要求切换账号或经过审批，参见 [[account-login-and-sso]] 与 [[waiting-room-and-host-controls]]。
