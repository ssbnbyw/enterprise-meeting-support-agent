---
id: recording-storage-location
title: 录制存储位置
type: policy
status: active
version: '2026.12'
effective_from: '2026-09-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 录制
- 存储位置
- 企业存储
aliases:
- 录制存到哪里
- 企业存储
- 混合云存储
related:
- local-vs-cloud-recording
- cloud-storage-capacity
source_url: https://meeting.tencent.com/support/topic/1155/
sources:
- title: 账户设置（企业版）- 录制设置
  url: https://meeting.tencent.com/support/topic/1155/
---

云录制的存储位置可选择云端空间或企业存储，仅对新会议生效，锁定后子部门或成员不能再修改。

## 两种存储位置

云端空间是默认选项。企业存储可将云录制文件存储在企业内服务器上，需要部署混合云本地集群并购置对应服务。若企业使用企业存储，容量与访问管理由企业侧环境决定，不应只按公有云容量规则判断。

## 对排查的意义

若用户看不到录制文件，除权限与处理状态外，还应确认企业是否更改了存储位置设置；该设置只影响之后新发起的会议，已有录制不受影响。
