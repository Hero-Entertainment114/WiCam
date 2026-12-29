# WiCam 1.2.1 · Performance / Background / OBS output fixes

## Video stutter and freeze

- Switched from `cv2.VideoCapture` to direct multipart MJPEG parsing.
- Windows reads every JPEG payload but only decodes frames needed for its lightweight preview (maximum 15 FPS). OBS Browser Source receives the stream directly and independently.
- Added a single-frame Tk queue and preserved reconnect backoff.
- Android uses a CameraX ResolutionSelector with 16:9 preference and closest-lower-first fallback. Default source is now 640×360 at 20 FPS; higher presets are available.
- Android now skips JPEG encoding when there is no connected `/video` client.
- Reuses the NV21 scratch array and JPEG output buffer on the single camera executor to reduce per-frame allocations.
- HTTP video clients use TCP_NODELAY and a bounded 64 KiB send buffer to reduce packet coalescing and queue growth.

## Background reliability

- Activity `onStop()` only detaches the Preview surface. It does not stop the started foreground service.
- Service preserves the CameraX Preview/ImageAnalysis graph when Activity moves to Home. It reconnects only the UI surface and avoids unbind/rebind on every app return.
- Foreground notification opens WiCam when tapped and retains an explicit Stop action.
- CPU/Wi-Fi locks are held only while streaming and released on stop/destroy.
- OBS Browser Source retries the MJPEG endpoint after a dropped connection.
- Pairing refreshes the phone's LAN address before issuing a new URL.

## OBS and multi-app output

- Removed the direct `pyvirtualcam` writer path. OBS Virtual Camera is created and owned by OBS.
- WiCam provides a clean, token-protected Browser Source page. Add it in OBS Sources → Browser, then click Start Virtual Camera.
- Discord, TikTok LIVE Manager, Zoom, Meet, Teams and apps with webcam selectors can choose OBS Virtual Camera. Zalo PC and Messenger support depends on the app/browser version and available camera selector. Mobile versions cannot use a Windows virtual camera.
- Android's Copy URL button now copies the OBS Browser Source page, and Windows can accept either that root URL or the raw `/video` URL.

## Regression protections

`windows/tests/test_source_regressions.py` guards against recurrence of previously fixed issues:

- Kotlin JVM target must use typed `compilerOptions`.
- Android permission flow must use Activity Result APIs.
- Microphone permission must be checked directly before `AudioRecord` creation.
- Activity `onStop()` must not stop the streaming service.
- Preview detach must not call `unbindAll()`.
- Live frame encoding must be gated by video clients.
- OBS Browser Source retry must remain present.
- The Windows client must not reintroduce `pyvirtualcam` or `cv2.VideoCapture`.
- Foreground service types and `stopWithTask=false` must remain declared.

## Verification

- `python -m compileall -q windows`: passed.
- `python -m pytest -q windows/tests`: **24 passed**.
- Android Manifest XML: parsed successfully.
- GitHub workflow YAML: parsed successfully.
- Static regression sentinels: passed.

Not verified in this environment: Android Kotlin/Gradle compilation, Android Lint, real phone camera behavior while screen is off, OEM battery management, OBS Browser Source decoding, OBS Virtual Camera driver installation, and app-by-app webcam compatibility. GitHub Actions and real devices must verify these before calling this a tested release.
