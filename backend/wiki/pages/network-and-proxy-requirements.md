---
id: network-and-proxy-requirements
title: 网络、代理与带宽要求
type: faq
status: active
version: '2026.12'
effective_from: '2026-12-30'
effective_to: null
supersedes: []
superseded_by: null
tags:
- 网络
- 代理
- 防火墙
- 带宽
aliases:
- 连不上会议服务器
- 网络要求
- 代理导致入会失败
- 带宽不够
related:
- join-meeting-basics
- audio-device-troubleshooting
- camera-and-video-troubleshooting
source_url: https://meeting.tencent.com/support/
sources:
- title: 项目自编会议支持手册（通用会议 SaaS 场景）
  url: https://meeting.tencent.com/support/
---

本页说明会议客户端对网络环境的基本要求以及企业代理、防火墙导致的问题。网络问题通常表现为入会失败、音视频卡顿或频繁掉线。

## 基本网络要求

- 需要能够访问会议服务的媒体与信令地址；企业网络若做出口白名单，需放行对应域名与端口，具体清单以管理员网络策略为准。
- 语音会议占用带宽较低，开启高清视频、共享屏幕或观看云录制需要更高带宽；多人同时参会建议使用稳定的有线或企业 Wi-Fi。
- 丢包与高延迟比单纯带宽不足更容易造成卡顿；可切换到其他网络做对比测试。

## 代理与防火墙

- 需要认证的 HTTP 代理可能导致客户端无法建立媒体连接，应在客户端网络设置中填写正确的代理地址与凭据，或由管理员配置透明代理。
- 强制 HTTPS 解密、端口封禁或仅允许浏览器访问的策略可能阻断客户端；请网络管理员核对放行规则。
- 浏览器入会与客户端入会走不同链路，若浏览器可用而客户端不可用，应重点检查代理与防火墙设置。
