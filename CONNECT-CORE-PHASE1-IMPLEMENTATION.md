# WiCam Connect Core · Phase 1 implementation

**Base source version:** 1.6.4 (`versionCode=12`, unchanged)  
**Scope:** LAN QR pairing prototype, backwards-compatible with the existing PIN path.

## Included

- Shared invite contract in `protocol/WICAM_CONNECT_CORE_V1.md` and JSON Schema.
- Windows identity file with a random installation UUID and friendly host name. It contains no key or credential.
- Windows QR generation and a cancellable pairing dialog.
- Android QR scanning through the Activity Result API, explicit desktop-name approval, certificate fingerprint validation, and a one-use in-memory approval ticket.
- Windows checks the real TLS certificate SHA-256 fingerprint against the QR before proceeding.
- Existing four-choice session challenge remains mandatory.
- New Android TLS routes: `GET /qr/status` and `GET /pair/qr`.
- Existing PIN-based `/pair` flow remains for USB ADB and legacy compatibility.
- Invitation lifetime: 120 seconds. Ticket entropy: 128 bits. Ticket is consumed once.
- QR does not contain PIN, media token, private key, or TURN credentials.

## Flow

1. Windows discovers an Android WiCam instance over the existing LAN discovery protocol.
2. Windows creates a short-lived QR invitation containing the phone's LAN endpoint, TLS fingerprint, desktop installation identifier, and one-time ticket.
3. Android scans the QR, validates that the endpoint and certificate fingerprint belong to this phone, and asks the user to approve the displayed desktop name.
4. Windows confirms approval over the pinned TLS connection.
5. The existing four-choice challenge is completed. Only then can Windows exchange the ticket for the media session URLs.
6. The Android ticket approval is consumed and cannot be reused.

## Current boundaries

- QR mode in this phase is Wi-Fi LAN only. It is not Global Connect and does not traverse NAT or use STUN/TURN.
- USB ADB remains on the pre-existing PIN + four-choice challenge path.
- The desktop UUID is an identifier, not a cryptographic device credential.
- Pending QR invitations and approvals are memory-only. A service restart invalidates them.
- Trusted-device persistence, automatic reconnect, revocation UI, and cross-network signaling are not part of Phase 1.
- The current video transport remains the existing MJPEG/TLS stream. This phase changes pairing, not the media engine.

## Verification performed in the development environment

- `python -m compileall -q windows`: passed.
- `python -m pytest -q windows/tests`: 118 passed.
- QR generation and OpenCV decode round-trip: passed.
- Source ZIP integrity: passed.

Android Gradle build, Android lint, APK installation, and end-to-end pairing on physical devices were **not run** in this environment. The Phase 1 source is a prototype and must not be treated as a verified Android release until those checks pass.

## Manual acceptance test

1. Build and install the Android APK from this source tree on the phone. The phone and Windows PC must be on the same Wi-Fi/LAN.
2. Start WiCam streaming on Android and run `windows/install.bat`, then `windows/run.bat` on Windows.
3. Discover the phone, select its Wi-Fi entry, and click **Kết nối nhanh bằng QR**.
4. On Android select **Quét QR từ WiCam PC**, scan the displayed QR, and approve only if the desktop name is correct.
5. Complete the existing four-choice challenge on Windows by selecting the choice marked on the phone.
6. Confirm that video/audio starts. Try the same QR a second time; it must not grant another session. Wait 120 seconds before scanning a fresh QR; an expired invite must be rejected.
7. Verify that the legacy USB ADB + PIN path still works independently.
