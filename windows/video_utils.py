from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def fit_frame(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    if width <= 0 or height <= 0:
        raise ValueError("Kích thước khung hình phải lớn hơn 0.")
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError("Khung hình phải là mảng BGR có 3 kênh.")

    src_h, src_w = frame.shape[:2]
    if src_w <= 0 or src_h <= 0:
        raise ValueError("Khung hình nguồn rỗng.")

    scale = min(width / src_w, height / src_h)
    out_w = max(1, min(width, round(src_w * scale)))
    out_h = max(1, min(height, round(src_h * scale)))
    resized = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)

    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    x = (width - out_w) // 2
    y = (height - out_h) // 2
    canvas[y:y + out_h, x:x + out_w] = resized
    return canvas


def save_snapshot_frame(
    frame_rgb: np.ndarray,
    folder: Path,
    *,
    rotation: int = 0,
    mirror: bool = False,
) -> Path:
    """Save the latest decoded RGB preview frame as a uniquely named JPEG."""
    if not isinstance(frame_rgb, np.ndarray) or frame_rgb.ndim != 3 or frame_rgb.shape[2] != 3:
        raise ValueError("Ảnh chụp phải là khung RGB có 3 kênh.")
    if frame_rgb.dtype != np.uint8:
        raise ValueError("Ảnh chụp phải dùng định dạng uint8.")
    if rotation % 90 != 0:
        raise ValueError("Góc xoay phải là bội số của 90 độ.")

    image = Image.fromarray(np.ascontiguousarray(frame_rgb), mode="RGB")
    normalized_rotation = rotation % 360
    if normalized_rotation:
        image = image.rotate(-normalized_rotation, expand=True)
    if mirror:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = time.time_ns() % 1_000_000_000
    path = folder / f"wicam-{stamp}-{suffix:09d}.jpg"
    image.save(path, format="JPEG", quality=95, subsampling=0, optimize=True)
    return path
