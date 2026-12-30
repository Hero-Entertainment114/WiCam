"""Check the latest stable WiCam GitHub Release; never install silently."""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass

OWNER = "Hero-Entertainment114"
REPO = "WiCam"
CURRENT_VERSION = "1.2.1"
API_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{OWNER}/{REPO}/releases/latest"

# WiCam publishes stable tags in vMAJOR.MINOR.PATCH form. Reject suffixes
# instead of accidentally turning values such as 1.2.2-beta into 1.22.
_STABLE_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class UpdateInfo:
    available: bool
    latest_version: str
    release_url: str
    notes: str = ""


def _version_tuple(value: str) -> tuple[int, int, int] | None:
    """Parse a stable semantic version, returning None for invalid/prerelease tags."""
    match = _STABLE_VERSION_RE.fullmatch(value.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def check_latest(timeout: float = 5.0) -> UpdateInfo:
    request = urllib.request.Request(
        API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "WiCam-Update-Checker",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))

    tag = str(data.get("tag_name", "")).strip()
    latest = tag.lstrip("vV")
    current_tuple = _version_tuple(CURRENT_VERSION)
    latest_tuple = _version_tuple(tag)
    available = bool(
        current_tuple is not None
        and latest_tuple is not None
        and latest_tuple > current_tuple
    )
    return UpdateInfo(
        available=available,
        latest_version=latest,
        release_url=str(data.get("html_url") or RELEASES_URL),
        notes=str(data.get("body") or ""),
    )
