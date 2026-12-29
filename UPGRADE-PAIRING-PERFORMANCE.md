# WiCam 1.2.1 · Pairing / UX / Performance upgrade

This is a source-candidate update on the existing 1.2.1 line. The version is intentionally unchanged until GitHub Android build, lint, and real-device checks all pass.

## Pairing reliability

- Replaced the two-step pairing callback (`pairingResultProvider` + `pairingProvider`) with one synchronized `exchangePairingCode()` operation. It resolves the LAN IP, validates and consumes the one-time PIN, rotates the PIN, and returns the session URLs together.
- Added an unauthenticated `/health` endpoint that returns only service readiness, not the session token. The Windows client checks this endpoint before submitting the PIN.
- Windows distinguishes network/firewall/IP problems, outdated Android builds without `/health`, and PIN rejection/expiry/lockout.
- Windows validates `paired=true`, host, port, endpoint paths, and equality of the access token across video/audio/OBS URLs.

## UI changes

- Android content is scrollable, uses a fixed camera-preview height, and gives clear PIN instructions beneath the six-digit code.
- Windows preview defaults to 854x480 at 15 FPS to reduce overhead on older integrated graphics. This affects only the desktop diagnostic preview; OBS Browser Source still receives the original MJPEG source directly.

## Video and audio changes

- Added camera-input FPS measurement alongside encoded FPS and JPEG encode time.
- Adaptive quality reduces output FPS and JPEG quality if encoding exceeds its frame budget, or when output FPS falls materially below the requested pace while the camera input remains healthy.
- Added 720p30 and 1080p20 profiles and increased JPEG quality for 540p/720p/1080p presets. The default remains 480p24 as a stability/quality compromise.
- Retained CameraX `STRATEGY_KEEP_ONLY_LATEST`, one-frame desktop preview queue, MJPEG direct parser, and OBS Browser Source output path.
- Retained high-rate PCM microphone capture with supported-rate fallback and bounded audio history.

## Regression protection

The Python test suite checks pairing normalization and endpoint validation, atomic-pair source invariants, explicit health preflight, adaptive FPS metrics, prior Kotlin DSL/API migrations, direct microphone permission checks, background service behavior, OBS routing, and MJPEG receiver behavior.

## Local verification

- Python compileall: PASS.
- Python pytest: 51 passed.
- AndroidManifest XML parse: PASS.
- GitHub Actions YAML parse: PASS.
- Kotlin syntax smoke check: no parser diagnostics were found. The local Kotlin compiler could not resolve Android/AndroidX symbols because Android SDK and Gradle dependencies are not installed here; therefore this is not an Android compilation result.
- APK build, Android lint, background camera behavior, real Wi-Fi pairing, audio fidelity, and OBS/app compatibility remain to be verified by GitHub Actions and on physical devices.
