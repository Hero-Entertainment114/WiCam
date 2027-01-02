from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from video_utils import fit_frame, save_snapshot_frame  # noqa: E402


def test_letterboxes_wide_video_into_four_by_three_canvas() -> None:
    source = np.full((720, 1280, 3), 120, dtype=np.uint8)

    result = fit_frame(source, 640, 480)

    assert result.shape == (480, 640, 3)
    assert np.all(result[:60] == 0)
    assert np.all(result[60:420] == 120)
    assert np.all(result[420:] == 0)


def test_pillarboxes_portrait_video_into_landscape_canvas() -> None:
    source = np.full((1280, 720, 3), 180, dtype=np.uint8)

    result = fit_frame(source, 1280, 720)

    assert result.shape == (720, 1280, 3)
    assert np.all(result[:, :437] == 0)
    assert np.all(result[:, 437:842] == 180)
    assert np.all(result[:, 842:] == 0)


@pytest.mark.parametrize("width,height", [(0, 480), (640, 0), (-1, 480), (640, -1)])
def test_rejects_invalid_output_dimensions(width: int, height: int) -> None:
    source = np.zeros((10, 10, 3), dtype=np.uint8)
    with pytest.raises(ValueError):
        fit_frame(source, width, height)


def test_rejects_non_bgr_input() -> None:
    with pytest.raises(ValueError):
        fit_frame(np.zeros((10, 10), dtype=np.uint8), 640, 480)



def test_snapshot_saves_rgb_frame_and_applies_rotation_and_mirror(tmp_path: Path) -> None:
    from PIL import Image

    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    frame[0:8, 0:8] = (255, 0, 0)

    first = save_snapshot_frame(frame, tmp_path, rotation=90, mirror=True)
    second = save_snapshot_frame(frame, tmp_path, rotation=90, mirror=True)

    assert first.is_file()
    assert second.is_file()
    assert first != second
    with Image.open(first) as saved:
        assert saved.mode == "RGB"
        assert saved.size == (24, 32)


@pytest.mark.parametrize("frame", [
    np.zeros((8, 8), dtype=np.uint8),
    np.zeros((8, 8, 4), dtype=np.uint8),
    np.zeros((8, 8, 3), dtype=np.float32),
])
def test_snapshot_rejects_invalid_frames(tmp_path: Path, frame: np.ndarray) -> None:
    with pytest.raises(ValueError):
        save_snapshot_frame(frame, tmp_path)


def test_snapshot_rejects_non_right_angle_rotation(tmp_path: Path) -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="bội số"):
        save_snapshot_frame(frame, tmp_path, rotation=45)
