import json
import threading
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

from connection_utils import make_pair_url, parse_pair_response
from mjpeg_reader import MjpegStreamReader
from sender import SenderState, make_server, safe_host


def test_send_and_receive_end_to_end() -> None:
    state = SenderState()
    server = make_server(state, port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        wrong = "000000" if state.pin != "000000" else "111111"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(make_pair_url(base, wrong), timeout=3)
        pin = state.pin
        payload = json.load(urllib.request.urlopen(make_pair_url(base, pin), timeout=3))
        urls = parse_pair_response(payload, base)
        with pytest.raises(urllib.error.HTTPError):  # PIN is one-time
            urllib.request.urlopen(make_pair_url(base, pin), timeout=3)
        state.publish(cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))[1].tobytes())
        reader = MjpegStreamReader(urls["video_url"])
        assert reader.read_frame().shape == (48, 64, 3)
        reader.close()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/video?token=bad", timeout=3)
        assert "PIN" in urllib.request.urlopen(base + "/", timeout=3).read().decode()
    finally:
        state.running = False
        server.shutdown()
        server.server_close()


def test_rejects_foreign_host_names() -> None:
    assert safe_host("192.168.1.5:8765") and safe_host("localhost:1")
    assert not safe_host("evil.example:8765")
