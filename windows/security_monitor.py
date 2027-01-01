"""Monitor a paired WiCam peer and fail closed on identity changes."""
from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from typing import Callable, Optional

import net


class PeerSecurityMonitor:
    def __init__(
        self,
        *,
        base_url: str,
        expected_device_id: str,
        expected_fingerprint: str,
        session_token: str,
        on_incident: Callable[[dict[str, object]], None],
        interval: float = 6.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.expected_device_id = expected_device_id.lower()
        self.expected_fingerprint = expected_fingerprint.lower()
        self.session_token = session_token
        self.on_incident = on_incident
        self.interval = max(3.0, interval)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._reported = False
        self.rtt_samples: deque[float] = deque(maxlen=8)
        self._slow_samples = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="WiCam-security-monitor", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 1.5) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(max(0.1, timeout))

    def _emit(self, kind: str, message: str, *, quarantine: bool = False) -> None:
        if self._reported:
            return
        self._reported = True
        quarantined = False
        if quarantine:
            quarantined = self._request_quarantine()
        self.on_incident({"kind": kind, "message": message, "remote_quarantine_requested": quarantined})
        self._stop.set()

    def _request_quarantine(self) -> bool:
        if not self.session_token:
            return False
        query = urllib.parse.urlencode({"token": self.session_token, "reason": "peer_identity_mismatch"})
        request = urllib.request.Request(
            f"{self.base_url}/security/quarantine?{query}", data=b"", method="POST",
            headers={"Cache-Control": "no-store", "User-Agent": "WiCam-Security-Monitor"},
        )
        try:
            with net.open(request, timeout=2.5) as response:
                return response.status == 200
        except Exception:
            return False

    def _run(self) -> None:
        failures = 0
        while not self._stop.wait(self.interval):
            try:
                certificate = net.fetch_cert(self.base_url, timeout=3.5)
                actual_fingerprint = hashlib.sha256(certificate).hexdigest()
                if actual_fingerprint != self.expected_fingerprint:
                    self._emit(
                        "tls_identity_changed",
                        "The camera certificate changed during the session. Video was stopped for safety.",
                    )
                    return
                request = urllib.request.Request(
                    f"{self.base_url}/health",
                    headers={"Cache-Control": "no-store", "User-Agent": "WiCam-Security-Monitor"},
                )
                started = time.monotonic()
                with net.open(request, timeout=3.5) as response:
                    payload = json.loads(response.read(4096).decode("utf-8"))
                rtt_ms = (time.monotonic() - started) * 1000.0
                self.rtt_samples.append(rtt_ms)
                failures = 0
                if rtt_ms >= 2500.0:
                    self._slow_samples += 1
                    if self._slow_samples >= 4:
                        self._emit(
                            "connection_unstable",
                            f"The paired device repeatedly responded too slowly ({rtt_ms:.0f} ms). The local media stream was paused to avoid stale or unsafe session state.",
                        )
                        return
                else:
                    self._slow_samples = 0
                remote_id = str(payload.get("installation_id", "")).lower()
                remote_fp = str(payload.get("tls_fingerprint", "")).lower()
                if remote_fp and remote_fp != self.expected_fingerprint:
                    self._emit(
                        "tls_identity_changed",
                        "The camera reported a different TLS identity. Video was stopped for safety.",
                    )
                    return
                if self.expected_device_id and remote_id and remote_id != self.expected_device_id:
                    self._emit(
                        "device_identity_changed",
                        "The connected phone identity no longer matches the paired device. WiCam requested a camera safety stop.",
                        quarantine=True,
                    )
                    return
            except Exception as error:
                failures += 1
                if failures >= 4:
                    self._emit(
                        "connection_unstable",
                        f"The paired device stopped responding to security checks ({type(error).__name__}). The local stream was paused.",
                    )
                    return
