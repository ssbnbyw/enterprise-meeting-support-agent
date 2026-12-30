---
id: audio-device-troubleshooting
title: 音频设备与麦克风排查
type: faq
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 音频
- 麦克风
- 扬声器
- 设备
aliases:
- 听不到声音
- 麦克风没声音
- 别人听不到我
- 音频设备选择
related:
- camera-and-video-troubleshooting
- network-and-proxy-requirements
- mobile-and-desktop-clients
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页给出会议中听不到声音、麦克风无声或回声的通用排查步骤。客服应先区分“本端听不到”与“对方听不到”，再定位设备、系统权限或网络问题。

## 本端听不到声音

- 在会议音频设置中确认扬声器选择了正确的输出设备（耳机、扬声器或蓝牙设备），并取消静音。
- 检查系统音量与会议内音量是否被调到最低；蓝牙耳机需确认已切换到通话模式。
- 若只有某位发言者听不到，请确认对方未静音且其麦克风权限已授权。

## 对方听不到我或声音异常

- 确认会议内麦克风图标未静音，并在系统隐私设置中允许客户端使用麦克风。
- 更换输入设备或拔插耳机后，回到会议设置重新选择麦克风并测试输入电平。
- 出现回声时建议使用耳机、关闭外放或开启系统回声消除；多台设备同时入会且在同一房间也容易产生回声。
- 若所有成员均无声音，应检查是否处于受限网络并参考 [[network-and-proxy-requirements]]。
