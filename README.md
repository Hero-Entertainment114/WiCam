# WiCam

**Turn an Android phone into a webcam for your Windows PC.** WiCam can also send a computer's camera to another WiCam device.

[Download the latest version](https://github.com/Hero-Entertainment114/WiCam/releases/latest) · [Report a problem](https://github.com/Hero-Entertainment114/WiCam/issues)

## What WiCam can do

- Use an Android phone camera as a live video source on a Windows computer.
- Connect over the same Wi-Fi network or through a USB cable with Android USB debugging and ADB.
- Pair devices by scanning a QR code, or use the PIN pairing flow.
- Send the computer's camera and microphone to another WiCam device.
- Receive the phone microphone on the computer.
- Choose a preview resolution and frame rate, rotate or mirror the image, and save snapshots.
- Copy a local OBS Browser Source URL for supported video sessions.
- Use Audio Only mode when video is not needed.
- Select English, Vietnamese, Japanese, Korean, or Simplified Chinese in the interface.
- Try the experimental Local WebRTC video path on the same Wi-Fi network (optional desktop component).

## Downloads

Open the [WiCam Releases page](https://github.com/Hero-Entertainment114/WiCam/releases).

| File | Purpose |
|---|---|
| `WiCam.exe` | Windows desktop application |
| `WiCam.apk` | Android application signed for normal installation and updates |
| `WiCam-debug.apk` | Debug build for testing; it may not install over a differently signed version |

A release named **Nightly** is a preview build. Use the latest versioned release for everyday use when one is available.

## Install WiCam

### Android

1. Download `WiCam.apk` to your phone.
2. Open the APK and allow installation from that source when Android asks.
3. Open WiCam and grant Camera and Microphone permissions when you use those features.
4. Keep WiCam open while pairing for the first time.

WiCam currently requires Android 8.0 (API 26) or later.

### Windows

1. Download `WiCam.exe` from Releases.
2. Save it to a folder where you can keep its settings and downloaded USB tools.
3. Run `WiCam.exe`.
4. On first launch, Windows may ask whether WiCam can communicate on private networks. Allow it when you intend to use local Wi-Fi discovery.

If you prefer to run from source, install Python 3.10 or later and use `windows/install.bat`, then `windows/run.bat`.

For the optional Local WebRTC preview, Python 3.11 or later is required. Run `windows/install-webrtc.bat` after `install.bat`, restart WiCam, then enable **Experimental Local WebRTC (LAN only)** in the video settings. The one-time setup downloads the optional WebRTC components.

## Connect your phone to Windows

### QR pairing over Wi-Fi

1. Connect the phone and PC to the same local Wi-Fi network.
2. Start WiCam on both devices. On Android, start camera streaming so the phone is discoverable.
3. In WiCam for Windows, open **Receive** and choose **Connect with QR code**.
4. Scan the QR code shown by the desktop application using WiCam on the phone.
5. Check the computer name on the phone and approve the request only when it is your computer.
6. Compare the one-time verification code shown on the phone with the candidate shown on the PC. The PC shows up to four candidates, one at a time. Select **They match** only when the codes are identical. Each candidate is shown once.
7. Enter the six-digit PIN shown on the phone if the selected connection flow requests it.

The QR invitation expires quickly and can only be used once. It contains connection information, not your long-term private keys or media.

### USB connection with ADB

1. On Android, enable **Developer options** and **USB debugging**.
2. Connect the phone to Windows with a data-capable USB cable.
3. Unlock the phone and approve the USB debugging authorization prompt.
4. In WiCam for Windows, select **USB · ADB**, choose the phone, and connect using the six-digit PIN.

WiCam only creates a port forward for its own connection. It does not enable network ADB or install apps on the phone.

### Manual Wi-Fi pairing

When QR scanning is unavailable, choose the phone from the device list and enter the six-digit PIN shown in the Android app. Both devices must be reachable on the same local network.

## Use the video and audio controls

- Select a resolution and preview frame rate in the Windows Receive tab.
- Start with a lower resolution on older phones or busy Wi-Fi networks. Increase quality after confirming that the preview is stable.
- Turn on **Play phone microphone on this computer** to receive phone audio.
- Use **Audio Only** on Android when you only need microphone audio. Camera capture is not started in this mode.
- Use the Send tab on Windows to share a PC camera and microphone with another WiCam device.

The available resolutions and frame rates depend on the phone camera, Android encoder, Windows PC, and network conditions. The selected preview settings are not a guarantee that every phone can sustain the same quality.

## OBS Studio

For supported video sessions, copy the **OBS Browser Source URL** from WiCam for Windows and paste it into an OBS Browser Source. Keep WiCam running while OBS uses the local source. The OBS URL is local to the Windows computer and should not be shared publicly.

Audio Only sessions do not provide a video Browser Source. To route phone microphone audio into OBS, select a suitable audio playback or virtual-cable device in Windows and configure OBS to capture that device.

## Security and privacy

- Pairing uses a short-lived, one-time PIN and a per-session visual verification challenge.
- QR pairing requests require explicit approval on the phone.
- TLS certificates are pinned during supported device pairing.
- The visual challenge is a human confirmation step; it does not replace TLS, PIN protection, or safe handling of pairing requests.
- Do not approve pairing requests you did not start. Do not share screenshots containing active QR invitations, PINs, or session URLs.
- Video and audio remain on the local connection in the current release. Global Connect across unrelated networks is not available yet.

## Troubleshooting

**The phone does not appear on Windows**

- Confirm both devices are on the same Wi-Fi network and that the network allows device-to-device traffic.
- Allow WiCam through Windows Firewall on private networks.
- For USB, use a data cable, enable USB debugging, and approve the computer's RSA prompt.

**QR pairing fails**

- Make a new QR invitation and scan it before it expires.
- Confirm the computer name and verification code on both devices.
- Update both the Android and Windows applications to compatible releases.

**The preview stutters or freezes**

- Lower the resolution or frame rate.
- Move closer to the Wi-Fi access point or use USB ADB.
- Close other camera or video applications that may be using the phone camera.
- Check whether the phone is hot or using battery-saving restrictions.

**No microphone audio**

- Grant Microphone permission on Android.
- Select an available playback device in WiCam for Windows.
- For OBS, check that the chosen Windows audio device is included in the OBS audio sources.

## Current connection limits

The normal connection path supports local Wi-Fi and USB ADB. The optional Local WebRTC path is an experimental, video-only LAN prototype and is not the default. It uses the existing paired TLS session for signaling and does not configure public STUN/TURN servers. Windows decoding in this prototype is handled by the optional aiortc/PyAV software media stack, so performance varies by PC. Audio continues to use WiCam's existing audio channel. Internet connectivity between unrelated networks, public relay, and the production hardware-accelerated Windows media engine are not available yet. USB Network availability depends on the phone and its USB tethering implementation.

## Languages

- [English](README.md)
- [Tiếng Việt](docs/README.vi.md)
- [日本語](docs/README.ja.md)
- [한국어](docs/README.ko.md)
- [简体中文](docs/README.zh.md)

---

WiCam is provided as-is. Always download installers from the official Releases page.

USB fallback note: WiCam may use ADB `tcp:0` allocation when the preferred local port is busy, then removes that exact forward on disconnect.
