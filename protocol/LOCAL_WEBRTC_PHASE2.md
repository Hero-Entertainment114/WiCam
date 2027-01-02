# WiCam Local WebRTC · Phase 2 prototype

## Scope

This prototype adds a direct video-only WebRTC path for peers already paired on the same LAN. It does not add public signaling, STUN, TURN, relay, internet connectivity, or WebRTC audio. The existing local TLS session token and certificate pinning are reused for SDP signaling.

## Android sender

- `LocalWebRtcSender` owns a WebRTC `PeerConnection`, `VideoSource`, and `VideoTrack`.
- CameraX remains the only camera owner. The existing `ImageAnalysis` graph supplies YUV_420_888 frames.
- Frames are copied to I420 buffers and submitted to WebRTC only after ICE reaches CONNECTED/COMPLETED.
- Default WebRTC encoder selection is used, allowing hardware encoder selection where Android exposes one and a software fallback where available.
- The HTTPS server accepts `POST /webrtc/offer?token=...` only after the existing session token check. SDP bodies are capped at 512 KB.

## Windows receiver

- `windows/webrtc_receiver.py` uses optional `aiortc`/PyAV.
- It creates a video-only offer with no public ICE servers, sends SDP over the certificate-pinned HTTPS session, and renders incoming frames through the existing latest-frame queue.
- `windows/requirements-webrtc.txt` pins aiortc 1.18.1. It requires Python 3.11 or newer.
- `windows/install-webrtc.bat` installs the optional dependency without changing the baseline WiCam installation.

## Fallback and limitations

- MJPEG remains the default and compatibility fallback. Local WebRTC is opt-in.
- USB ADB is not a supported WebRTC media path: ADB port forwarding carries TCP signaling but does not tunnel ICE's UDP media path. The desktop detects USB/ADB sessions and selects MJPEG immediately instead of waiting for ICE timeout.
- Audio continues through the existing WiCam audio stream.
- No cross-network route or TURN fallback is configured.
- The aiortc/PyAV receive path is a software decode prototype and may use more CPU than a native Windows hardware decoder.
- The feature must not be marked stable until Android Gradle build/lint, Windows packaging, real-device LAN interoperability, 720p30 sustained tests, reconnect behavior, and resource use are validated.

## Test matrix

1. Same Wi-Fi LAN, Android sender to Windows receiver.
2. Test 640x360, 720p30, then 1080p30 only if stable.
3. Run at least 30 minutes and record FPS, glass-to-glass latency, CPU, RAM, dropped frames, and thermal state.
4. Disable Local WebRTC and confirm the previous MJPEG path remains unchanged.
5. Disconnect/reconnect Wi-Fi and confirm the UI can terminate the old peer cleanly.
