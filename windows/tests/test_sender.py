import json
import ssl
import threading
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

import net

from connection_utils import make_pair_url, parse_pair_response
from mjpeg_reader import MjpegStreamReader
from sender import SenderState, make_server, safe_host


def test_send_and_receive_end_to_end(tmp_path) -> None:
    context, code = net.server_context(tmp_path)
    state = SenderState()
    server = make_server(state, port=0, host="127.0.0.1", context=context)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{server.server_address[1]}"
    try:
        other = net.server_context(tmp_path / "other")[1]
        certificate = net.fetch_cert(base)
        assert net.code_for(certificate) == code != other
        net.pin(certificate)
        wrong = "000000" if state.pin != "000000" else "111111"
        with pytest.raises(urllib.error.HTTPError):
            net.open(make_pair_url(base, wrong), timeout=3)
        pin = state.pin
        payload = json.load(net.open(make_pair_url(base, pin), timeout=3))
        urls = parse_pair_response(payload, base)
        with pytest.raises(urllib.error.HTTPError):  # PIN is one-time
            net.open(make_pair_url(base, pin), timeout=3)
        state.publish(cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))[1].tobytes())
        reader = MjpegStreamReader(urls["video_url"])
        assert reader.read_frame().shape == (48, 64, 3)
        reader.close()
        state.audio_active = True
        audio = net.open(urls["audio_url"], timeout=3)
        state.publish_audio(b"\x01\x02" * 480)
        assert audio.read(960) == b"\x01\x02" * 480
        audio.close()
        with pytest.raises(urllib.error.HTTPError):
            net.open(f"{base}/video?token=bad", timeout=3)
        assert "PIN" in net.open(base + "/", timeout=3).read().decode()
        net.pin(ssl.PEM_cert_to_DER_cert((tmp_path / "other" / "cert.pem").read_text()))
        with pytest.raises(urllib.error.URLError):
            net.open(base + "/health", timeout=3)
    finally:
        state.running = False
        server.shutdown()
        server.server_close()


def test_rejects_foreign_host_names() -> None:
    assert safe_host("192.168.1.5:8765") and safe_host("localhost:1")
    assert not safe_host("evil.example:8765")
