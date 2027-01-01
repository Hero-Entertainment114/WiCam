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
        "tag_name": "v1.6.5",
        "html_url": "https://github.com/Hero-Entertainment114/WiCam/releases/tag/v1.6.5",
        "body": "Bug fixes and improvements.",
    }
    response = io.BytesIO(json.dumps(payload).encode("utf-8"))
    with patch("update_checker.urllib.request.urlopen", return_value=response):
        info = check_latest()

    assert info.available is True
    assert info.latest_version == "1.6.5"
    assert info.release_url.endswith("/v1.6.5")
    assert info.notes == "Bug fixes and improvements."


def test_check_latest_does_not_offer_same_or_older_version() -> None:
    for tag in ("v1.6.3", "v1.6.2"):
        payload = {"tag_name": tag}
        response = io.BytesIO(json.dumps(payload).encode("utf-8"))
        with patch("update_checker.urllib.request.urlopen", return_value=response):
            info = check_latest()
        assert info.available is False


def test_check_latest_falls_back_to_official_release_page() -> None:
    response = io.BytesIO(json.dumps({"tag_name": "v1.6.4"}).encode("utf-8"))
    with patch("update_checker.urllib.request.urlopen", return_value=response):
        info = check_latest()
    assert info.release_url == RELEASES_URL


def test_update_checker_version_matches_android_app_version() -> None:
    from pathlib import Path
    import re

    root = Path(__file__).resolve().parents[2]
    gradle_text = (root / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    checker_text = (root / "windows/update_checker.py").read_text(encoding="utf-8")
    gradle_version = re.search(r'versionName\s*=\s*"([^"]+)"', gradle_text)
    checker_version = re.search(r'^CURRENT_VERSION\s*=\s*"([^"]+)"', checker_text, re.MULTILINE)
    assert gradle_version is not None
    assert checker_version is not None
    assert checker_version.group(1) == gradle_version.group(1)
