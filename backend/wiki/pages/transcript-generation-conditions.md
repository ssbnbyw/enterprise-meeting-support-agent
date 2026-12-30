---
id: transcript-generation-conditions
title: 转写生成依赖的开关与录制状态
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 转写
- 录制
- 设置
- 开关
aliases:
- 转写生成条件
- 同时开启录制转写
- 文字转写开关
related:
- transcript-availability
- enterprise-recording-settings
- cloud-recording-processing-status
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

转写并不是独立于录制的文件，它依赖录制任务与相关开关。

## 企业侧与录制侧配置

企业后台「录制设置」中，“基础设置”可选择同时录制音频、同时开启录制转写、同时启用智能录制；这些选项只对后续发起的会议生效，锁定后企业成员不能在个人设置中修改。企业账号设置的“文字转写”和“文字转写权限”决定成员或主持人能否开启和关闭文字转写。

## 状态依赖

云录制结束后需要经过处理才会生成转写。若录制状态为处理中或生成失败，转写通常也不会就绪；应先确认 [[cloud-recording-processing-status]] 与 [[recording-generation-failure]]，再判断是否需要转人工。
