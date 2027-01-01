"""Per-session four-choice visual confirmation derived from the TLS peer certificate.

This is a human-in-the-loop device identity check. It supplements, never replaces,
TLS certificate pinning and the one-time pairing PIN.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

_DOMAIN = b"WiCam-Session-Check-v1\x00"
_NONCE_RE = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class SessionChallenge:
    options: tuple[str, str, str, str]
    answer_index: int


def build_session_challenge(certificate_der: bytes, nonce_hex: str) -> SessionChallenge:
    if not isinstance(certificate_der, bytes) or not certificate_der:
        raise ValueError("Chứng chỉ TLS rỗng.")
    if not isinstance(nonce_hex, str) or not _NONCE_RE.fullmatch(nonce_hex):
        raise ValueError("Nonce phiên phải gồm 32 ký tự hex thường.")

    nonce = bytes.fromhex(nonce_hex)
    seed = hashlib.sha256(_DOMAIN + certificate_der + b"\x00" + nonce).digest()

    def make_code(label: bytes) -> str:
        value = hashlib.sha256(seed + b"\x00code:" + label).hexdigest()[:8].upper()
        return f"{value[:4]}-{value[4:]}"

    target = make_code(b"target")
    decoys = [make_code(f"decoy-{index}".encode("ascii")) for index in range(3)]
    if len({target, *decoys}) != 4:
        # Cryptographically negligible, but keep the protocol's uniqueness invariant explicit.
        raise RuntimeError("Không tạo được bốn mã phiên riêng biệt; hãy thử lại.")

    all_codes = [target, *decoys]
    all_codes.sort(key=lambda code: hashlib.sha256(seed + b"\x00order:" + code.encode("ascii")).hexdigest())
    options = tuple(all_codes)
    return SessionChallenge(options, options.index(target))  # type: ignore[arg-type]
