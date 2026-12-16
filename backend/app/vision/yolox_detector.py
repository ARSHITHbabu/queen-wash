"""Vehicle detection with Megvii YOLOX (Apache-2.0) official ONNX exports, run on ONNX Runtime.

Pre/post-processing follows the reference implementation
(yolox/data/data_augment.py::preproc and yolox/utils/demo_utils.py::demo_postprocess):
BGR 0-255 input, top-left letterbox padded with 114, grid/stride decoding, obj*cls scores.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.vision.runtime import create_session
from app.vision.types import Box, VehicleDetection

# COCO class id -> (label, domain vehicle type)
COCO_VEHICLES = {2: ("car", "CAR"), 3: ("motorcycle", "BIKE"), 5: ("bus", "BUS"), 7: ("truck", "LORRY")}


class YoloxVehicleDetector:
    def __init__(self, model_path: Path, *, conf_threshold: float = 0.35, nms_threshold: float = 0.5, threads: int = 4) -> None:
        self.model_path = model_path
        self.name = f"yolox:{model_path.stem}"
        self.version = model_path.stem
        self.session = create_session(model_path, threads)
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_h, self.input_w = int(inp.shape[2]), int(inp.shape[3])
        self.conf_threshold = conf_threshold
        self.nms_threshold = nms_threshold
        self._grids, self._strides = self._make_grids()

    def _make_grids(self) -> tuple[np.ndarray, np.ndarray]:
        grids, strides = [], []
        for stride in (8, 16, 32):
            hs, ws = self.input_h // stride, self.input_w // stride
            xv, yv = np.meshgrid(np.arange(ws), np.arange(hs))
            grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
            grids.append(grid)
            strides.append(np.full((*grid.shape[:2], 1), stride))
        return np.concatenate(grids, 1).astype(np.float32), np.concatenate(strides, 1).astype(np.float32)

    def _preprocess(self, img: np.ndarray) -> tuple[np.ndarray, float]:
        padded = np.full((self.input_h, self.input_w, 3), 114, dtype=np.uint8)
        r = min(self.input_h / img.shape[0], self.input_w / img.shape[1])
        resized = cv2.resize(img, (int(img.shape[1] * r), int(img.shape[0] * r)), interpolation=cv2.INTER_LINEAR)
        padded[: resized.shape[0], : resized.shape[1]] = resized
        blob = np.ascontiguousarray(padded.transpose(2, 0, 1), dtype=np.float32)[None]
        return blob, r

    def detect(self, frame_bgr: np.ndarray) -> list[VehicleDetection]:
        blob, ratio = self._preprocess(frame_bgr)
        out = self.session.run(None, {self.input_name: blob})[0]  # [1, N, 85]
        out = out.copy()
        out[..., :2] = (out[..., :2] + self._grids) * self._strides
        out[..., 2:4] = np.exp(out[..., 2:4]) * self._strides
        pred = out[0]
        obj = pred[:, 4:5]
        cls_scores = pred[:, 5:] * obj
        ids = np.array(list(COCO_VEHICLES), dtype=np.int64)
        scores = cls_scores[:, ids]
        best = scores.argmax(1)
        best_score = scores[np.arange(len(scores)), best]
        keep = best_score >= self.conf_threshold
        if not keep.any():
            return []
        boxes = pred[keep, :4]
        cls = ids[best[keep]]
        conf = best_score[keep]
        xyxy = np.empty_like(boxes)
        xyxy[:, 0] = boxes[:, 0] - boxes[:, 2] / 2
        xyxy[:, 1] = boxes[:, 1] - boxes[:, 3] / 2
        xyxy[:, 2] = boxes[:, 0] + boxes[:, 2] / 2
        xyxy[:, 3] = boxes[:, 1] + boxes[:, 3] / 2
        xyxy /= ratio
        # Class-agnostic NMS: a pickup should not appear as both "car" and "truck".
        rects = [[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in xyxy]
        idx = cv2.dnn.NMSBoxes(rects, conf.astype(float).tolist(), self.conf_threshold, self.nms_threshold)
        h, w = frame_bgr.shape[:2]
        dets = []
        for i in np.array(idx).flatten().tolist():
            label, vtype = COCO_VEHICLES[int(cls[i])]
            dets.append(VehicleDetection(Box(*xyxy[i].tolist()).clamp(w, h), float(conf[i]), label, vtype))
        dets.sort(key=lambda d: d.box.area, reverse=True)
        return dets
