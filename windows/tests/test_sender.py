import http.client
import json
import ssl
import threading
import time
import urllib.error
import urllib.request

import cv2
import numpy as np
import pytest

import net

from connection_utils import make_pair_url, parse_pair_response
from mjpeg_reader import MjpegStreamReader
from sender import SenderState, make_server, safe_host
from security_challenge import build_session_challenge


def test_send_and_receive_end_to_end(tmp_path) -> None:
    context, code = net.server_context(tmp_path)
    state = SenderState()
    state.certificate_der = net.load_certificate_der(tmp_path)
    server = make_server(state, port=0, host="127.0.0.1", context=context)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{server.server_address[1]}"
    try:
        other = net.server_context(tmp_path / "other")[1]
        certificate = net.fetch_cert(base)
        assert net.code_for(certificate) == code != other
        net.pin(certificate)
        nonce = "0123456789abcdef0123456789abcdef"
        challenge = build_session_challenge(certificate, nonce)
        remote = json.load(net.open(f"{base}/challenge?nonce={nonce}", timeout=3))
        assert remote["options"] == list(challenge.options)
        with pytest.raises(urllib.error.HTTPError):
            net.open(f"{base}/challenge/verify?nonce={nonce}&choice={(challenge.answer_index + 1) % 4}", timeout=3)
        # A failed challenge is single-use and does not grant pairing.
        with pytest.raises(urllib.error.HTTPError):
            net.open(make_pair_url(base, state.pin, nonce), timeout=3)
        nonce = "fedcba9876543210fedcba9876543210"
        challenge = build_session_challenge(certificate, nonce)
        remote = json.load(net.open(f"{base}/challenge?nonce={nonce}", timeout=3))
        assert remote["options"] == list(challenge.options)
        net.open(f"{base}/challenge/verify?nonce={nonce}&choice={challenge.answer_index}", timeout=3).close()
        wrong = "000000" if state.pin != "000000" else "111111"
        with pytest.raises(urllib.error.HTTPError):
            net.open(make_pair_url(base, wrong, nonce), timeout=3)
        # PIN attempts do not consume a successfully verified session challenge.
        pin = state.pin
        payload = json.load(net.open(make_pair_url(base, pin, nonce), timeout=3))
        urls = parse_pair_response(payload, base)
        with pytest.raises(urllib.error.HTTPError):  # PIN is one-time and challenge was consumed
            net.open(make_pair_url(base, pin, nonce), timeout=3)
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


def test_plain_http_is_redirected_to_https(tmp_path) -> None:
    server = make_server(SenderState(), port=0, host="127.0.0.1", context=net.server_context(tmp_path)[0])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
        connection.request("GET", "/")
        response = connection.getresponse()
        assert response.status == 301 and response.getheader("Location").startswith("https://127.0.0.1:")
    finally:
        server.shutdown()
        server.server_close()


def test_role_swap_requests() -> None:
    state, offers = SenderState(), []
    state.on_switch = offers.append
    server = make_server(state, port=0, host="127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        state.swap_requested = True
        assert json.load(urllib.request.urlopen(f"{base}/session?token={state.token}", timeout=3))["swap"]
        query = f"peer=abc123&port=8765&fp={'a' * 64}"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/switch?token=bad&{query}", timeout=3)
        urllib.request.urlopen(f"{base}/switch?token={state.token}&{query}", timeout=3).close()
        time.sleep(0.1)
        assert offers == [("https://127.0.0.1:8765", "abc123", "a" * 64)] and not state.swap_requested
    finally:
        server.shutdown()
        server.server_close()


def test_browser_pairing_requires_nonce_challenge_before_pin(tmp_path) -> None:
    context, _fingerprint = net.server_context(tmp_path)
    state = SenderState()
    state.certificate_der = net.load_certificate_der(tmp_path)
    server = make_server(state, port=0, host="127.0.0.1", context=context)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{server.server_address[1]}"
    try:
        certificate = net.fetch_cert(base)
        net.pin(certificate)
        page = net.open(base + "/", timeout=3).read().decode("utf-8")
        assert "Start verification" in page
        assert "CHECK '+(index+1)+' OF 4" in page
        assert "Codes match" in page
        assert "No match · Next" in page
        assert "fetch('/challenge?nonce='+nonce" in page
        assert "fetch('/challenge/verify?nonce='+nonce+'&choice='+index" in page

        nonce = "abcdef0123456789abcdef0123456789"
        challenge = build_session_challenge(certificate, nonce)
        payload = json.load(net.open(f"{base}/challenge?nonce={nonce}", timeout=3))
        assert payload["options"] == list(challenge.options)
        with pytest.raises(urllib.error.HTTPError):
            net.open(f"{base}/pair?code={state.pin}&nonce={nonce}", timeout=3)

        net.open(
            f"{base}/challenge/verify?nonce={nonce}&choice={challenge.answer_index}",
            timeout=3,
        ).close()
        paired = json.load(net.open(f"{base}/pair?code={state.pin}&nonce={nonce}", timeout=3))
        assert paired["paired"] is True
        assert paired["media_mode"] == "video_audio"
    finally:
        state.running = False
        server.shutdown()
        server.server_close()
