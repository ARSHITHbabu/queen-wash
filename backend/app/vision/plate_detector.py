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


class DFinePlateDetector:
    """tinylens/license-plate-detector-{small,base}: D-FINE fine-tuned on Open Images plates.

    LICENCE: weights and code Apache-2.0; base weights ustc-community D-FINE (Apache-2.0);
    training data Open Images V7 boxes (CC BY 4.0) on CC BY 2.0 images. Published 2026-12-05 by
    a new publisher (see docs/COMMERCIAL_LICENSING_AUDIT.md for the provenance caveat).

    Input: RGB in [0, 1], resized to 640x640 WITHOUT keeping aspect ratio (as trained).
    Output: ``scores`` (1, 300, 1) sigmoid, ``boxes`` (1, 300, 4) normalised cx, cy, w, h.
    """

    INPUT = 640

    def __init__(self, model_path: Path, *, conf_threshold: float = 0.3, threads: int = 4, nms_iou: float = 0.6) -> None:
        ort = onnxruntime()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self._sess = ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self._input = self._sess.get_inputs()[0].name
        outs = [o.name for o in self._sess.get_outputs()]
        self._scores_i = outs.index("scores") if "scores" in outs else 0
        self._boxes_i = outs.index("boxes") if "boxes" in outs else 1
        self.name = f"tinylens:{model_path.parent.name}"
        self.version = model_path.parent.name
        self.conf_threshold = conf_threshold
        self.nms_iou = nms_iou

    def detect(self, frame_bgr: np.ndarray) -> list[PlateDetection]:
        import cv2  # noqa: PLC0415

        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(cv2.resize(frame_bgr, (self.INPUT, self.INPUT), interpolation=cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)
        x = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        res = self._sess.run(None, {self._input: x})
        scores, boxes = res[self._scores_i][0, :, 0], res[self._boxes_i][0]
        keep = np.nonzero(scores >= self.conf_threshold)[0]
        keep = keep[np.argsort(-scores[keep])]
        out: list[PlateDetection] = []
        for q in keep:
            cx, cy, bw, bh = (float(v) for v in boxes[q])
            box = Box((cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h).clamp(w, h)
            if box.w < 4 or box.h < 3:
                continue
            # DETR-style models rarely duplicate, but a cheap NMS guards against overlapping queries.
            if any(_iou(box, o.box) > self.nms_iou for o in out):
                continue
            out.append(PlateDetection(box, float(scores[q])))
        return out


def _iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1))
    iy = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    inter = ix * iy
    union = a.w * a.h + b.w * b.h - inter
    return inter / union if union > 0 else 0.0


def create_plate_detector(model_path: Path, *, threads: int = 4) -> YoloV9PlateDetector | DFinePlateDetector:
    """Pick the adapter from the model folder name (models/plate_detector/<name>/...onnx)."""
    if model_path.parent.name.startswith("tinylens-"):
        return DFinePlateDetector(model_path, threads=threads)
    return YoloV9PlateDetector(model_path, threads=threads)
