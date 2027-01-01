from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from connection_utils import make_pair_url, normalize_pairing_code, parse_pair_response  # noqa: E402


def test_pairing_code_accepts_spaces_and_hyphens() -> None:
    assert normalize_pairing_code("123 456") == "123456"
    assert normalize_pairing_code("123-456") == "123456"


@pytest.mark.parametrize("value", ["", "12345", "1234567", "12ab56", "12a 345", "１２３４５６"])
def test_pairing_code_rejects_non_ascii_or_wrong_length(value: str) -> None:
    with pytest.raises(ValueError):
        normalize_pairing_code(value)


def test_pair_url_encodes_code_and_uses_selected_phone() -> None:
    assert make_pair_url("https://192.168.1.12:8765/", "123 456") == "https://192.168.1.12:8765/pair?code=123456"


def test_pair_response_returns_validated_endpoints() -> None:
    result = parse_pair_response(
        {
            "paired": True,
            "video_url": "https://192.168.1.12:8765/video?token=abc",
            "audio_url": "https://192.168.1.12:8765/audio?token=abc",
            "browser_url": "https://192.168.1.12:8765/?token=abc",
        },
        "https://192.168.1.12:8765",
    )
    assert result["video_url"].endswith("/video?token=abc")
    assert result["browser_url"].endswith("/?token=abc")


def test_pair_response_rejects_url_from_other_host() -> None:
    payload = {
        "paired": True,
        "video_url": "https://attacker.invalid:8765/video?token=abc",
        "audio_url": "https://192.168.1.12:8765/audio?token=abc",
        "browser_url": "https://192.168.1.12:8765/?token=abc",
    }
    with pytest.raises(ValueError, match="cùng địa chỉ"):
        parse_pair_response(payload, "https://192.168.1.12:8765")


def test_pair_response_rejects_missing_token_or_wrong_path() -> None:
    payload = {
        "paired": True,
        "video_url": "https://192.168.1.12:8765/?token=abc",
        "audio_url": "https://192.168.1.12:8765/audio?token=abc",
        "browser_url": "https://192.168.1.12:8765/?token=abc",
    }
    with pytest.raises(ValueError, match="URL video"):
        parse_pair_response(payload, "https://192.168.1.12:8765")


def test_pair_response_rejects_wrong_port() -> None:
    payload = {
        "paired": True,
        "video_url": "https://192.168.1.12:8766/video?token=abc",
        "audio_url": "https://192.168.1.12:8766/audio?token=abc",
        "browser_url": "https://192.168.1.12:8766/?token=abc",
    }
    with pytest.raises(ValueError, match="cổng khác"):
        parse_pair_response(payload, "https://192.168.1.12:8765")


def test_pair_response_rejects_different_session_tokens() -> None:
    payload = {
        "paired": True,
        "video_url": "https://192.168.1.12:8765/video?token=video-token",
        "audio_url": "https://192.168.1.12:8765/audio?token=audio-token",
        "browser_url": "https://192.168.1.12:8765/?token=video-token",
    }
    with pytest.raises(ValueError, match="cùng một phiên"):
        parse_pair_response(payload, "https://192.168.1.12:8765")


def test_pair_response_requires_explicit_success_flag() -> None:
    payload = {
        "paired": False,
        "video_url": "https://192.168.1.12:8765/video?token=abc",
        "audio_url": "https://192.168.1.12:8765/audio?token=abc",
        "browser_url": "https://192.168.1.12:8765/?token=abc",
    }
    with pytest.raises(ValueError, match="chưa xác nhận PIN"):
        parse_pair_response(payload, "https://192.168.1.12:8765")


def test_pair_response_accepts_adb_loopback_forward_endpoint():
    base_url = "https://127.0.0.1:43127"
    payload = {
        "paired": True,
        "video_url": "https://127.0.0.1:43127/video?token=abc",
        "audio_url": "https://127.0.0.1:43127/audio?token=abc",
        "browser_url": "https://127.0.0.1:43127/?token=abc",
    }
    parsed = parse_pair_response(payload, base_url)
    assert parsed["video_url"] == payload["video_url"]
    assert parsed["audio_url"] == payload["audio_url"]
    assert parsed["browser_url"] == payload["browser_url"]


def test_audio_only_pair_response_has_no_video_or_browser_endpoint() -> None:
    payload = {
        "paired": True,
        "media_mode": "audio_only",
        "video_url": "",
        "audio_url": "https://192.168.1.12:8765/audio?token=abc",
        "browser_url": "",
    }
    parsed = parse_pair_response(payload, "https://192.168.1.12:8765")
    assert parsed == {
        "video_url": "",
        "audio_url": payload["audio_url"],
        "browser_url": "",
        "media_mode": "audio_only",
    }


def test_audio_only_pair_response_rejects_video_endpoint() -> None:
    payload = {
        "paired": True,
        "media_mode": "audio_only",
        "video_url": "https://192.168.1.12:8765/video?token=abc",
        "audio_url": "https://192.168.1.12:8765/audio?token=abc",
        "browser_url": "",
    }
    with pytest.raises(ValueError, match="không được trả về endpoint hình ảnh"):
        parse_pair_response(payload, "https://192.168.1.12:8765")
