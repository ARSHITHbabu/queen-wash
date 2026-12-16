"""Motion gating for live camera streams (audit 2026-12, docs/MULTI_CAMERA_PERFORMANCE.md).

Measured on the audit laptop, the full pipeline (vehicle -> plate -> OCR) sustains only about
2-3 analysed frames/s in total, so analysing an empty, unchanging scene wastes the CPU that other
cameras need. A wash-bay camera is idle much of the time.

A sampled frame is analysed when ANY of these holds (conservative by design):
  * a vehicle track is still active (never interrupt tracking of a vehicle in view);
  * more than ``min_changed_fraction`` of a downscaled grey frame changed by more than
    ``pixel_delta`` since the previous sampled frame (something is moving);
  * ``keepalive_seconds`` have passed since the last analysed frame (a stationary vehicle that
    arrived between samples is still found).
Skipping only ever delays analysis by at most ``keepalive_seconds``; it never alters results.
"""

from __future__ import annotations

import cv2
import numpy as np


class MotionGate:
    def __init__(self, *, min_changed_fraction: float = 0.003, pixel_delta: int = 18, keepalive_seconds: float = 2.0, width: int = 160) -> None:
        self.min_changed_fraction = min_changed_fraction
        self.pixel_delta = pixel_delta
        self.keepalive_seconds = keepalive_seconds
        self.width = width
        self._prev: np.ndarray | None = None
        self._last_analysed: float | None = None
        self.analysed = 0
        self.skipped = 0

    def _small(self, image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        sw = max(16, min(self.width, w))
        sh = max(9, int(round(h * sw / w)))
        g = cv2.cvtColor(cv2.resize(image, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(g, (5, 5), 0)

    def should_analyse(self, image: np.ndarray, now: float, *, active_tracks: bool) -> bool:
        small = self._small(image)
        prev, self._prev = self._prev, small
        moving = prev is None or prev.shape != small.shape or float((cv2.absdiff(prev, small) > self.pixel_delta).mean()) > self.min_changed_fraction
        due = self._last_analysed is None or now - self._last_analysed >= self.keepalive_seconds
        if active_tracks or moving or due:
            self._last_analysed = now
            self.analysed += 1
            return True
        self.skipped += 1
        return False
