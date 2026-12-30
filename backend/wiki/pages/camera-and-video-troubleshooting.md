---
id: camera-and-video-troubleshooting
title: 摄像头与视频画面排查
type: faq
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 视频
- 摄像头
- 画面
aliases:
- 摄像头打不开
- 看不到画面
- 视频黑屏
- 摄像头权限
related:
- audio-device-troubleshooting
- mobile-and-desktop-clients
- network-and-proxy-requirements
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页覆盖摄像头无法开启、画面黑屏、卡顿或分辨率异常等问题的排查方法。视频问题通常来自权限、设备占用、带宽或客户端版本。

## 摄像头无法开启

- 检查系统隐私权限是否允许会议客户端访问摄像头；系统升级后权限可能被重置。
- 确认摄像头未被其他软件占用（如视频会议、直播工具或相机应用），关闭占用程序后重新选择设备。
- 外接摄像头请重新插拔并确认驱动正常；在会议设置中切换视频设备后观察预览画面。

## 画面卡顿或模糊

- 画面卡顿首先检查上行带宽与 Wi-Fi 信号，关闭占用带宽的下载或视频应用。
- 分辨率可能因网络状况被自动下调以优先保证流畅；网络恢复后会逐步回升。
- 只有部分成员看不到画面时，可让该成员重新进入会议或切换网络；所有成员均黑屏时请主持人检查是否关闭了视频权限。
- 设备性能不足时关闭虚拟背景或美颜效果；版本过旧请参考 [[mobile-and-desktop-clients]]。
