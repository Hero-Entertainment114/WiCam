from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from windows.adb_transport import AdbDevice, AdbError, AdbManager, ForwardHandle


def test_parse_devices_only_returns_physical_usb_devices() -> None:
    output = """List of devices attached
R58M123456A device product:a54x model:SM_A546B device:a54x transport_id:2 usb:1-1
ZX1 unauthorized usb:1-3
emulator-5554 device product:sdk_gphone64_x86_64 model:emu64x device:emu64x transport_id:3
192.168.1.22:5555 device product:a54x model:SM_A546B device:a54x transport_id:4
"""
    devices = AdbManager.parse_devices(output)
    assert [item.serial for item in devices] == ["R58M123456A", "ZX1"]
    assert devices[0].state == "device"
    assert devices[0].model == "SM_A546B"
    assert devices[1].state == "unauthorized"


def test_forward_prefers_stable_local_port_and_tracks_ownership(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = AdbManager(adb_path="/fake/adb.exe")
    manager.resolve_adb = lambda: "/fake/adb.exe"  # type: ignore[method-assign]
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if command[-2:] == ["devices", "-l"]:
            return subprocess.CompletedProcess(command, 0, "List of devices attached\nSERIAL device model:Pixel_7 usb:1-1", "")
        if command[-4:] == ["forward", "--no-rebind", "tcp:8765", "tcp:8765"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[-3:] == ["forward", "--remove", "tcp:8765"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(command)

    monkeypatch.setattr(subprocess, "run", fake_run)
    handle = manager.create_wicam_forward("SERIAL")
    assert handle == ForwardHandle("SERIAL", 8765, 8765)
    assert handle.base_url == "https://127.0.0.1:8765"
    manager.release_forward(handle)
    assert any(call[-3:] == ["forward", "--remove", "tcp:8765"] for call in calls)
    call_count = len(calls)
    manager.release_forward(handle)
    assert len(calls) == call_count


def test_forward_falls_back_to_dynamic_port_when_stable_port_is_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = AdbManager(adb_path="/fake/adb.exe")
    manager.resolve_adb = lambda: "/fake/adb.exe"  # type: ignore[method-assign]

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[-2:] == ["devices", "-l"]:
            return subprocess.CompletedProcess(command, 0, "List of devices attached\nSERIAL device model:Pixel_7 usb:1-1", "")
        if command[-4:] == ["forward", "--no-rebind", "tcp:8765", "tcp:8765"]:
            return subprocess.CompletedProcess(command, 1, "", "cannot rebind local")
        if command[-3:] == ["forward", "tcp:0", "tcp:8765"]:
            return subprocess.CompletedProcess(command, 0, "43127\n", "")
        if command[-3:] == ["forward", "--remove", "tcp:43127"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        raise AssertionError(command)

    monkeypatch.setattr(subprocess, "run", fake_run)
    handle = manager.create_wicam_forward("SERIAL")
    assert handle.local_port == 43127
    manager.release_forward(handle)


def test_forward_rejects_unauthorized_device(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = AdbManager(adb_path="/fake/adb.exe")
    manager.resolve_adb = lambda: "/fake/adb.exe"  # type: ignore[method-assign]

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "List of devices attached\nSERIAL unauthorized usb:1-1", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(AdbError, match="chưa cấp quyền USB debugging"):
        manager.create_wicam_forward("SERIAL")


def test_forward_does_not_accept_non_usb_or_missing_device(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = AdbManager(adb_path="/fake/adb.exe")
    manager.resolve_adb = lambda: "/fake/adb.exe"  # type: ignore[method-assign]

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, "List of devices attached\n192.168.1.8:5555 device product:a model:a usb:fake", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(AdbError, match="không còn trong danh sách"):
        manager.create_wicam_forward("192.168.1.8:5555")


def test_resolve_adb_reports_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = AdbManager(adb_path="/missing/adb.exe")
    monkeypatch.setattr("adb_transport.shutil.which", lambda _name: None)
    monkeypatch.setenv("ANDROID_HOME", "")
    monkeypatch.setenv("ANDROID_SDK_ROOT", "")
    monkeypatch.setenv("LOCALAPPDATA", "")
    monkeypatch.setenv("USERPROFILE", "")
    with pytest.raises(AdbError, match="Platform-Tools"):
        manager.resolve_adb()
