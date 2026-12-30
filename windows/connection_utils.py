"""Validation helpers for WiCam pairing and stream endpoints."""
from __future__ import annotations

import re
import urllib.parse
from typing import Any


def normalize_pairing_code(value: str) -> str:
    """Accept pasted PINs with spaces/hyphens, but require six ASCII digits."""
    compact = re.sub(r"[\s-]", "", value or "")
    if not re.fullmatch(r"[0-9]{6}", compact):
        raise ValueError("Mã ghép đôi phải gồm đúng 6 chữ số ASCII.")
    return compact


def _http_url(value: Any, expected_host: str, expected_port: int | None) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Điện thoại không trả về URL hợp lệ.")
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.hostname != expected_host:
        raise ValueError("URL ghép đôi không cùng địa chỉ với điện thoại đã tìm thấy.")
    if parsed.port != expected_port:
        raise ValueError("URL ghép đôi trả về cổng khác với thiết bị đã tìm thấy.")
    return value


def parse_pair_response(payload: dict[str, Any], base_url: str) -> dict[str, str]:
    """Validate the three URLs returned after a successful PIN exchange."""
    base = urllib.parse.urlsplit(base_url)
    if base.scheme != "https" or not base.hostname:
        raise ValueError("Địa chỉ Wi-Fi của điện thoại không hợp lệ.")
    host = base.hostname
    port = base.port
    result = {
        "video_url": _http_url(payload.get("video_url"), host, port),
        "audio_url": _http_url(payload.get("audio_url"), host, port),
        "browser_url": _http_url(payload.get("browser_url"), host, port),
    }
    video = urllib.parse.urlsplit(result["video_url"])
    browser = urllib.parse.urlsplit(result["browser_url"])
    audio = urllib.parse.urlsplit(result["audio_url"])
    video_query = urllib.parse.parse_qs(video.query)
    browser_query = urllib.parse.parse_qs(browser.query)
    audio_query = urllib.parse.parse_qs(audio.query)
    if payload.get("paired") is not True:
        raise ValueError("Điện thoại chưa xác nhận PIN ghép đôi.")
    if video.path != "/video" or not video_query.get("token", [""])[0]:
        raise ValueError("URL video thiếu token hoặc sai endpoint.")
    if browser.path not in ("/", "/index.html") or not browser_query.get("token", [""])[0]:
        raise ValueError("URL OBS Browser Source không hợp lệ.")
    if audio.path != "/audio" or not audio_query.get("token", [""])[0]:
        raise ValueError("URL microphone thiếu token hoặc sai endpoint.")
    tokens = {
        video_query["token"][0],
        browser_query["token"][0],
        audio_query["token"][0],
    }
    if len(tokens) != 1:
        raise ValueError("Các endpoint không thuộc cùng một phiên ghép đôi.")
    if not (video.port == audio.port == browser.port):
        raise ValueError("Các endpoint trả về không cùng cổng máy chủ.")
    return result


def make_pair_url(base_url: str, code: str) -> str:
    normalized = normalize_pairing_code(code)
    base = base_url.rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Địa chỉ điện thoại không hợp lệ.")
    return f"{base}/pair?{urllib.parse.urlencode({'code': normalized})}"
