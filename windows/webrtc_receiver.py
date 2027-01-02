"""Optional experimental WebRTC video receiver for local Wi-Fi sessions."""
from __future__ import annotations

import asyncio
import json
import threading
import urllib.request
from typing import Callable, Optional
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import net

try:
    from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
    AIORTC_AVAILABLE = True
except (ImportError, OSError):  # Optional: normal MJPEG remains available without aiortc/PyAV.
    RTCConfiguration = RTCPeerConnection = RTCSessionDescription = None  # type: ignore[assignment]
    AIORTC_AVAILABLE = False


class LocalWebRtcReceiver:
    """Receive one video track from an already paired WiCam Android session.

    Signaling uses the existing certificate-pinned HTTPS session endpoint. ICE is intentionally
    configured without public STUN/TURN servers: this prototype is for same-LAN testing only.
    Any negotiation, ICE, or first-frame failure is reported so the desktop can fall back to MJPEG.
    """

    def __init__(
        self,
        video_url: str,
        on_frame: Callable[[object], None],
        on_state: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
    ) -> None:
        if not AIORTC_AVAILABLE:
            raise RuntimeError("Install windows/requirements-webrtc.txt to enable Local WebRTC.")
        self.video_url = video_url
        self.on_frame = on_frame
        self.on_state = on_state or (lambda _message: None)
        self.on_error = on_error or (lambda _error: None)
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop: Optional[asyncio.Event] = None
        self._started = threading.Event()
        self._stop_requested = threading.Event()
        self._error_reported = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._thread_main, daemon=True, name="WiCam-WebRTC")
        self._thread.start()
        if not self._started.wait(5):
            raise RuntimeError("Local WebRTC worker did not start.")

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_requested.set()
        loop, stop_event = self._loop, self._stop
        if loop and stop_event and loop.is_running():
            loop.call_soon_threadsafe(stop_event.set)
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, timeout))

    def _report_error(self, error: Exception) -> None:
        if self._stop_requested.is_set() or self._error_reported.is_set():
            return
        self._error_reported.set()
        message = f"Local WebRTC failed: {error}"
        try:
            self.on_state(message)
        except Exception:
            pass
        try:
            self.on_error(error)
        except Exception:
            pass
        # This method is called from the WebRTC event loop or its owning thread.
        if self._stop is not None:
            self._stop.set()

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        self._stop = asyncio.Event()
        if self._stop_requested.is_set():
            self._stop.set()
        self._started.set()
        try:
            loop.run_until_complete(self._run())
        except Exception as error:
            self._report_error(error)
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()
            self._loop = None
            self._stop = None

    async def _run(self) -> None:
        parsed = urlsplit(self.video_url)
        query = parse_qs(parsed.query)
        token = (query.get("token") or [""])[0]
        if parsed.scheme != "https" or not parsed.hostname or not token:
            raise ValueError("The paired HTTPS video URL is invalid.")
        base = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
        offer_url = f"{base}/webrtc/offer?{urlencode({'token': token})}"

        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        track_tasks: set[asyncio.Task] = set()
        first_video_frame = asyncio.Event()

        async def consume_track(track) -> None:
            try:
                while self._stop is not None and not self._stop.is_set():
                    frame = await track.recv()
                    image = frame.to_ndarray(format="bgr24")
                    self.on_frame(image)
                    first_video_frame.set()
            except asyncio.CancelledError:
                return
            except Exception as error:
                self._report_error(RuntimeError(f"WebRTC video track stopped: {error}"))

        @peer.on("connectionstatechange")
        async def on_connection_state_change() -> None:
            state = peer.connectionState
            if state == "connected":
                self.on_state("Local WebRTC: ICE connected; waiting for video frames.")
            elif state == "failed":
                self._report_error(RuntimeError("The LAN ICE connection failed."))
            elif state == "closed" and not self._stop_requested.is_set():
                self._report_error(RuntimeError("The WebRTC peer closed unexpectedly."))

        @peer.on("track")
        def on_track(track) -> None:
            if track.kind == "video":
                task = asyncio.create_task(consume_track(track))
                track_tasks.add(task)
                task.add_done_callback(track_tasks.discard)

        try:
            peer.addTransceiver("video", direction="recvonly")
            offer = await asyncio.wait_for(peer.createOffer(), timeout=10.0)
            # setLocalDescription waits for local ICE gathering in aiortc.
            # Bound it so an adapter/ICE gathering stall can trigger MJPEG fallback.
            await asyncio.wait_for(peer.setLocalDescription(offer), timeout=12.0)
            if not peer.localDescription:
                raise RuntimeError("WebRTC did not produce a local SDP offer.")

            request = urllib.request.Request(
                offer_url,
                data=json.dumps({
                    "type": peer.localDescription.type,
                    "sdp": peer.localDescription.sdp,
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "Cache-Control": "no-store"},
                method="POST",
            )

            def exchange_offer() -> dict:
                with net.open(request, timeout=20) as response:
                    if response.status != 200:
                        raise RuntimeError(f"Android returned HTTP {response.status} for WebRTC signaling.")
                    payload = response.read(600_000)
                data = json.loads(payload.decode("utf-8"))
                if data.get("type") != "answer" or not isinstance(data.get("sdp"), str):
                    raise RuntimeError("Android returned an invalid WebRTC answer.")
                return data

            self.on_state("Local WebRTC: negotiating a direct LAN connection…")
            answer = await asyncio.to_thread(exchange_offer)
            await asyncio.wait_for(
                peer.setRemoteDescription(
                    RTCSessionDescription(sdp=answer["sdp"], type=answer["type"])
                ),
                timeout=12.0,
            )

            if self._stop is None:
                return
            first_frame_task = asyncio.create_task(first_video_frame.wait())
            stop_task = asyncio.create_task(self._stop.wait())
            done, pending = await asyncio.wait(
                {first_frame_task, stop_task},
                timeout=15.0,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if stop_task in done:
                return
            if first_frame_task not in done:
                self._report_error(RuntimeError(
                    "The WebRTC connection produced no video frames within 15 seconds."
                ))
                return

            self.on_state("Local WebRTC: connected; receiving direct LAN video.")
            await self._stop.wait()
        finally:
            for task in tuple(track_tasks):
                task.cancel()
            if track_tasks:
                await asyncio.gather(*track_tasks, return_exceptions=True)
            await peer.close()
