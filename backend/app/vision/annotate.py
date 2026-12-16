"""Draw detections, plates, track IDs, ROI and trigger line on frames."""

from __future__ import annotations

import cv2
import numpy as np

from app.vision.analyzer import FrameResult

BLUE, GREEN, ORANGE, RED, YELLOW, WHITE = (235, 140, 30), (60, 190, 60), (0, 150, 255), (50, 50, 230), (0, 220, 255), (255, 255, 255)


def _label(img, text: str, x: int, y: int, color) -> None:
    scale = max(0.5, min(img.shape[1] / 1600, 1.4))
    thick = max(1, int(scale * 2))
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    y = max(th + 6, y)
    cv2.rectangle(img, (x, y - th - 6), (x + tw + 6, y + 2), color, -1)
    cv2.putText(img, text, (x + 3, y - 3), cv2.FONT_HERSHEY_SIMPLEX, scale, WHITE, thick, cv2.LINE_AA)


def draw(frame: np.ndarray, result: FrameResult, *, threshold: float, roi=None, line=None, track_labels: dict[int, str] | None = None) -> np.ndarray:
    img = frame.copy()
    h, w = img.shape[:2]
    lw = max(2, w // 600)
    if roi and len(roi) >= 3:
        pts = np.array([[int(x * w), int(y * h)] for x, y in roi], np.int32)
        cv2.polylines(img, [pts], True, YELLOW, lw)
    if line and "start" in line:
        a = (int(line["start"][0] * w), int(line["start"][1] * h))
        b = (int(line["end"][0] * w), int(line["end"][1] * h))
        cv2.line(img, a, b, (255, 0, 255), lw + 1)
    for i, ob in enumerate(result.observations):
        if ob.vehicle:
            b = ob.vehicle.box
            c = BLUE if ob.in_roi else (150, 150, 150)
            cv2.rectangle(img, (int(b.x1), int(b.y1)), (int(b.x2), int(b.y2)), c, lw)
            tag = f"{ob.vehicle.vehicle_type} {ob.vehicle.confidence:.2f}"
            if ob.track_id is not None:
                tag = f"#{ob.track_id} " + tag
            _label(img, tag, int(b.x1), int(b.y1), c)
        if ob.plate:
            b = ob.plate.box
            if ob.ocr and ob.analysis and ob.analysis.is_confident_format and ob.ocr.confidence >= threshold:
                c, text = GREEN, f"{ob.analysis.display} {ob.ocr.confidence:.2f}"
            elif ob.ocr:
                c, text = ORANGE, f"{ob.ocr.text}? {ob.ocr.confidence:.2f}"
            else:
                c, text = RED, "plate (unread)"
            cv2.rectangle(img, (int(b.x1), int(b.y1)), (int(b.x2), int(b.y2)), c, lw)
            _label(img, text, int(b.x1), int(b.y2) + 28, c)
    return img
