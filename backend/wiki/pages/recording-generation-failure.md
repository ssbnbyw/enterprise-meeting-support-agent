---
id: recording-generation-failure
title: 录制生成失败排查
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 录制
- 失败
- 状态
aliases:
- 录制生成失败
- 录制没生成
- 录制失败怎么办
related:
- cloud-recording-processing-status
- cloud-storage-capacity
- enterprise-cloud-recording-switch
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

录制生成失败是指会议结束后系统未能产出可用的云录制文件。

## 需要核实的因素

- 企业或会议是否开启了云录制功能，若云录制被企业关闭则不会生成云录制。
- 企业云端存储空间是否已用满；容量满后新生成的录制等沉淀内容会被拦截。
- 录制资源自身状态是否为生成失败；这种情况下调整分享权限或查看设置无效。

## 处理建议

若确认资源状态为失败，应转交人工排查，不应向用户承诺可以恢复或重新生成。若只是空间容量问题，需由企业管理员清理存储空间，参考 [[cloud-storage-capacity]]。
