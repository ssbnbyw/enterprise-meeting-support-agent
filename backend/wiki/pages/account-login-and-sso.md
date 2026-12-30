---
id: account-login-and-sso
title: 账号登录、单点登录与切换
type: faq
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 账号
- 登录
- SSO
- 单点登录
aliases:
- 登录不上
- 如何切换账号
- 绑定企业账号
- SSO 登录失败
related:
- member-role-and-permissions
- join-meeting-basics
- plan-and-license-management
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页说明个人账号与企业账号的登录方式，以及单点登录（SSO）失败时的排查顺序。账号归属决定可见的企业资源与会议能力。

## 登录方式

- 个人账号可使用邮箱或手机号加验证码/密码登录；企业成员通常通过企业邮箱、扫码或企业 SSO 登录。
- 同一客户端可切换多个账号，但同一时间只有一个账号处于登录状态；切换后会议列表与录制访问范围随之变化。
- 企业强制 SSO 后，普通密码登录可能被关闭；需要由企业管理员在身份提供商侧确认账号状态。

## SSO 与登录异常

- SSO 登录失败多数源于身份提供商侧账号未分配应用、属性映射缺失或会话过期；应联系企业管理员检查配置。
- 提示账号不存在或被停用时，先确认输入的邮箱/域名是否正确，再由管理员核对成员状态。
- 密码重置、绑定手机号等敏感操作必须由账号本人在官方入口完成，客服不能代为修改或查询凭据。
- 角色与权限边界见 [[member-role-and-permissions]]。
