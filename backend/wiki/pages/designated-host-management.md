---
id: designated-host-management
title: 指定主持人管理云录制
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 录制
- 管理员
- 主持人
- 企业设置
aliases:
- 指定主持人
- 主持人管理录制
- 默认允许会议指定主持人管理云录制
related:
- recording-admin-assignment
- enterprise-recording-settings
- recording-request-approval-flow
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

企业管理员在企业管理后台的「账户管理 - 账户设置 - 录制设置」中开启“默认允许会议指定主持人管理云录制权限”后，会议创建者预定会议时指定的主持人将成为该场会议的云录制管理员。

## 管理能力

被指定的主持人可以管理该场会议的云录制权限，包括修改成员权限和审批查看申请，效果等同于被创建者设为“可管理”的录制管理员。

## 判断条件

审批资格需要结合企业设置和该场会议的主持人关系判断：企业未开启该开关、或该成员不是本场会议被指定的主持人时，都不具备管理资格。该类能力仅企业账号支持。
