# WiCam 1.6.6

**Use an Android phone as a webcam and microphone for your computer.** WiCam provides QR-based pairing, local network discovery, USB ADB transport, a desktop preview, and audio/video controls.

> Version: `1.6.6` · Android `versionCode`: `197` · Release channel: stable when published from a signed `v1.6.6` tag.

## Downloads

Get installers from [GitHub Releases](https://github.com/Hero-Entertainment114/WiCam/releases).

| Platform | Package | Notes |
|---|---|---|
| Android | `WiCam.apk` | Android 8.0 or newer. Stable releases are signed. |
| Windows 10/11 | `WiCam.exe` | x64 desktop receiver. |
| Debian / Ubuntu Linux | `WiCam-1.6.6-Linux-amd64.deb` | Installs a desktop launcher and app under `/opt/wicam`. |
| Other x86_64 Linux | `WiCam-1.6.6-Linux-x86_64.tar.gz` | Portable PyInstaller build. |
| macOS Apple Silicon | `.zip` (always); `.dmg` when runner disk space permits | Native arm64 build. |
| macOS Intel | `.zip` (always); `.dmg` when runner disk space permits | Native x86_64 build. |

macOS ZIP app archives are always published. DMG disk images are also published when the GitHub runner has enough free disk space; if `hdiutil` runs out of space, the ZIP remains available. macOS packages built by the public workflow are not code-signed or notarized unless signing credentials are configured. Gatekeeper may require you to approve the app in macOS Privacy & Security. Do not install packages from unofficial mirrors.

Nightly releases are marked **Pre-release**. When no Android signing key is configured, the nightly APK is debug-signed and is only intended for testing. Use the latest stable release for normal use.

## Quick start

1. Install WiCam on your Android phone and on your computer.
2. Connect both devices to the same trusted Wi-Fi/LAN, or connect the phone using USB and enable USB debugging for ADB mode.
3. Open WiCam on both devices. Keep the Android camera screen open while pairing.
4. On the desktop, choose **Connect phone** and display the QR invitation. In Android WiCam, choose **Scan QR** and scan it.
5. Check the displayed computer identity and complete the one-time verification prompt. Do not approve a device or certificate you do not recognize.
6. Select the camera, resolution, frame rate, and optional microphone. Start the stream.
7. For OBS, use the local WiCam preview/relay URL or OBS Virtual Camera integration described in [OBS setup](OBS-SETUP.md).

### Connection modes

- **Local Wi-Fi/LAN:** the recommended pairing path. QR pairing and discovery work without a public relay server.
- **USB ADB:** an alternative for supported Android devices. WiCam first reserves its stable local port with `adb forward --no-rebind tcp:8765 tcp:8765`, then falls back to ADB `tcp:0` allocation if that port is already occupied. Authorize the computer on the phone when Android asks.
- **Local WebRTC:** experimental direct Wi-Fi/LAN video transport, not ADB USB. USB/ADB uses MJPEG because the ADB TCP tunnel does not carry WebRTC's UDP media path. If LAN negotiation fails or no video frame arrives, the desktop automatically switches back to MJPEG. Video snapshots are saved from the latest frame in either mode.
- **Global Connect:** cross-network rendezvous/STUN/TURN is not part of this release. Do not expect QR pairing to make two devices on unrelated networks reachable by itself.

## Privacy and security

- Pairing uses a short-lived invitation, a one-time PIN, a nonce-bound verification challenge, and pinned TLS certificate identity.
- The desktop discovers nearby devices automatically while idle and refreshes the list every 15 seconds. Discovery never auto-approves or auto-pairs a new device.
- The desktop stores trusted device identities locally in the current user's WiCam configuration directory. A changed certificate for a previously trusted device requires explicit approval.
- The desktop monitors the peer certificate, installation identity, and response health during a session. A certificate/device mismatch, four failed health checks, or four consecutive health responses slower than 2.5 seconds stops the local media session and requires deliberate reconnection.
- The Android receiver rate-limits repeated invalid-token requests and shows a security notification. Repeated failures from the previously authenticated peer trigger a camera safety stop; unrelated unauthenticated sources cannot remotely shut down the camera.
- Video and audio are not uploaded to a WiCam cloud media-storage service. In LAN mode, media stays on the local network; USB ADB uses the USB transport. Local WebRTC is experimental.
- Use WiCam only on networks you trust. A new certificate, unknown device, or unexpected pairing request should be treated as suspicious until verified.

## Updating

WiCam checks the latest stable GitHub Release. Release assets include `build-info.json`, which contains a monotonically increasing build code. Update checks compare this code first and use semantic version as a compatibility fallback for older releases. This prevents a release with a lower display version but a higher build code from being incorrectly treated as old.

Stable release tags must match the root `VERSION` file and require a configured Android signing keystore. The root `VERSION` and `VERSION_CODE` files are the single source of version metadata for Android and desktop builds.

## Building from source

### Android

Requirements: JDK 17, Android SDK platform 36, Android Build Tools 36.0.0, and Gradle 8.13.

```bash
cd android
gradle --no-daemon :app:assembleDebug
```

The debug APK is written under `android/app/build/outputs/apk/debug/`.

### Desktop

Requirements: Python 3.12 recommended, Tk support, and the packages listed in `windows/requirements-ci.txt` and `windows/requirements-webrtc.txt`.

```bash
python -m pip install -r windows/requirements-ci.txt
python -m pip install -r windows/requirements-webrtc.txt
python -m pip install "sounddevice>=0.5.2" "pyinstaller>=6.10,<7"
python -m PyInstaller --noconfirm --clean --onefile --name WiCam --paths windows windows/pc_client.py
```

For the full platform-specific installer pipeline, push to `main` or create a version tag such as `v1.6.6`. GitHub Actions builds Android, Windows, Linux, and both macOS architectures, runs tests, and publishes the resulting artifacts. Stable tag builds require the Android signing secrets described in [CI and release configuration](docs/CI-RELEASE.md).

## Troubleshooting

- **Phone not found:** verify both devices are on the same LAN, allow WiCam through the desktop firewall, then scan for devices again.
- **QR pairing fails:** create a fresh QR invitation. Invitations expire and are single-use. Confirm the displayed computer identity before approving.
- **Certificate changed:** stop and verify the physical phone. Approve a new certificate only after confirming that you intentionally reinstalled or reset WiCam.
- **USB not detected:** authorize the computer in Android's USB debugging prompt and confirm that ADB is installed.
- **No audio:** select an available desktop output device and grant microphone permission on Android.
- **WebRTC does not connect:** disable Local WebRTC and use the default stream. The current WebRTC mode is experimental and LAN-only.
- **Linux package does not start:** install the dependencies listed by the package manager and launch WiCam from a terminal to view diagnostics.

## Documentation

- [Vietnamese](docs/README.vi.md)
- [日本語](docs/README.ja.md)
- [한국어](docs/README.ko.md)
- [简体中文](docs/README.zh.md)
- [OBS setup](OBS-SETUP.md)
- [CI and release configuration](docs/CI-RELEASE.md)
- [Security and device identity](docs/SECURITY.md)

---

WiCam is provided as-is. Keep your phone and desktop software updated, review pairing prompts, and do not expose the local receiver port to untrusted networks.
