"""Per-frame analysis: vehicles -> plates -> association -> crops -> OCR -> plate validation.

Input-source agnostic: it receives a BGR numpy frame from any adapter (upload, video file,
RTSP, webcam) and returns model-independent observations.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.domain import plates
from app.vision.geometry import in_roi
from app.vision.ocr import classify_plate_colour, sharpness
from app.vision.registry import LoadedModels
from app.vision.types import Box, OcrResult, PlateDetection, VehicleDetection


@dataclass
class AnalyzerParams:
    min_vehicle_confidence: float = 0.35
    min_plate_confidence: float = 0.35
    min_vehicle_area_ratio: float = 0.0
    min_plate_width_px: int = 18
    crop_search_min_side: int = 160  # search vehicle crops when no plate found on the full frame
    roi: list[list[float]] | None = None


@dataclass
class Observation:
    vehicle: VehicleDetection | None
    plate: PlateDetection | None
    in_roi: bool = True
    ocr: OcrResult | None = None
    readings: list[OcrResult] = field(default_factory=list)
    analysis: plates.PlateAnalysis | None = None
    plate_crop: np.ndarray | None = None
    plate_colour: str | None = None
    sharpness: float | None = None
    enhanced: bool = False
    track_id: int | None = None

    @property
    def anchor_box(self) -> Box:
        return self.vehicle.box if self.vehicle else self.plate.box  # type: ignore[union-attr]

    @property
    def confidence(self) -> float:
        return self.vehicle.confidence if self.vehicle else ((self.plate.confidence or 0.0) if self.plate else 0.0)


@dataclass
class FrameResult:
    observations: list[Observation]
    width: int
    height: int
    timings_ms: dict[str, float] = field(default_factory=dict)


def _expand(box: Box, w: int, h: int, fx: float, fy: float) -> Box:
    dx, dy = box.w * fx, box.h * fy
    return Box(box.x1 - dx, box.y1 - dy, box.x2 + dx, box.y2 + dy).clamp(w, h)


def _crop(frame: np.ndarray, box: Box) -> np.ndarray:
    x1, y1, x2, y2 = (int(round(v)) for v in (box.x1, box.y1, box.x2, box.y2))
    return frame[y1:y2, x1:x2].copy()


def _enhance_low_light(crop: np.ndarray) -> np.ndarray | None:
    """CLAHE on luminance for dark/low-contrast plates (night, shadow). Returns None if not needed."""
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
    l_chan = lab[..., 0]
    if l_chan.mean() > 95 and l_chan.std() > 35:
        return None
    lab[..., 0] = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4)).apply(l_chan)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


class FrameAnalyzer:
    def __init__(self, models: LoadedModels, params: AnalyzerParams, inference_lock=None) -> None:
        if not (models.vehicle and models.plate and models.ocr):
            missing = ", ".join(models.errors) or "models not loaded"
            raise RuntimeError(f"AI pipeline unavailable: {missing}")
        self.m = models
        self.p = params
        self._lock = inference_lock

    def engine_info(self) -> dict:
        return {"vehicle_detector": self.m.vehicle.name, "plate_detector": self.m.plate.name, "ocr": self.m.ocr.name, "ocr_version": self.m.ocr.version}

    # ---------------------------------------------------------------- detection
    def detect(self, frame: np.ndarray) -> FrameResult:
        h, w = frame.shape[:2]
        t0 = time.perf_counter()
        vehicles = [
            v
            for v in self.m.vehicle.detect(frame)
            if v.confidence >= self.p.min_vehicle_confidence and v.box.area / (w * h) >= self.p.min_vehicle_area_ratio
        ]
        t1 = time.perf_counter()
        plates_found = [p for p in self.m.plate.detect(frame) if p.confidence >= self.p.min_plate_confidence]
        # Small plates on large frames: search inside each sizeable vehicle lacking a plate.
        assigned = self._associate(vehicles, plates_found)
        for vi, v in enumerate(vehicles):
            if vi in assigned.values() or min(v.box.w, v.box.h) < self.p.crop_search_min_side:
                continue
            region = _expand(v.box, w, h, 0.05, 0.05)
            sub = _crop(frame, region)
            if sub.size == 0:
                continue
            for p in self.m.plate.detect(sub):
                if p.confidence >= self.p.min_plate_confidence:
                    plates_found.append(PlateDetection(p.box.offset(region.x1, region.y1), p.confidence))
        if not plates_found and not vehicles and w / max(h, 1) >= 2.0:
            # Close-up upload of a plate itself (no scene): read the whole image. Flagged, no score invented.
            plates_found.append(PlateDetection(Box(0, 0, w, h), None, method="full_frame"))
        t2 = time.perf_counter()
        assigned = self._associate(vehicles, plates_found)
        obs: list[Observation] = []
        used_plates = set(assigned)
        plate_for_vehicle = {vi: pi for pi, vi in assigned.items()}
        for vi, v in enumerate(vehicles):
            p = plates_found[plate_for_vehicle[vi]] if vi in plate_for_vehicle else None
            obs.append(Observation(vehicle=v, plate=p, in_roi=in_roi(v.box.bottom_center, w, h, self.p.roi)))
        for pi, p in enumerate(plates_found):
            if pi not in used_plates:
                obs.append(Observation(vehicle=None, plate=p, in_roi=in_roi(p.box.center, w, h, self.p.roi)))
        return FrameResult(obs, w, h, {"vehicle_detection": (t1 - t0) * 1000, "plate_detection": (t2 - t1) * 1000})

    @staticmethod
    def _associate(vehicles: list[VehicleDetection], plate_dets: list[PlateDetection]) -> dict[int, int]:
        """plate index -> vehicle index. Each vehicle keeps its most confident contained plate."""
        best_for_vehicle: dict[int, tuple[float, int]] = {}
        for pi, p in enumerate(plate_dets):
            cands = [(v.box.area, vi) for vi, v in enumerate(vehicles) if v.box.contains_fraction(p.box) >= 0.7]
            if not cands:
                continue
            _, vi = min(cands)  # innermost vehicle
            pc = p.confidence or 0.0
            if vi not in best_for_vehicle or pc > best_for_vehicle[vi][0]:
                best_for_vehicle[vi] = (pc, pi)
        return {pi: vi for vi, (_, pi) in best_for_vehicle.items()}

    # ---------------------------------------------------------------- OCR
    def recognize(self, frame: np.ndarray, ob: Observation) -> None:
        if ob.plate is None or ob.plate.box.w < self.p.min_plate_width_px:
            return
        h, w = frame.shape[:2]
        crop = frame.copy() if ob.plate.method == "full_frame" else _crop(frame, _expand(ob.plate.box, w, h, 0.06, 0.14))
        if crop.size == 0:
            return
        ob.plate_crop = crop
        ob.plate_colour = classify_plate_colour(crop)
        ob.sharpness = sharpness(crop)
        out = self.m.ocr.recognize_all(crop)
        readings = list(out.readings)
        best = out.best
        enhanced = _enhance_low_light(crop)
        if enhanced is not None:
            out2 = self.m.ocr.recognize_all(enhanced)
            readings += out2.readings
            if out2.best is not None:
                cand = [r for r in (best, out2.best) if r is not None]
                best = max(cand, key=lambda r: (plates.analyse(r.text).is_confident_format, plates.analyse(r.text).is_valid, r.confidence))
                ob.enhanced = best is out2.best
        ob.readings = readings
        ob.ocr = best
        ob.analysis = plates.analyse(best.text) if best else None

    def analyze(self, frame: np.ndarray, *, ocr: bool = True) -> FrameResult:
        lock = self._lock
        if lock:
            lock.acquire()
        try:
            res = self.detect(frame)
            t = time.perf_counter()
            if ocr:
                for ob in res.observations:
                    self.recognize(frame, ob)
            res.timings_ms["ocr"] = (time.perf_counter() - t) * 1000
            return res
        finally:
            if lock:
                lock.release()
