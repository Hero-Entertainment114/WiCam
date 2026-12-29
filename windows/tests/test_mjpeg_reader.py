from __future__ import annotations

import io
from email.message import Message
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mjpeg_reader import MjpegStreamError, MjpegStreamReader  # noqa: E402


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, content_type: str = 'multipart/x-mixed-replace; boundary="frame"'):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type


def make_jpeg() -> bytes:
    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    frame[:, :, 1] = 180
    ok, encoded = cv2.imencode(".jpg", frame)
    assert ok
    return encoded.tobytes()


def make_reader(body: bytes) -> MjpegStreamReader:
    reader = MjpegStreamReader.__new__(MjpegStreamReader)
    reader._response = FakeResponse(body)
    reader._closed = False
    reader._boundary = b"--frame"
    return reader


def test_reads_multipart_jpeg_frame() -> None:
    jpeg = make_jpeg()
    body = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"

    frame = make_reader(body).read_frame()

    assert frame.shape == (24, 32, 3)
    assert frame.dtype == np.uint8
    assert float(frame[:, :, 1].mean()) > 100


def test_skips_blank_separator_before_next_boundary() -> None:
    jpeg = make_jpeg()
    part = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
    reader = make_reader(b"\r\n" + part + b"\r\n" + part)

    assert reader.read_frame().shape == (24, 32, 3)
    assert reader.read_frame().shape == (24, 32, 3)


def test_rejects_missing_content_length() -> None:
    reader = make_reader(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n")
    with pytest.raises(MjpegStreamError, match="Content-Length"):
        reader.read_frame()


def test_rejects_truncated_frame() -> None:
    reader = make_reader(b"--frame\r\nContent-Length: 100\r\n\r\nshort")
    with pytest.raises(MjpegStreamError, match="kết thúc giữa"):
        reader.read_frame()


def test_rejects_non_multipart_content_type() -> None:
    with pytest.raises(MjpegStreamError, match="MJPEG hợp lệ"):
        MjpegStreamReader.parse_boundary("text/html")


def test_parses_quoted_boundary() -> None:
    assert MjpegStreamReader.parse_boundary('multipart/x-mixed-replace; boundary="cam-frame"') == "cam-frame"


def test_read_jpeg_returns_original_encoded_payload() -> None:
    jpeg = make_jpeg()
    body = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
    reader = make_reader(body)

    assert reader.read_jpeg() == jpeg


def test_read_frame_decodes_after_encoded_read_api() -> None:
    jpeg = make_jpeg()
    body = b"--frame\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg
    frame = make_reader(body).read_frame()

    assert frame.shape == (24, 32, 3)
