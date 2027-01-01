from __future__ import annotations

import hashlib
import json
from urllib.request import Request

from pc_client import WiCamClient
from security_monitor import PeerSecurityMonitor


class _SingleCycleStop:
    def __init__(self, cycles: int = 1) -> None:
        self.waited = 0
        self.cycles = cycles
        self.stopped = False

    def wait(self, _seconds: float) -> bool:
        self.waited += 1
        return self.stopped or self.waited > self.cycles

    def set(self) -> None:
        self.stopped = True


class _Response:
    status = 200

    def __init__(self, payload: dict[str, object] | None = None) -> None:
        self.payload = payload or {}

    def read(self, _size: int = -1) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None


def test_monitor_quarantines_android_when_installation_identity_changes(monkeypatch) -> None:
    certificate = b"pinned-test-certificate"
    fingerprint = hashlib.sha256(certificate).hexdigest()
    incidents: list[dict[str, object]] = []
    monitor = PeerSecurityMonitor(
        base_url="https://192.168.1.20:8765",
        expected_device_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        expected_fingerprint=fingerprint,
        session_token="session-token",
        on_incident=incidents.append,
    )
    monitor._stop = _SingleCycleStop()
    monkeypatch.setattr("security_monitor.net.fetch_cert", lambda *_args, **_kwargs: certificate)

    def fake_open(request, **_kwargs):
        url = request.full_url if isinstance(request, Request) else str(request)
        if "/security/quarantine" in url:
            return _Response()
        return _Response({
            "installation_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
            "tls_fingerprint": fingerprint,
        })

    monkeypatch.setattr("security_monitor.net.open", fake_open)
    monitor._run()

    assert len(incidents) == 1
    assert incidents[0]["kind"] == "device_identity_changed"
    assert incidents[0]["remote_quarantine_requested"] is True


def test_monitor_never_sends_quarantine_to_a_changed_certificate(monkeypatch) -> None:
    certificate = b"unexpected-certificate"
    expected_fingerprint = hashlib.sha256(b"original-certificate").hexdigest()
    incidents: list[dict[str, object]] = []
    quarantine_requests: list[object] = []
    monitor = PeerSecurityMonitor(
        base_url="https://192.168.1.20:8765",
        expected_device_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        expected_fingerprint=expected_fingerprint,
        session_token="session-token",
        on_incident=incidents.append,
    )
    monitor._stop = _SingleCycleStop()
    monkeypatch.setattr("security_monitor.net.fetch_cert", lambda *_args, **_kwargs: certificate)

    def fake_open(request, **_kwargs):
        quarantine_requests.append(request)
        return _Response()

    monkeypatch.setattr("security_monitor.net.open", fake_open)
    monitor._run()

    assert len(incidents) == 1
    assert incidents[0]["kind"] == "tls_identity_changed"
    assert incidents[0]["remote_quarantine_requested"] is False
    assert quarantine_requests == []


def test_auto_discovery_scans_periodically_and_skips_active_streams() -> None:
    class FakeRoot:
        def __init__(self) -> None:
            self.callbacks = []

        def after(self, delay: int, callback) -> None:
            self.callbacks.append((delay, callback))

    client = WiCamClient.__new__(WiCamClient)
    client.root = FakeRoot()
    client.closing = __import__("threading").Event()
    client.running = False
    client.connecting = False
    calls: list[bool] = []
    client.discover_devices = lambda *, quiet=False: calls.append(quiet)

    client._auto_discover_devices()
    assert calls == [True]
    assert client.root.callbacks[0][0] == 15000

    client.running = True
    client.root.callbacks.clear()
    client._auto_discover_devices()
    assert calls == [True]
    assert client.root.callbacks[0][0] == 15000

    client.closing.set()
    client.root.callbacks.clear()
    client._auto_discover_devices()
    assert client.root.callbacks == []



def test_monitor_pauses_after_four_consecutive_high_latency_health_checks(monkeypatch) -> None:
    certificate = b"pinned-test-certificate"
    fingerprint = hashlib.sha256(certificate).hexdigest()
    incidents: list[dict[str, object]] = []
    monitor = PeerSecurityMonitor(
        base_url="https://192.168.1.20:8765",
        expected_device_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        expected_fingerprint=fingerprint,
        session_token="session-token",
        on_incident=incidents.append,
    )
    monitor._stop = _SingleCycleStop(cycles=4)
    monkeypatch.setattr("security_monitor.net.fetch_cert", lambda *_args, **_kwargs: certificate)
    monkeypatch.setattr("security_monitor.net.open", lambda *_args, **_kwargs: _Response({
        "installation_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "tls_fingerprint": fingerprint,
    }))
    clock = iter([0.0, 3.0, 4.0, 7.0, 8.0, 11.0, 12.0, 15.0])
    monkeypatch.setattr("security_monitor.time.monotonic", lambda: next(clock))

    monitor._run()

    assert len(incidents) == 1
    assert incidents[0]["kind"] == "connection_unstable"
    assert "2500 ms" in str(incidents[0]["message"]) or "3000 ms" in str(incidents[0]["message"])


def test_normal_health_response_resets_consecutive_slow_response_counter(monkeypatch) -> None:
    certificate = b"pinned-test-certificate"
    fingerprint = hashlib.sha256(certificate).hexdigest()
    incidents: list[dict[str, object]] = []
    monitor = PeerSecurityMonitor(
        base_url="https://192.168.1.20:8765",
        expected_device_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        expected_fingerprint=fingerprint,
        session_token="session-token",
        on_incident=incidents.append,
    )
    monitor._stop = _SingleCycleStop(cycles=6)
    monkeypatch.setattr("security_monitor.net.fetch_cert", lambda *_args, **_kwargs: certificate)
    monkeypatch.setattr("security_monitor.net.open", lambda *_args, **_kwargs: _Response({
        "installation_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "tls_fingerprint": fingerprint,
    }))
    # Two slow probes, one normal probe, then three slow probes. A normal
    # response breaks the consecutive sequence, so this must not quarantine.
    clock = iter([
        0.0, 3.0,
        4.0, 7.0,
        8.0, 8.1,
        9.0, 12.0,
        13.0, 16.0,
        17.0, 20.0,
    ])
    monkeypatch.setattr("security_monitor.time.monotonic", lambda: next(clock))

    monitor._run()

    assert incidents == []
