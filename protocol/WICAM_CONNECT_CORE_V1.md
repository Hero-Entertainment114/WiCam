# WiCam Connect Core v1

This contract is used by the QR pairing prototype in Phase 1.

## QR payload

The QR text is `WICAM-CONNECT-V1:` followed by unpadded URL-safe Base64 of compact UTF-8 JSON:

```json
{
  "schema": "wicam.connect.invite",
  "version": 1,
  "ticket": "32 lowercase hex characters",
  "device_id": "SHA-256 fingerprint of the Android TLS leaf certificate",
  "endpoint": {"scheme": "https", "host": "private LAN IP", "port": 8765},
  "tls_fingerprint": "64 lowercase hex characters",
  "desktop": {"id": "persistent random UUID", "name": "human-readable device name"},
  "transport": "wifi",
  "created_at": 0,
  "expires_at": 120
}
```

`ticket` is a random, one-use 128-bit pairing invitation. It expires 120 seconds after creation. It is not a session token, a password, or an authorization by itself. The Android app checks that the invitation names its own certificate fingerprint and one of its current private LAN addresses, then asks the user to approve the desktop name. Approval is kept in memory and is consumed once after a fresh TLS-pinned connection and the existing four-choice challenge.

The desktop independently fetches the TLS certificate and rejects it unless its SHA-256 fingerprint matches the QR. Media/session URLs are issued only after the QR approval and four-choice verification. The PIN pairing path remains available for legacy and USB ADB connections.

## Security boundaries

- QR is short-lived and contains no PIN, session token, private key, or TURN credential.
- Desktop installation UUID is an identifier, not a cryptographic credential.
- The current TLS certificate pin and four-choice challenge remain mandatory.
- LAN QR is Wi-Fi-only in Phase 1. USB ADB remains on the existing manual PIN path.
- Pairing approval and pending tickets are memory-only; reconnect/trusted-device management is a later phase.
