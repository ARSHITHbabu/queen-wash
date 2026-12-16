"""Licence-plate localisation using open-image-models YOLOv9 ONNX exports.

LICENCE NOTE: the open-image-models code is MIT, but its author states the YOLOv9 plate
weights were trained with the GPL-3.0 YOLOv9 codebase on web-scraped images and that the
weights' licence is unclear. They are used here for local development and evaluation only and
are marked "not cleared for commercial production" in docs/LICENCES.md. Replace them with a
detector trained on an MIT/Apache base (or cleared commercially) before go-live; only this
adapter changes.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.vision.runtime import onnxruntime
from app.vision.types import Box, PlateDetection


class YoloV9PlateDetector:
    def __init__(self, model_path: Path, *, conf_threshold: float = 0.3, threads: int = 4) -> None:
        ort = onnxruntime()
        from open_image_models import create_detector  # noqa: PLC0415

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self._det = create_detector(
            str(model_path), backend="yolo_v9", class_labels=("License Plate",), conf_thresh=conf_threshold, providers=["CPUExecutionProvider"], sess_options=opts
        )
        self.name = f"open-image-models:{model_path.stem}"
        self.version = model_path.stem
        self.conf_threshold = conf_threshold

    def detect(self, frame_bgr: np.ndarray) -> list[PlateDetection]:
        h, w = frame_bgr.shape[:2]
        out = []
        for d in self._det.predict(frame_bgr):
            bb = d.bounding_box
            box = Box(float(bb.x1), float(bb.y1), float(bb.x2), float(bb.y2)).clamp(w, h)
            if box.w >= 4 and box.h >= 3:
                out.append(PlateDetection(box, float(d.confidence)))
        return out
