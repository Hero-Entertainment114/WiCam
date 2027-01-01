"""Persistent trust records for paired Android devices.

A device installation ID is the stable identity; the TLS SHA-256 fingerprint is
its pinned cryptographic identity. Address changes are informational, not proof
of a device replacement.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ID_RE = re.compile(r"^(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$", re.I)
_FP_RE = re.compile(r"^[0-9a-f]{64}$", re.I)


@dataclass(frozen=True)
class TrustDecision:
    state: str  # new, trusted, identity_changed
    device_id: str
    fingerprint: str
    display_name: str
    previous_fingerprint: str = ""
    address_changed: bool = False
    previous_address: str = ""
    address: str = ""


class DeviceTrustStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (Path.home() / ".wicam-connect" / "trusted_devices.json")

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema") == 1 and isinstance(data.get("devices"), dict):
                return data
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        return {"schema": 1, "devices": {}}

    def inspect(self, device_id: str, fingerprint: str, display_name: str, address: str = "") -> TrustDecision:
        device_id = str(device_id).strip().lower()
        fingerprint = str(fingerprint).strip().lower()
        if not _ID_RE.fullmatch(device_id):
            # Older WiCam APKs did not expose a stable installation ID. Pin the
            # certificate as the legacy identity without pretending it is stable.
            device_id = fingerprint
        if not _FP_RE.fullmatch(fingerprint):
            raise ValueError("Invalid TLS fingerprint; device cannot be trusted.")
        record = self._load()["devices"].get(device_id)
        if not isinstance(record, dict):
            return TrustDecision("new", device_id, fingerprint, display_name, address=address)
        previous = str(record.get("fingerprint", "")).lower()
        old_address = str(record.get("address", ""))
        state = "trusted" if previous == fingerprint else "identity_changed"
        return TrustDecision(
            state, device_id, fingerprint, display_name, previous,
            bool(address and old_address and address != old_address), old_address, address,
        )

    def trust(self, decision: TrustDecision, *, replace_identity: bool = False, transport: str = "wifi") -> None:
        if not _ID_RE.fullmatch(decision.device_id) and not _FP_RE.fullmatch(decision.device_id):
            raise ValueError("Invalid WiCam device identity.")
        if not _FP_RE.fullmatch(decision.fingerprint):
            raise ValueError("Invalid WiCam certificate fingerprint.")
        data = self._load()
        previous = data["devices"].get(decision.device_id)
        if previous and previous.get("fingerprint", "").lower() != decision.fingerprint and not replace_identity:
            raise PermissionError("A trusted device identity changed; explicit approval is required.")
        now = int(time.time())
        first_seen = int(previous.get("first_seen", now)) if previous else now
        data["devices"][decision.device_id] = {
            "device_id": decision.device_id,
            "fingerprint": decision.fingerprint,
            "name": str(decision.display_name)[:80],
            "address": str(decision.address)[:128],
            "transport": str(transport)[:24],
            "first_seen": first_seen,
            "last_seen": now,
        }
        self._save(data)

    def update_address(self, device_id: str, address: str, transport: str = "wifi") -> None:
        device_id = str(device_id).lower()
        data = self._load()
        record = data["devices"].get(device_id)
        if not isinstance(record, dict):
            return
        record["address"] = str(address)[:128]
        record["transport"] = str(transport)[:24]
        record["last_seen"] = int(time.time())
        self._save(data)

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        # POSIX permission bits are meaningful on Linux/macOS. On Windows,
        # tempfile inherits the parent directory ACL; os.fchmod is unavailable
        # there and must never be called (it can also leave the temp handle open).
        if os.name != "nt":
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass

        fd, temporary = tempfile.mkstemp(
            prefix="trusted_devices.", suffix=".tmp", dir=self.path.parent
        )
        open_fd = fd
        try:
            if os.name != "nt" and hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)

            output = os.fdopen(fd, "w", encoding="utf-8")
            open_fd = -1  # output now owns the descriptor, including on exceptions.
            with output:
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())

            # Atomic replacement keeps a previous valid trust store intact if
            # serialization or disk I/O fails. Windows inherits ACLs from parent.
            if os.name != "nt":
                try:
                    os.chmod(temporary, 0o600)
                except OSError:
                    pass
            os.replace(temporary, self.path)
        finally:
            if open_fd >= 0:
                try:
                    os.close(open_fd)
                except OSError:
                    pass
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            except PermissionError:
                # A transient Windows antivirus/indexer handle should not mask
                # the original write/replace error. The temp file is untrusted
                # scratch data and is safely overwritten on the next save.
                pass
