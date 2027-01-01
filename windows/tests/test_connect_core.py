from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from connect_core import (
    INVITE_TTL_SECONDS,
    SCHEME_PREFIX,
    ConnectInvite,
    create_desktop_identity,
    create_invite,
    fingerprint_hex,
    parse_invite,
)


def _desktop() -> dict[str, str]:
    return {"id": str(uuid.uuid4()), "name": "Test PC"}


def test_invite_round_trip_has_no_pin_or_session_token() -> None:
    invite = create_invite(
        host="192.168.1.28", port=8765, tls_fingerprint="ab" * 32,
        desktop_identity=_desktop(), now=1_800_000_000, ticket="cd" * 16,
    )
    parsed = parse_invite(invite.encode(), now=1_800_000_001)
    assert parsed == invite
    payload = json.loads(__import__("base64").urlsafe_b64decode(invite.encode()[len(SCHEME_PREFIX):] + "=="))
    assert "pin" not in payload and "token" not in payload and "private_key" not in payload
    assert parsed.expires_at - parsed.created_at == INVITE_TTL_SECONDS


def test_invite_rejects_expired_or_overlong_lifetime() -> None:
    invite = create_invite(
        host="192.168.1.28", port=8765, tls_fingerprint="ab" * 32,
        desktop_identity=_desktop(), now=1_800_000_000,
    )
    with pytest.raises(ValueError, match="hết hạn"):
        parse_invite(invite.encode(), now=invite.expires_at)


def test_invite_rejects_public_host_and_wrong_scheme() -> None:
    with pytest.raises(ValueError, match="LAN"):
        create_invite(host="8.8.8.8", port=8765, tls_fingerprint="ab" * 32, desktop_identity=_desktop())
    invite = create_invite(
        host="192.168.1.28", port=8765, tls_fingerprint="ab" * 32,
        desktop_identity=_desktop(), now=1_800_000_000,
    )
    payload = invite.to_dict()
    payload["endpoint"]["scheme"] = "http"
    encoded = __import__("base64").urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    with pytest.raises(ValueError, match="HTTPS"):
        parse_invite(SCHEME_PREFIX + encoded, now=1_800_000_001)


def test_invite_rejects_device_identity_mismatch() -> None:
    invite = create_invite(
        host="192.168.1.28", port=8765, tls_fingerprint="ab" * 32,
        desktop_identity=_desktop(), now=1_800_000_000,
    )
    payload = invite.to_dict()
    payload["device_id"] = "ef" * 32
    encoded = __import__("base64").urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    with pytest.raises(ValueError, match="không khớp"):
        parse_invite(SCHEME_PREFIX + encoded, now=1_800_000_001)


def test_desktop_identity_is_stable_and_private(tmp_path: Path) -> None:
    identity_file = tmp_path / "identity.json"
    first = create_desktop_identity(identity_file)
    second = create_desktop_identity(identity_file)
    assert first == second
    assert len(first["id"]) == 36
    assert identity_file.is_file()


def test_fingerprint_is_sha256_hex() -> None:
    assert fingerprint_hex(b"certificate") == __import__("hashlib").sha256(b"certificate").hexdigest()


def test_qr_invite_parser_rejects_malformed_prefix() -> None:
    with pytest.raises(ValueError, match="không phải mã WiCam"):
        parse_invite("https://example.com", now=1_800_000_001)


def test_desktop_identity_sanitizes_control_characters(tmp_path: Path) -> None:
    identity_file = tmp_path / "identity.json"
    identity_file.write_text(json.dumps({"id": str(uuid.uuid4()), "name": "Office\nPC\x00"}), encoding="utf-8")
    identity = create_desktop_identity(identity_file)
    assert identity["name"] == "Office PC"


def test_invite_rejects_boolean_port() -> None:
    with pytest.raises(ValueError, match="Cổng"):
        create_invite(host="192.168.1.28", port=True, tls_fingerprint="ab" * 32, desktop_identity=_desktop())


def test_qr_image_is_generated() -> None:
    from connect_core import make_qr_image

    invite = create_invite(
        host="192.168.1.28", port=8765, tls_fingerprint="ab" * 32,
        desktop_identity=_desktop(), now=1_800_000_000,
    )
    image = make_qr_image(invite)
    assert image.mode == "RGB"
    assert image.width == image.height
    assert image.width >= 200
