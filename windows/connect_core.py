"""WiCam Connect Core v1: identities, short-lived QR invitations and session records.

The invitation is a routing/consent envelope, not a bearer credential. The TLS
certificate is fetched and pinned independently, then the Android side must
approve the ticket by scanning it locally before the one-time exchange succeeds.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import socket
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEME_PREFIX = "WICAM-CONNECT-V1:"
INVITE_TTL_SECONDS = 120
_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")
_TICKET_RE = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class ConnectInvite:
    ticket: str
    device_id: str
    host: str
    port: int
    tls_fingerprint: str
    desktop_id: str
    desktop_name: str
    created_at: int
    expires_at: int
    transport: str = "wifi"

    @property
    def base_url(self) -> str:
        address = f"[{self.host}]" if ":" in self.host else self.host
        return f"https://{address}:{self.port}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "wicam.connect.invite",
            "version": 1,
            "ticket": self.ticket,
            "device_id": self.device_id,
            "endpoint": {"scheme": "https", "host": self.host, "port": self.port},
            "tls_fingerprint": self.tls_fingerprint,
            "desktop": {"id": self.desktop_id, "name": self.desktop_name},
            "transport": self.transport,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
        }

    def encode(self) -> str:
        raw = json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        token = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        return SCHEME_PREFIX + token


def _is_private_endpoint(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private and not (address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified)


def parse_invite(value: str, *, now: int | None = None) -> ConnectInvite:
    if not isinstance(value, str) or not value.startswith(SCHEME_PREFIX):
        raise ValueError("Đây không phải mã WiCam Connect.")
    token = value[len(SCHEME_PREFIX):]
    if not token or len(token) > 4096 or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Dữ liệu QR không hợp lệ.")
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Không đọc được nội dung mã QR.") from error
    if not isinstance(data, dict) or data.get("schema") != "wicam.connect.invite" or data.get("version") != 1:
        raise ValueError("Phiên bản lời mời WiCam không được hỗ trợ.")
    endpoint = data.get("endpoint")
    desktop = data.get("desktop")
    if not isinstance(endpoint, dict) or not isinstance(desktop, dict):
        raise ValueError("Lời mời thiếu endpoint hoặc thông tin máy tính.")
    host = endpoint.get("host")
    port = endpoint.get("port")
    fingerprint = data.get("tls_fingerprint")
    desktop_id = desktop.get("id")
    desktop_name = desktop.get("name")
    ticket = data.get("ticket")
    device_id = data.get("device_id")
    created_at, expires_at = data.get("created_at"), data.get("expires_at")
    if endpoint.get("scheme") != "https" or data.get("transport") != "wifi":
        raise ValueError("QR hiện chỉ hỗ trợ kết nối Wi-Fi nội mạng qua HTTPS.")
    if not isinstance(host, str) or not _is_private_endpoint(host):
        raise ValueError("Địa chỉ trong QR không phải địa chỉ LAN hợp lệ.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Cổng kết nối không hợp lệ.")
    if not isinstance(fingerprint, str) or not _FINGERPRINT_RE.fullmatch(fingerprint):
        raise ValueError("Dấu vân tay TLS không hợp lệ.")
    if device_id != fingerprint:
        raise ValueError("Danh tính thiết bị không khớp dấu vân tay TLS.")
    if not isinstance(ticket, str) or not _TICKET_RE.fullmatch(ticket):
        raise ValueError("Mã vé QR không hợp lệ.")
    try:
        parsed_uuid = uuid.UUID(str(desktop_id))
        if str(parsed_uuid) != desktop_id:
            raise ValueError
    except (ValueError, AttributeError, TypeError) as error:
        raise ValueError("Danh tính máy tính không hợp lệ.") from error
    if not isinstance(desktop_name, str) or not desktop_name.strip() or len(desktop_name) > 64:
        raise ValueError("Tên máy tính không hợp lệ.")
    if any(ord(char) < 32 for char in desktop_name):
        raise ValueError("Tên máy tính chứa ký tự không hợp lệ.")
    if isinstance(created_at, bool) or not isinstance(created_at, int) or isinstance(expires_at, bool) or not isinstance(expires_at, int):
        raise ValueError("Thời hạn lời mời không hợp lệ.")
    current = int(time.time()) if now is None else int(now)
    if created_at > current + 30 or expires_at <= current or expires_at <= created_at or expires_at - created_at > INVITE_TTL_SECONDS:
        raise ValueError("Mã QR đã hết hạn hoặc có thời gian không hợp lệ. Hãy tạo mã mới.")
    return ConnectInvite(
        ticket=ticket, device_id=device_id, host=host, port=port,
        tls_fingerprint=fingerprint, desktop_id=desktop_id,
        desktop_name=desktop_name.strip(), created_at=created_at,
        expires_at=expires_at,
    )


def _clean_desktop_name(value: object) -> str:
    name = "".join(" " if ord(char) < 32 or ord(char) == 127 else char for char in str(value))
    return " ".join(name.split())[:64] or "WiCam Desktop"


def create_desktop_identity(path: Path | None = None) -> dict[str, str]:
    """Persist a non-secret installation identifier; never stores credentials."""
    path = path or (Path.home() / ".wicam-connect" / "identity.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            parsed = uuid.UUID(str(data.get("id", "")))
            name = _clean_desktop_name(data.get("name") or socket.gethostname())
            if str(parsed) == data.get("id"):
                return {"id": str(parsed), "name": name}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
    data = {"id": str(uuid.uuid4()), "name": _clean_desktop_name(socket.gethostname())}
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    os.replace(temp, path)
    return data


def create_invite(*, host: str, port: int, tls_fingerprint: str,
                  desktop_identity: dict[str, str], now: int | None = None,
                  ticket: str | None = None) -> ConnectInvite:
    current = int(time.time()) if now is None else int(now)
    normalized_host = str(ipaddress.ip_address(host))
    if not _is_private_endpoint(normalized_host):
        raise ValueError("QR pairing chỉ tạo cho địa chỉ Wi-Fi LAN riêng tư.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Cổng kết nối không hợp lệ.")
    fingerprint = tls_fingerprint.lower()
    if not _FINGERPRINT_RE.fullmatch(fingerprint):
        raise ValueError("Dấu vân tay TLS không hợp lệ.")
    desktop_id = str(uuid.UUID(desktop_identity["id"]))
    desktop_name = _clean_desktop_name(desktop_identity.get("name", "WiCam Desktop"))
    return ConnectInvite(
        ticket=ticket or os.urandom(16).hex(), device_id=fingerprint,
        host=normalized_host, port=port, tls_fingerprint=fingerprint,
        desktop_id=desktop_id, desktop_name=desktop_name,
        created_at=current, expires_at=current + INVITE_TTL_SECONDS,
    )


def fingerprint_hex(certificate_der: bytes) -> str:
    if not isinstance(certificate_der, bytes) or not certificate_der:
        raise ValueError("Chứng chỉ TLS rỗng.")
    return hashlib.sha256(certificate_der).hexdigest()


def make_qr_image(invite: ConnectInvite, *, box_size: int = 7):
    """Create a Pillow QR image lazily so non-QR workflows do not require qrcode."""
    try:
        import qrcode
        from qrcode.constants import ERROR_CORRECT_M
    except ImportError as error:
        raise RuntimeError("Thiếu gói qrcode. Chạy windows/install.bat để cài phụ thuộc.") from error
    qr = qrcode.QRCode(version=None, error_correction=ERROR_CORRECT_M, box_size=box_size, border=4)
    qr.add_data(invite.encode())
    qr.make(fit=True)
    return qr.make_image(fill_color="#101820", back_color="white").convert("RGB")
