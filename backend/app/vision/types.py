"""Model-independent vision data types and the interfaces each model adapter implements.

Swapping a model (fine-tuned OCR, commercial SDK, camera-side ANPR) means writing a new
adapter for one of these protocols; nothing above the vision layer changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


@dataclass
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def w(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def h(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def center(self) -> tuple[float, float]:
        return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2

    @property
    def bottom_center(self) -> tuple[float, float]:
        return (self.x1 + self.x2) / 2, self.y2

    def clamp(self, width: int, height: int) -> Box:
        return Box(max(0, self.x1), max(0, self.y1), min(width, self.x2), min(height, self.y2))

    def as_list(self) -> list[float]:
        return [round(self.x1, 1), round(self.y1, 1), round(self.x2, 1), round(self.y2, 1)]

    def iou(self, o: Box) -> float:
        ix = max(0.0, min(self.x2, o.x2) - max(self.x1, o.x1))
        iy = max(0.0, min(self.y2, o.y2) - max(self.y1, o.y1))
        inter = ix * iy
        union = self.area + o.area - inter
        return inter / union if union > 0 else 0.0

    def contains_fraction(self, inner: Box) -> float:
        """Fraction of ``inner`` that lies inside this box."""
        ix = max(0.0, min(self.x2, inner.x2) - max(self.x1, inner.x1))
        iy = max(0.0, min(self.y2, inner.y2) - max(self.y1, inner.y1))
        return (ix * iy) / inner.area if inner.area > 0 else 0.0

    def offset(self, dx: float, dy: float) -> Box:
        return Box(self.x1 + dx, self.y1 + dy, self.x2 + dx, self.y2 + dy)


@dataclass
class VehicleDetection:
    box: Box
    confidence: float
    class_name: str  # model label, e.g. "car", "truck"
    vehicle_type: str  # domain VehicleType


@dataclass
class PlateDetection:
    box: Box
    confidence: float | None  # None when not produced by a detector (full-frame close-up fallback)
    method: str = "detector"  # "detector" | "full_frame"


@dataclass
class OcrResult:
    text: str  # raw text as read (no domain normalisation)
    confidence: float  # mean per-character probability (0..1) as reported by the model
    char_confidences: list[float] = field(default_factory=list)
    engine: str = ""
    lines: int = 1
    min_char_confidence: float | None = None
    # Which image the engine read: "original" crop, "enhanced" (low-light CLAHE) or "lines"
    # (two-line plate read row by row). Variants of ONE crop are correlated, not independent evidence.
    variant: str = "original"


class VehicleDetector(Protocol):
    name: str
    version: str

    def detect(self, frame_bgr: np.ndarray) -> list[VehicleDetection]: ...


class PlateDetector(Protocol):
    name: str
    version: str

    def detect(self, frame_bgr: np.ndarray) -> list[PlateDetection]: ...


class PlateRecognizer(Protocol):
    name: str
    version: str

    def recognize(self, crop_bgr: np.ndarray) -> OcrResult | None: ...
