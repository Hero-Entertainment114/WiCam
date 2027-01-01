from __future__ import annotations

import io
import json
from unittest.mock import patch

from update_checker import RELEASES_URL, _version_tuple, check_latest


def test_stable_version_parser_accepts_v_prefix_and_three_parts() -> None:
    assert _version_tuple("v1.2.3") == (1, 2, 3)
    assert _version_tuple("1.12.30") == (1, 12, 30)


def test_stable_version_parser_rejects_prerelease_and_malformed_values() -> None:
    assert _version_tuple("v1.2.3-beta.1") is None
    assert _version_tuple("1.2") is None
    assert _version_tuple("release-1.2.3") is None
    assert _version_tuple("") is None


def test_check_latest_detects_newer_release_and_preserves_release_notes() -> None:
    payload = {
        "tag_name": "v2.0.0",
        "html_url": "https://github.com/Hero-Entertainment114/WiCam/releases/tag/v2.0.0",
        "body": "Bug fixes and improvements.",
        "assets": [{"name": "build-info.json", "browser_download_url": "https://github.com/Hero-Entertainment114/WiCam/releases/download/v2.0.0/build-info.json"}],
    }
    api_response = io.BytesIO(json.dumps(payload).encode("utf-8"))
    build_response = io.BytesIO(json.dumps({"version_code": 198}).encode("utf-8"))
    with patch("update_checker.urllib.request.urlopen", side_effect=[api_response, build_response]):
        info = check_latest()

    assert info.available is True
    assert info.latest_version == "2.0.0"
    assert info.release_url.endswith("/v2.0.0")
    assert info.notes == "Bug fixes and improvements."


def test_check_latest_does_not_offer_same_or_older_version() -> None:
    for tag in ("v1.6.6", "v1.6.5", "v1.6.4"):
        payload = {"tag_name": tag}
        response = io.BytesIO(json.dumps(payload).encode("utf-8"))
        with patch("update_checker.urllib.request.urlopen", return_value=response):
            info = check_latest()
        assert info.available is False


def test_check_latest_uses_monotonic_build_code_when_semver_name_is_lower() -> None:
    payload = {
        "tag_name": "v1.6.4",
        "assets": [{"name": "build-info.json", "browser_download_url": "https://github.com/Hero-Entertainment114/WiCam/releases/download/v1.6.4/build-info.json"}],
    }
    api = io.BytesIO(json.dumps(payload).encode())
    build = io.BytesIO(json.dumps({"version_code": 198}).encode())
    with patch("update_checker.urllib.request.urlopen", side_effect=[api, build]):
        info = check_latest()
    assert info.available is True
    assert info.latest_build_code == 198


def test_check_latest_falls_back_to_official_release_page() -> None:
    response = io.BytesIO(json.dumps({"tag_name": "v1.6.4"}).encode("utf-8"))
    with patch("update_checker.urllib.request.urlopen", return_value=response):
        info = check_latest()
    assert info.release_url == RELEASES_URL


def test_update_checker_version_matches_android_app_version() -> None:
    from pathlib import Path
    import re

    root = Path(__file__).resolve().parents[2]
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    version_code = int((root / "VERSION_CODE").read_text(encoding="utf-8").strip())
    gradle_text = (root / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    checker_text = (root / "windows/version_info.py").read_text(encoding="utf-8")
    assert 'versionName = wicamVersion' in gradle_text
    assert 'versionCode = wicamVersionCode' in gradle_text
    assert f'_read_metadata("VERSION", "{version}")' in checker_text
    assert version == "1.6.6"
    assert version_code == 197
