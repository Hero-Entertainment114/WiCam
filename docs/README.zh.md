# WiCam 1.6.6

**将 Android 手机用作电脑的摄像头和麦克风。** WiCam 支持 QR 配对、局域网设备发现、USB ADB 连接、实时预览以及音视频设置。

- 版本：`1.6.6` · Android `versionCode`：`197`
- 下载地址：[GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases)

## 下载包

| 平台 | 文件 | 说明 |
|---|---|---|
| Android | `WiCam.apk` | Android 8.0 或更高版本。Stable 版本已签名。 |
| Windows 10/11 | `WiCam.exe` | x64 桌面程序。 |
| Debian / Ubuntu | `WiCam-1.6.6-Linux-amd64.deb` | 安装程序并添加桌面启动项。 |
| Linux x86_64 | `WiCam-1.6.6-Linux-x86_64.tar.gz` | 便携版本。 |
| macOS Apple Silicon | 始终提供 `.zip`；Runner 磁盘空间充足时提供 `.dmg` | ARM 原生版本。 |
| macOS Intel | 始终提供 `.zip`；Runner 磁盘空间充足时提供 `.dmg` | Intel 原生版本。 |

公开工作流生成的 macOS 安装包默认没有代码签名和公证，除非另行配置签名凭据。Gatekeeper 可能要求在“隐私与安全性”中手动允许。Nightly 版本仅供测试。

## 快速开始

1. 在 Android 手机和电脑上安装 WiCam。
2. 将两台设备连接到同一个可信 Wi-Fi/LAN。使用 USB ADB 时，请开启 USB 调试。
3. 在两台设备上启动 WiCam。
4. 在电脑端点击 **Connect phone** 显示 QR，在 Android 端点击 **Scan QR** 扫描。
5. 确认电脑名称并完成一次性验证。不要批准不认识的设备或证书。
6. 选择摄像头、分辨率、FPS，以及可选的麦克风，然后开始传输。

## 连接模式

- **Wi-Fi/LAN：** 推荐方式，不需要互联网或中继服务器。
- **USB ADB：** 支持 ADB 的 Android 设备可使用此方式。
- **Local WebRTC：** 仅限局域网的实验性视频传输。默认兼容模式仍为 MJPEG。
- **Global Connect：** 本版本尚未提供跨网络 rendezvous/STUN/TURN 连接。

## 隐私与安全

- 配对使用短时邀请、一次性 PIN、绑定 nonce 的验证以及 TLS 证书固定。
- 已信任设备的身份信息保存在当前用户的本地配置目录中。已配对设备的证书发生变化时，需要用户明确批准。
- 桌面端在空闲时自动搜索附近设备，每 15 秒刷新列表。发现设备不会自动批准或自动配对。
- 会话期间监控证书、安装 ID 和响应状态。身份不匹配、连续 4 次健康检查失败，或连续 4 次响应耗时达到 2.5 秒时，会停止媒体并要求用户重新连接。
- Android 会限制连续的无效令牌请求，并可显示安全通知。
- WiCam 不会将视频或音频上传到 WiCam 云媒体存储服务。LAN 模式下媒体仅在本地网络传输；USB ADB 使用 USB 传输。

## 更新与构建

Stable Release 附带包含单调递增 `version_code` 的 `build-info.json`。更新检查优先比较该代码，旧版本发布则回退到 SemVer 比较。构建需要 JDK 17、Android SDK 36、Gradle 8.13，以及桌面端推荐的 Python 3.12。推送到 `main` 或创建 `v1.6.6` 等版本标签后，GitHub Actions 会构建 Android、Windows、Linux 和 macOS 包。Stable 标签必须配置 Android 签名密钥。详细说明见 [CI 配置](CI-RELEASE.md)。

## 故障排除

- 找不到手机：确认两台设备处于同一 LAN，检查防火墙，然后重新搜索。
- QR 已过期：重新生成邀请。QR 只能使用一次。
- 证书变化：先确认实际手机，再决定是否批准。
- USB 未识别：安装 ADB 并在手机上授权 USB 调试。
- WebRTC 无法连接：关闭 Local WebRTC，改用默认传输。

[English README](../README.md) · [OBS 设置](../OBS-SETUP.md) · [安全说明](SECURITY.md)
