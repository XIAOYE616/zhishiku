# ESP32-S3 手机控制固件

这块固件让 ESP32-S3 成为手机的一只「USB 键鼠」：

```
电脑 8002 工作台 ──Wi-Fi/TCP 8891──▶ ESP32-S3 ──USB HID──▶ 安卓手机
        └──────────── ADB 截图（无线调试）───────────────▶ 手机
```

板子只负责「动手」，截图和 AI 决策都在电脑上。因此手机需要同时开启**无线调试**，板子插在手机上时电脑仍能通过 Wi-Fi 抓图。

## 接线与前置条件

1. 使用 S3 的**原生 USB 口**（不是 UART/CH340 口）连接手机 OTG 口，由手机供电。
2. 手机开启「开发者选项 → 无线调试」，在电脑上 `adb pair` / `adb connect`。
3. 电脑与 S3 在同一 2.4GHz Wi-Fi；电脑防火墙放行 TCP 8891（可运行 `scripts/allow-phone-link.ps1`）。
4. 手机开启「指针/辅助功能」相关设置（不同品牌名称不同），关闭指针加速可提高精度。

## 编译与烧录

```bash
pip install platformio
pio run -d hardware/esp32s3_phone
pio run -d hardware/esp32s3_phone -t upload
pio device monitor -b 115200
```

或者用 VS Code 的 PlatformIO 插件打开 `hardware/esp32s3_phone`。

## 配置

先将 `include/config.example.h` 复制为 `include/config.h`，再填写本机配置。`config.h` 不提交到 Git。

| 宏 | 说明 |
|---|---|
| `WIFI_SSID` / `WIFI_PASSWORD` | 电脑所在的 2.4GHz Wi-Fi |
| `SERVER_HOST` | 电脑的局域网 IP，**不能写 127.0.0.1** |
| `SERVER_PORT` | 默认 8891，与 `.env` 的 `PHONE_LINK_PORT` 一致 |
| `LINK_TOKEN` | 复制 `hardware/phone.local.json` 里的 `token` |
| `HID_MAX_X` / `HID_MAX_Y` | 指针从屏幕一侧移动到另一侧所需的相对步数 |

`HID_MAX_X/Y` 需要实测：在工作台手动发几次 `swipe`，从最左拖到最右，观察指针实际落点，按比例调整；默认值只适用于 1080×2400、默认指针速度。

## 协议

见 `docs/手机控制-实现与验收.md`：hello → action → ack，坐标统一 0-1000，服务端 8 秒未收到 ack 记失败且不重放。

## 已知限制

- 只支持可打印 ASCII 输入；中文需要手机安装 ADBKeyboard 并改用 ADB 控制器。
- 每次点击前都会「撞边归零」，单步约 1-3 秒，比 ADB 慢，但更接近真人操作。
- 指针精度受手机指针速度和加速度影响，首次使用必须校准。
- 固件骨架未在 CI 中编译；首次上板可能需要根据你的 S3 型号调整 `board` 与分区。
