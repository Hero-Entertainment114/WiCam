from __future__ import annotations

import json
import os

import pytest

from device_trust import DeviceTrustStore


def test_new_device_is_trusted_and_address_is_persisted(tmp_path):
    store = DeviceTrustStore(tmp_path / "trusted.json")
    decision = store.inspect("a5f71c30-0ab3-48a6-9be5-ea7f8a713c19", "a" * 64, "Phone", "192.168.1.20")
    assert decision.state == "new"
    assert decision.address == "192.168.1.20"
    store.trust(decision)

    same_device = store.inspect(decision.device_id, "a" * 64, "Phone", "192.168.1.21")
    assert same_device.state == "trusted"
    assert same_device.address_changed is True
    assert same_device.previous_address == "192.168.1.20"
    assert same_device.address == "192.168.1.21"

def test_changed_certificate_requires_explicit_reapproval(tmp_path):
    store = DeviceTrustStore(tmp_path / "trusted.json")
    device_id = "a5f71c30-0ab3-48a6-9be5-ea7f8a713c19"
    original = store.inspect(device_id, "a" * 64, "Phone", "10.0.0.5")
    store.trust(original)

    changed = store.inspect(device_id, "b" * 64, "Phone", "10.0.0.5")
    assert changed.state == "identity_changed"
    with pytest.raises(PermissionError):
        store.trust(changed)
    store.trust(changed, replace_identity=True)
    assert store.inspect(device_id, "b" * 64, "Phone").state == "trusted"

def test_legacy_fingerprint_identity_is_supported(tmp_path):
    store = DeviceTrustStore(tmp_path / "trusted.json")
    decision = store.inspect("legacy-device-id", "c" * 64, "Legacy phone")
    assert decision.device_id == "c" * 64
    store.trust(decision)
    assert store.inspect("legacy-device-id", "c" * 64, "Legacy phone").state == "trusted"

def test_invalid_certificate_fingerprint_is_rejected(tmp_path):
    store = DeviceTrustStore(tmp_path / "trusted.json")
    with pytest.raises(ValueError):
        store.inspect("a5f71c30-0ab3-48a6-9be5-ea7f8a713c19", "not-a-fingerprint", "Phone")


def test_trust_store_saves_when_fchmod_is_unavailable(tmp_path, monkeypatch):
    """Windows does not expose os.fchmod; trust persistence must still work."""
    monkeypatch.delattr(os, "fchmod", raising=False)
    store = DeviceTrustStore(tmp_path / "trusted.json")
    decision = store.inspect(
        "a5f71c30-0ab3-48a6-9be5-ea7f8a713c19",
        "d" * 64,
        "Windows test phone",
        "192.168.1.30",
    )

    store.trust(decision)

    saved = json.loads((tmp_path / "trusted.json").read_text(encoding="utf-8"))
    assert saved["devices"][decision.device_id]["fingerprint"] == "d" * 64
    assert not list(tmp_path.glob("trusted_devices.*.tmp"))


def test_failed_trust_store_write_closes_and_removes_temp_file(tmp_path):
    store = DeviceTrustStore(tmp_path / "trusted.json")

    with pytest.raises(TypeError):
        store._save({"not_json_serializable": object()})

    assert not list(tmp_path.glob("trusted_devices.*.tmp"))
