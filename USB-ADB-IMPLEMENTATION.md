# WiCam 1.2.1 · USB ADB implementation report

## Included changes

- Added a Windows ADB transport manager that locates `adb`, enumerates physical USB devices, and distinguishes `device`, `unauthorized`, and `offline` states.
- Added three connection modes to the Windows client: **Auto (USB first)**, **USB · ADB**, and **Wi-Fi**.
- USB pairing creates a WiCam-owned TCP forward from the Windows host to the Android service on TCP `8765`.
- The client first requests the stable host port with `adb forward --no-rebind tcp:8765 tcp:8765`. If that port is occupied, it asks ADB to allocate another host port with `tcp:0`.
- Android validates the incoming HTTP `Host` header for pairing. For USB, the returned video, audio, and OBS Browser Source URLs use the loopback origin/host port, not a Wi-Fi address.
- Windows retains ownership of the exact ADB forward and removes only that mapping when the session stops or the app closes. It does not execute `adb tcpip` or `adb forward --remove-all`.
- Preserved Wi-Fi discovery/pairing, MJPEG video, audio streaming, OBS Browser Source, foreground service behavior, and previous Android permission/build fixes.
- Added USB setup/troubleshooting documentation and corrected the remaining microphone status text to mention both Wi-Fi and USB ADB.

## Regression protection

The suite retains checks for Kotlin JVM target DSL, Activity Result permissions, microphone runtime permission, foreground service lifecycle, CameraX preview detach, one-time PIN pairing, OBS Browser Source, previous UI/lint fixes, and Windows stream behavior. Additional tests cover ADB device parsing, unauthorized devices, stable/dynamic port forwarding, exact forward cleanup, USB transport selection, USB UI status, and documentation consistency.

## Local checks run

- `python -m compileall -q windows`: passed.
- `python -m pytest -q windows/tests`: **66 passed**.
- AndroidManifest XML parsing: passed.
- GitHub Actions YAML parsing: passed.
- Static regression scan for old Kotlin/permission/UI mistakes: passed.

## Not yet verified

This environment has no Android SDK/Gradle, physical Android phone, USB cable, or OBS runtime. Kotlin compilation, Android Lint, APK creation, actual ADB RSA authorization, USB streaming, audio, and OBS Virtual Camera therefore still require GitHub Actions and a real-device test. Treat this as a source candidate, not a verified APK release.
