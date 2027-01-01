# WiCam security and privacy

## Device identity

Each Android app installation stores a random installation ID in app-private preferences. Its TLS certificate is held by Android Keystore. The desktop records the installation ID and SHA-256 certificate fingerprint after a successful pairing. A network address change by itself is not treated as a new device, because DHCP addresses can change.

If a previously trusted installation presents a different certificate, WiCam pauses the new pairing and asks the user to verify the phone before replacing the stored identity. A different installation ID during an active session is treated as an identity mismatch.

## Session monitoring

The desktop checks the pinned TLS certificate and the Android health endpoint during a paired session. It polls every six seconds. It stops local audio/video output and disconnects after a certificate mismatch, installation identity mismatch, four consecutive failed health probes, or four consecutive health responses taking at least 2.5 seconds. A slow network is treated as an unreliable session, not proof of an attacker, but the media stream is still paused rather than allowed to accumulate stale frames. It does not automatically trust a new certificate or reconnect after a security incident.

The Android receiver rate-limits repeated invalid session-token attempts by source IP and emits a high-priority notification when the threshold is reached. Rate limiting is per source to avoid letting an unauthenticated scanner shut down the camera for all users. Eight invalid-token attempts in a minute from the most recently authenticated peer trigger a security alert and a camera safety stop; unrelated unauthenticated sources are blocked and reported without gaining a remote camera kill switch. The desktop only sends a remote quarantine request when the TLS certificate is still pinned and the installation ID has changed; it never sends a session token to a peer presenting a different certificate. Authenticated quarantine requests from the paired desktop stop the Android streaming service.

## Pairing

Use a fresh QR invitation and one-time PIN. QR invitations expire and are single-use. Verify the computer name and the TLS fingerprint/verification challenge before approving. Never share a QR invitation or PIN publicly.

## Local data

Trusted desktop-device records are stored under `~/.wicam-connect/trusted_devices.json` with restrictive file permissions where supported. TLS private keys remain local. WiCam does not operate a cloud service that stores users' video or audio.

## Current limitations

- Global Connect over unrelated networks is not included in this release.
- Local WebRTC is experimental and limited to LAN use.
- macOS packages from the public workflow are not signed/notarized unless configured by the repository maintainer.
- Device identity and connection monitoring do not replace OS firewall, antivirus, or physical-device security.

Report suspected vulnerabilities privately to the repository maintainer rather than posting exploitable details in a public issue.
