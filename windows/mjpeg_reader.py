"""Low-latency multipart MJPEG reader for WiCam's HTTP stream.

Unlike cv2.VideoCapture, this reader consumes each multipart frame directly and
has no opaque FFmpeg frame queue. The caller owns reconnection and cancellation.
"""

from __future__ import annotations

import re
import urllib.request
from typing import BinaryIO, Optional

import cv2
import numpy as np


class MjpegStreamError(RuntimeError):
    """Raised when an MJPEG response is malformed or the connection ends."""


_CONTENT_LENGTH = re.compile(r"^content-length\s*:\s*(\d+)\s*$", re.IGNORECASE)
_BOUNDARY = re.compile(r"boundary\s*=\s*(?:\"([^\"]+)\"|([^;\s]+))", re.IGNORECASE)
_MAX_FRAME_BYTES = 16 * 1024 * 1024
# Phone traffic (LAN / adb loopback) must never go through a system proxy.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class MjpegStreamReader:
    def __init__(self, url: str, timeout: float = 4.0) -> None:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "WiCam-Windows/1.5.0",
                "Accept": "multipart/x-mixed-replace",
                "Cache-Control": "no-cache",
            },
        )
        self._response = _DIRECT.open(request, timeout=timeout)
        self._closed = False
        content_type = self._response.headers.get("Content-Type", "")
        try:
            boundary = self.parse_boundary(content_type)
        except MjpegStreamError:
            self.close()
            raise
        self._boundary = b"--" + boundary.encode("ascii", errors="strict")

    @staticmethod
    def parse_boundary(content_type: str) -> str:
        match = _BOUNDARY.search(content_type)
        if not content_type.lower().startswith("multipart/x-mixed-replace") or not match:
            raise MjpegStreamError(
                f"Điện thoại không trả về MJPEG hợp lệ: {content_type or 'không có Content-Type'}"
            )
        return match.group(1) or match.group(2)

    @staticmethod
    def _read_exact(stream: BinaryIO, length: int) -> bytes:
        chunks = bytearray()
        while len(chunks) < length:
            block = stream.read(length - len(chunks))
            if not block:
                raise MjpegStreamError("Luồng MJPEG kết thúc giữa một frame.")
            chunks.extend(block)
        return bytes(chunks)

    def read_jpeg(self) -> bytes:
        """Return the next encoded JPEG without decoding it to a full frame."""
        if self._closed:
            raise MjpegStreamError("Kết nối MJPEG đã đóng.")

        response = self._response
        # Find the next boundary. Blank separator lines after the preceding
        # payload are intentionally ignored.
        while True:
            line = response.readline()
            if not line:
                raise MjpegStreamError("Điện thoại đã đóng luồng MJPEG.")
            if line.strip() == self._boundary:
                break
            if line.strip() == self._boundary + b"--":
                raise MjpegStreamError("Điện thoại đã kết thúc luồng MJPEG.")

        content_length: Optional[int] = None
        while True:
            line = response.readline()
            if not line:
                raise MjpegStreamError("Header MJPEG bị cắt giữa chừng.")
            if line in (b"\r\n", b"\n"):
                break
            decoded = line.decode("latin-1", errors="replace").strip()
            match = _CONTENT_LENGTH.match(decoded)
            if match:
                content_length = int(match.group(1))

        if content_length is None or content_length <= 0 or content_length > _MAX_FRAME_BYTES:
            raise MjpegStreamError(f"Content-Length MJPEG không hợp lệ: {content_length!r}")
        return self._read_exact(response, content_length)

    def read_frame(self) -> np.ndarray:
        """Read and decode the next JPEG frame."""
        payload = self.read_jpeg()
        encoded = np.frombuffer(payload, dtype=np.uint8)
        frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if frame is None or frame.size == 0:
            raise MjpegStreamError("Không giải mã được frame JPEG từ điện thoại.")
        return frame

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._response.close()
        except Exception:
            pass
