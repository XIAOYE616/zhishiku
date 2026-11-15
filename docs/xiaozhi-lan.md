# ESP32-S3 小智局域网接入

适配对象：已观察到的小智 2.2.6、bread-compact-wifi-lcd 固件。
第一阶段保留设备固件和唤醒词，仅在配网页面配置本地 OTA 地址。

## 接口

- `/api/xiaozhi/ota/`：校验配对地址和 Client-Id，返回 WebSocket v1 配置。不返回固件下载地址。
- `/api/xiaozhi/ws`：校验独立 Bearer token 和 Client-Id，支持 hello、listen、abort、STT、TTS 和原始 Opus 帧。
- `/api/xiaozhi/health`：查看服务和在线连接数；设备处于空闲且未打开音频通道时可能是 0。

电脑端以 PyAV 解码 Opus 为 16kHz 单声道 PCM，使用现有 SenseVoiceSmall、共享聊天/RAG 和中文 TTS。
返回 16kHz、60ms Opus 音频。自动模式采用能量与持续静音判断，单句最长20秒；环境噪声可能影响结束时间。
网页与设备共用 TerminalState 选中的会话，知识库来源保存在网页消息里。

## 配置

1. 电脑与设备连接同一网络。
2. 执行 `scripts/setup_xiaozhi.py --client-id <实际设备UUID> --server http://<电脑局域网IP>:8005`。
3. 私有配对地址保存在 `hardware/小智连接说明.txt`；将其中地址填写到设备配网页面的自定义 OTA 地址。
4. 启动 `scripts/start.ps1` 与 `scripts/start_device_bridge.ps1`。
5. 设备重新连接网络后，先读取本地 OTA 配置，再唤醒以建立 WebSocket。

配对密钥及 token 保存在忽略提交的 `hardware/xiaozhi.local.json`，不接受设备指定账号。
电脑IP变化后重新执行配置脚本并更新设备OTA地址。

恢复原服务：配网页面的自定义 OTA 地址恢复为 `https://api.tenclass.net/xiaozhi/ota/`，再重启。

## 验证范围

自动测试覆盖配对校验、Opus往返、共享历史保存和音频返回。
真实硬件接入必须通过串口中本地服务地址、服务端连接日志、实际提问与屏幕/扬声器反馈共同确认。
当前适配层不提供设备端 MCP 工具调用、专用日程布局或摄像头接入。
