---
id: member-role-and-permissions
title: 企业成员角色与权限边界
type: policy
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 成员
- 角色
- 权限
- 管理员
aliases:
- 普通成员能做什么
- 管理员权限区别
- 联席主持人权限
- 角色分配
related:
- account-login-and-sso
- plan-and-license-management
- enterprise-admin-role
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页梳理企业内常见角色及其能执行的操作边界，避免把管理员能力误认为普通成员可用。不同版本的角色名称可能略有差异，但权限分层原则一致。

## 常见角色

- 普通成员：发起或加入会议、查看被分享给自己的录制、管理自己的个人设置。
- 会议创建者/主持人：管理本人创建的会议及其录制分享与删除；是否可管理他人录制取决于企业设置。
- 联席主持人：由主持人在会中指定，可协助管理参会者与聊天，但不能修改企业级策略。
- 企业管理员：配置企业默认会议与录制策略、成员与席位、审计与集成；不能默认替代成员审批每个文件级分享申请。

## 权限判断原则

- 先看操作对象归属（个人资源还是企业资源），再看角色是否被企业策略授权。
- 企业后台的默认策略只对之后新建的资源生效；历史资源是否跟随取决于迁移规则与版本。
- 客服和知识助手不能绕过权限授予访问；需要提权时应按审批流程由有权角色处理，参见 [[enterprise-admin-role]]。
