# WiCam

**将 Android 手机变成 Windows 电脑的网络摄像头。** WiCam 也可以把电脑摄像头发送到另一台 WiCam 设备。

[下载最新版本](https://github.com/Hero-Entertainment114/WiCam/releases/latest) · [报告问题](https://github.com/Hero-Entertainment114/WiCam/issues)

## WiCam 功能

- 在 Windows 电脑上实时使用 Android 手机摄像头。
- 通过同一 Wi-Fi 网络，或使用 USB 数据线、Android USB 调试和 ADB 连接。
- 扫描二维码或使用 PIN 完成设备配对。
- 将电脑摄像头和麦克风发送到另一台 WiCam 设备。
- 在电脑上接收手机麦克风音频。
- 选择预览分辨率和帧率，旋转或镜像画面，并保存截图。
- 为支持的视频会话复制 OBS Browser Source URL。
- 不需要视频时使用仅音频模式。
- 界面支持英语、越南语、日语、韩语和简体中文。

## 下载

打开 [WiCam Releases](https://github.com/Hero-Entertainment114/WiCam/releases)。

| 文件 | 用途 |
|---|---|
| `WiCam.exe` | Windows 桌面应用 |
| `WiCam.apk` | 用于正常安装和更新的已签名 Android 应用 |
| `WiCam-debug.apk` | 测试版本；签名不同的已安装应用可能无法直接覆盖更新 |

**Nightly** 是预览版本。日常使用时，请优先选择最新的正式版本标签。

## 安装 WiCam

### Android

1. 将 `WiCam.apk` 下载到手机。
2. 打开 APK，并根据 Android 提示允许从该来源安装应用。
3. 打开 WiCam，并在使用相关功能时授予摄像头和麦克风权限。
4. 首次配对时请保持 WiCam 处于打开状态。

WiCam 目前要求 Android 8.0（API 26）或更高版本。

### Windows

1. 从 Releases 下载 `WiCam.exe`。
2. 将文件保存到可以保留设置和已下载 USB 工具的文件夹中。
3. 运行 `WiCam.exe`。
4. 首次启动时，如果 Windows 询问是否允许 WiCam 在专用网络上通信，使用本地 Wi-Fi 设备发现时请选择允许。

如需从源代码运行，请安装 Python 3.10 或更高版本，运行 `windows/install.bat`，然后运行 `windows/run.bat`。

## 将手机连接到 Windows

### 通过 Wi-Fi 扫描二维码配对

1. 将手机和电脑连接到同一个本地 Wi-Fi 网络。
2. 在两台设备上启动 WiCam。在 Android 上开始摄像头推流，使手机可以被发现。
3. 在 Windows WiCam 的**接收**页中选择**使用二维码连接**。
4. 使用手机上的 WiCam 扫描桌面应用显示的二维码。
5. 检查手机上显示的电脑名称，确认是自己的电脑后再批准。
6. 将手机上显示的一次性验证码与 PC 当前显示的候选码进行比较。PC 最多依次显示四个候选码，每次只显示一个。只有两者完全一致时才选择**匹配**。每个候选码只显示一次。
7. 如果所选连接方式要求 PIN，请输入手机上显示的六位 PIN。

二维码邀请很快过期，而且只能使用一次。它包含连接信息，不包含长期私钥或媒体内容。

### 使用 ADB 通过 USB 连接

1. 在 Android 上启用**开发者选项**和**USB 调试**。
2. 使用支持数据传输的 USB 线将手机连接到 Windows。
3. 解锁手机，并在 USB 调试授权提示中允许这台电脑。
4. 在 Windows WiCam 中选择 **USB · ADB**，选中手机，然后使用六位 PIN 连接。

WiCam 只会为自身连接创建端口转发，不会启用网络 ADB，也不会在手机上安装应用。

### 手动 Wi-Fi 配对

如果无法扫描二维码，请从设备列表中选择手机，并输入 Android 应用中显示的六位 PIN。两台设备必须能够在同一局域网内互相访问。

## 视频和音频控制

- 在 Windows 接收页中选择预览分辨率和帧率。
- 对较旧的手机或拥挤的 Wi-Fi 网络，建议先使用较低分辨率，确认预览稳定后再提高画质。
- 启用**在此电脑播放手机麦克风**以接收手机音频。
- 只需要麦克风音频时，可在 Android 上选择**仅音频**。此模式不会启动摄像头。
- 使用 Windows 的发送页，将电脑摄像头和麦克风共享给另一台 WiCam 设备。

实际可用的分辨率和 FPS 取决于手机摄像头、Android 编码器、Windows 电脑和网络状况。

## OBS Studio

对于支持的视频会话，可从 Windows WiCam 复制 **OBS Browser Source URL**，并粘贴到 OBS 的 Browser Source 中。OBS 使用本地来源时请保持 WiCam 运行。该 URL 仅供当前 Windows 电脑使用，请勿公开分享。

仅音频会话不会提供视频 Browser Source。若要将手机麦克风音频传入 OBS，请在 Windows 中选择合适的播放设备或虚拟音频线，并在 OBS 中捕获该设备。

## 安全和隐私

- 配对使用短时有效的一次性 PIN，以及每个会话独立的可视验证步骤。
- 二维码配对请求必须在手机上明确批准。
- 支持的设备配对流程会固定 TLS 证书。
- 可视验证是人工确认步骤，不能替代 TLS、PIN 或谨慎检查配对请求。
- 不要批准自己未发起的配对请求。不要分享包含有效二维码、PIN 或会话 URL 的截图。
- 当前版本的视频和音频通过本地连接传输。不同网络之间的 Global Connect 尚不可用。

## 故障排查

**Windows 找不到手机**

- 确认两台设备连接到同一个 Wi-Fi，并且网络允许设备之间直接通信。
- 在专用网络中允许 WiCam 通过 Windows Firewall。
- USB 连接时，检查数据线、USB 调试和 RSA 授权状态。

**二维码配对失败**

- 创建新的二维码邀请，并在过期前扫描。
- 检查两台设备上显示的电脑名称和验证码。
- 将 Android 和 Windows 应用更新到兼容版本。

**预览卡顿或冻结**

- 降低分辨率或帧率。
- 靠近 Wi-Fi 接入点，或改用 USB ADB。
- 关闭其他正在使用手机摄像头的视频应用。
- 检查手机是否过热或受到省电模式限制。

**没有麦克风声音**

- 在 Android 上授予麦克风权限。
- 在 Windows WiCam 中选择可用的播放设备。
- 在 OBS 中确认所选 Windows 音频设备已添加为音频来源。

## 当前连接限制

当前版本支持局域网 Wi-Fi 和 USB ADB。不同网络之间的互联网连接、公共中继，以及完整的 Local WebRTC Media Engine 尚未包含在稳定版中。USB Network 是否可用取决于手机和 USB 网络共享实现。

## 语言

- [English](../README.md)
- [Tiếng Việt](README.vi.md)
- [日本語](README.ja.md)
- [한국어](README.ko.md)
- [简体中文](README.zh.md)

---

WiCam 按现状提供。请始终从官方 Releases 页面下载应用。

## 实验性本地 WebRTC

可在同一局域网内试用直接视频传输功能 Local WebRTC。在 Windows 上先运行 `windows/install.bat`，再使用 Python 3.11 或更高版本运行 `windows/install-webrtc.bat`，然后在视频质量设置中启用 **实验性本地 WebRTC（仅限局域网）**。此实验功能只传输视频，音频仍使用 WiCam 现有音频通道。若优先考虑稳定性，请关闭此选项并返回 MJPEG。

目前尚不支持跨互联网连接和 TURN 中继。
