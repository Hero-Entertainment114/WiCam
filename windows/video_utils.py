"""Small, testable image helpers shared by the WiCam desktop receiver."""

from __future__ import annotations

import cv2
import numpy as np


def fit_frame(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize a BGR frame to the requested dimensions without stretching.

    The source aspect ratio is preserved. Unused space is letterboxed or
    pillarboxed with black pixels. This is suitable for fixed-size virtual
    camera devices such as OBS Virtual Camera.
    """
    if width <= 0 or height <= 0:
        raise ValueError("Kích thước đầu ra phải lớn hơn 0.")
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError("Khung hình phải là mảng ảnh BGR 3 kênh.")

    source_height, source_width = frame.shape[:2]
    if source_width <= 0 or source_height <= 0:
        raise ValueError("Kích thước khung hình nguồn không hợp lệ.")

    scale = min(width / source_width, height / source_height)
    resized_width = max(1, min(width, int(round(source_width * scale))))
    resized_height = max(1, min(height, int(round(source_height * scale))))
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    resized = cv2.resize(frame, (resized_width, resized_height), interpolation=interpolation)

    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    left = (width - resized_width) // 2
    top = (height - resized_height) // 2
    canvas[top : top + resized_height, left : left + resized_width] = resized
    return canvas
