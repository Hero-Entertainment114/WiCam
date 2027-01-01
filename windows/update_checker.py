"""Check the latest stable WiCam release using monotonic build numbers.

Semantic versions are a fallback for older releases. New releases publish
build-info.json so an intentional version-name reset can still be delivered
without comparing version strings lexicographically.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Any

from version_info import CURRENT_VERSION, CURRENT_VERSION_CODE, parse_version

OWNER = "Hero-Entertainment114"
REPO = "WiCam"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{OWNER}/{REPO}/releases/latest"
_STABLE_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class UpdateInfo:
    available: bool
    latest_version: str
    release_url: str
    notes: str = ""
    latest_build_code: int = 0


def _version_tuple(value: str) -> tuple[int, int, int] | None:
    """Parse a stable semantic version, rejecting prerelease suffixes."""
    match = _STABLE_VERSION_RE.fullmatch(value.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _fetch_json(url: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "WiCam-Update-Checker", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        value = json.loads(response.read().decode("utf-8"))
    return value if isinstance(value, dict) else {}


def _published_build_info(release: dict[str, Any], timeout: float) -> dict[str, Any]:
    assets = release.get("assets")
    if not isinstance(assets, list):
        return {}
    asset = next((item for item in assets if isinstance(item, dict) and item.get("name") == "build-info.json"), None)
    if not asset:
        return {}
    url = asset.get("browser_download_url")
    if not isinstance(url, str) or not url.startswith("https://github.com/"):
        return {}
    try:
        return _fetch_json(url, timeout)
    except Exception:
        return {}


def check_latest(timeout: float = 5.0) -> UpdateInfo:
    data = _fetch_json(API_URL, timeout)
    tag = str(data.get("tag_name", "")).strip()
    latest = tag.lstrip("vV")
    current_tuple = parse_version(CURRENT_VERSION)
    latest_tuple = _version_tuple(tag)
    build_info = _published_build_info(data, timeout)
    try:
        latest_build_code = int(build_info.get("version_code", 0))
    except (TypeError, ValueError):
        latest_build_code = 0

    if latest_build_code > 0:
        # The Android versionCode is monotonically increasing. This also handles
        # a newer official release whose human-readable SemVer is lower.
        available = latest_build_code > CURRENT_VERSION_CODE
    else:
        available = bool(current_tuple is not None and latest_tuple is not None and latest_tuple > current_tuple)

    return UpdateInfo(
        available=available,
        latest_version=latest,
        release_url=str(data.get("html_url") or RELEASES_URL),
        notes=str(data.get("body") or ""),
        latest_build_code=latest_build_code,
    )
