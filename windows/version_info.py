"""Single-source WiCam version metadata shared by source and frozen builds."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        roots.append(Path(frozen_root))
    roots.append(Path(__file__).resolve().parent.parent)
    roots.append(Path(sys.executable).resolve().parent)
    return roots


def _read_metadata(filename: str, fallback: str) -> str:
    override = os.environ.get(f"WICAM_{filename.upper().replace('.', '_')}")
    if override:
        return override.strip()
    for root in _candidate_roots():
        candidate = root / filename
        try:
            value = candidate.read_text(encoding="utf-8").strip()
            if value:
                return value
        except OSError:
            continue
    return fallback


CURRENT_VERSION = _read_metadata("VERSION", "1.6.6")
try:
    CURRENT_VERSION_CODE = int(_read_metadata("VERSION_CODE", "197"))
except ValueError:
    CURRENT_VERSION_CODE = 197


def parse_version(value: str) -> tuple[int, int, int] | None:
    value = value.strip().removeprefix("v").removeprefix("V")
    parts = value.split(".")
    if len(parts) != 3 or any(not p.isascii() or not p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)  # type: ignore[return-value]
