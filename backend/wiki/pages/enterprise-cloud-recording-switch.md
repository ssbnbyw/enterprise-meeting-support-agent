---
id: enterprise-cloud-recording-switch
title: 企业云录制开关对成员的影响
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 企业设置
- 云录制
- 开关
aliases:
- 云录制开关关闭
- 企业关闭云录制
- 成员不能用云录制
related:
- enterprise-recording-settings
- recording-generation-failure
- transcript-not-enabled
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

企业后台录制设置中的“云录制”开关控制全部企业成员能否使用云录制。

## 关闭后的影响

关闭后允许全部企业成员使用云录制的能力失效，全部成员无法使用云录制；文件不会生成在云录制空间。类似地，“本地录制”“上传文件”“新建录制”等开关关闭后所有成员均无法使用对应功能。

## 生效范围与排查

这类开关直接影响新会议能否产生录制，关闭“同时开启录制转写”等基础设置则影响新录制的默认能力，且仅对后续发起的会议生效。若用户反馈整个企业都不能录制，应优先核查管理员是否关闭了开关或企业账户状态是否异常。
