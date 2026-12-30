---
id: cloud-recording-processing-status
title: 云录制处理中状态
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 录制
- 状态
- 处理中
aliases:
- 录制一直处理中
- 会议刚结束找不到录制
- 录制还没生成
- 录制处理中
related:
- recording-generation-failure
- transcript-generation-conditions
- cloud-storage-capacity
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

会议结束后云录制需要经过生成与处理，处理完成前可能暂时看不到录制文件。

## 用户会看到什么

录制列表里可能显示处理中，或刚结束的会议暂时没有出现云录制文件。此时通常需要稍后重试，而不是立即判断为权限不足。

## 排查顺序

先确认会议使用的是云录制而不是本地录制，再确认录制状态是否为处理中。若长时间仍停留在处理中，或状态变为失败，应参考 [[recording-generation-failure]] 并转交人工核查，不要承诺具体修复时间。
