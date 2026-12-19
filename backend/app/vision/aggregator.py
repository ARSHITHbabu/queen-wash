"""Combine per-frame observations of one tracked vehicle into a single recognition result.

Voting: only format-valid readings vote, weighted by OCR confidence. The reported OCR
confidence is the mean model confidence of the readings that agree with the chosen plate;
``agreement`` is the share of valid readings that agree. Nothing is synthesised: if no
reading validates, the best raw text is reported with no canonical plate (-> review).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.domain import plates
from app.vision.analyzer import Observation
from app.vision.geometry import direction_allowed, in_roi, line_crossing
from app.vision.ocr_selection import completeness as _plate_completeness


@dataclass
class Reading:
    text: str
    canonical: str | None
    confident_format: bool
    confidence: float
    char_confidences: list[float]
    engine: str
    frame_index: int
    t: float
    score: float  # selection score for best crop
    plate_detection_confidence: float | None


@dataclass
class TrackSummary:
    track_id: str
    first_t: float
    last_t: float
    best_t: float
    frames_seen: int
    frames_in_roi: int
    plate_raw: str | None
    plate_canonical: str | None
    ocr_confidence: float | None
    char_confidences: list[float] | None
    plate_detection_confidence: float | None
    observations: int
    agreement: float | None
    alternatives: list[dict]
    vehicle_type: str | None
    vehicle_class: str | None
    detection_confidence: float | None
    max_area_ratio: float
    direction: str | None
    crossed_line: bool
    plate_colour: str | None
    snapshot_jpeg: bytes | None = None
    crop_jpeg: bytes | None = None
    engines: list[str] = field(default_factory=list)
    support: int | None = None  # independent readings (distinct engines per frame, summed over frames) equal to the chosen plate


def _completeness(canonical: str) -> int:
    return _plate_completeness(plates.analyse(canonical))


def _jpeg(img: np.ndarray, quality: int = 88) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""


class TrackAccumulator:
    def __init__(self, track_id: str, roi=None, trigger_line=None) -> None:
        self.track_id = track_id
        self.roi = roi
        self.line = trigger_line
        self.readings: list[Reading] = []
        self.support: Counter[str] = Counter()  # every engine's reading, every frame
        self.types: Counter[str] = Counter()
        self.classes: Counter[str] = Counter()
        self.colours: Counter[str] = Counter()
        self.first_t: float | None = None
        self.last_t = 0.0
        self.frames = 0
        self.frames_in_roi = 0
        self.max_det_conf: float | None = None
        self.max_area_ratio = 0.0
        self.prev_point: tuple[float, float] | None = None
        self.direction: str | None = None
        self.crossed = False
        self._best_snapshot: tuple[float, bytes, float] | None = None  # (score, jpeg, t)
        self._best_crop: tuple[float, bytes] | None = None
        self._frame_w = self._frame_h = 0

    def add(self, ob: Observation, frame: np.ndarray, t: float, frame_index: int) -> None:
        h, w = frame.shape[:2]
        self._frame_w, self._frame_h = w, h
        self.first_t = t if self.first_t is None else self.first_t
        self.last_t = t
        self.frames += 1
        box = ob.anchor_box
        point = box.bottom_center
        if in_roi(point, w, h, self.roi):
            self.frames_in_roi += 1
        if self.prev_point is not None and self.line:
            d = line_crossing(self.prev_point, point, w, h, self.line)
            if d and direction_allowed(d, self.line):
                self.crossed, self.direction = True, d
        self.prev_point = point
        if ob.vehicle:
            self.types[ob.vehicle.vehicle_type] += ob.vehicle.confidence
            self.classes[ob.vehicle.class_name] += 1
            self.max_det_conf = max(self.max_det_conf or 0.0, ob.vehicle.confidence)
            self.max_area_ratio = max(self.max_area_ratio, ob.vehicle.box.area / (w * h))
        if ob.plate_colour:
            self.colours[ob.plate_colour] += 1
        snap_score = box.area * (ob.confidence + 0.1)
        # Support = independent evidence: one vote per distinct OCR engine per frame. The same engine
        # reading the same crop twice (original + low-light enhanced) is not independent (audit finding).
        engines_for: dict[str, set[str]] = {}
        for rd in ob.readings or ([ob.ocr] if ob.ocr is not None else []):
            ra = plates.analyse(rd.text)
            if ra.canonical and ra.is_confident_format:
                engines_for.setdefault(ra.canonical, set()).add(rd.engine)
        for canon, engines in engines_for.items():
            self.support[canon] += len(engines)
        if ob.ocr is not None:
            a = ob.analysis or plates.analyse(ob.ocr.text)
            score = ob.ocr.confidence * (1.5 if a.is_confident_format else 1.0) * np.log1p(ob.sharpness or 1.0) * np.sqrt(ob.plate.box.area if ob.plate else 1)
            self.readings.append(
                Reading(ob.ocr.text, a.canonical, a.is_confident_format, ob.ocr.confidence, ob.ocr.char_confidences, ob.ocr.engine, frame_index, t, float(score), ob.plate.confidence if ob.plate else None)
            )
            if ob.plate_crop is not None and (self._best_crop is None or score > self._best_crop[0]):
                self._best_crop = (float(score), _jpeg(ob.plate_crop, 95))
            snap_score *= 1 + ob.ocr.confidence * 4  # prefer frames where the plate was readable
        if self._best_snapshot is None or snap_score > self._best_snapshot[0]:
            self._best_snapshot = (snap_score, _jpeg(frame), t)

    def summary(self) -> TrackSummary:
        valid = [r for r in self.readings if r.canonical and r.confident_format]
        votes: dict[str, list[Reading]] = defaultdict(list)
        for r in valid:
            votes[r.canonical].append(r)  # type: ignore[index]
        alternatives = sorted(
            ({"plate": k, "votes": len(v), "mean_confidence": round(float(np.mean([x.confidence for x in v])), 4)} for k, v in votes.items()),
            key=lambda d: (-d["votes"], -d["mean_confidence"]),
        )
        chosen_raw = chosen_canon = None
        ocr_conf = None
        chars = None
        plate_det = None
        agreement = None
        if votes:
            # Completeness (no truncation sign) first, then independent support (distinct engines per
            # frame, summed over frames), then summed confidence. Confidence alone let a truncated
            # read outvote complete ones (audit); frames are independent evidence, passes are not.
            chosen_canon = max(votes, key=lambda k: (_completeness(k), self.support.get(k, 0), sum(r.confidence for r in votes[k])))
            agree = votes[chosen_canon]
            best = max(agree, key=lambda r: r.confidence)
            chosen_raw = best.text
            ocr_conf = float(np.mean([r.confidence for r in agree]))
            chars = best.char_confidences or None
            plate_det = max((r.plate_detection_confidence for r in agree if r.plate_detection_confidence is not None), default=None)
            agreement = len(agree) / len(valid)
        elif self.readings:
            best = max(self.readings, key=lambda r: (r.canonical is not None, r.confidence))
            chosen_raw, ocr_conf, chars, plate_det = best.text, best.confidence, best.char_confidences or None, best.plate_detection_confidence
            chosen_canon = best.canonical
            alternatives = [{"plate": r.text, "votes": 1, "mean_confidence": round(r.confidence, 4)} for r in sorted(self.readings, key=lambda r: -r.confidence)[:5]]
        vt = self.types.most_common(1)[0][0] if self.types else None
        return TrackSummary(
            track_id=self.track_id,
            first_t=self.first_t or 0.0,
            last_t=self.last_t,
            best_t=self._best_snapshot[2] if self._best_snapshot else self.last_t,
            frames_seen=self.frames,
            frames_in_roi=self.frames_in_roi,
            plate_raw=chosen_raw,
            plate_canonical=chosen_canon,
            ocr_confidence=ocr_conf,
            char_confidences=chars,
            plate_detection_confidence=plate_det,
            observations=len(self.readings),
            agreement=agreement,
            alternatives=alternatives,
            vehicle_type=vt,
            vehicle_class=self.classes.most_common(1)[0][0] if self.classes else None,
            detection_confidence=self.max_det_conf,
            max_area_ratio=self.max_area_ratio,
            direction=self.direction,
            crossed_line=self.crossed,
            plate_colour=self.colours.most_common(1)[0][0] if self.colours else None,
            snapshot_jpeg=self._best_snapshot[1] if self._best_snapshot else None,
            crop_jpeg=self._best_crop[1] if self._best_crop else None,
            engines=sorted({r.engine for r in self.readings}),
            support=(self.support.get(chosen_canon, 0) if chosen_canon else None),
        )

    def has_confident_plate(self, min_reads: int = 3, min_conf: float = 0.9) -> bool:
        """True once enough agreeing confident reads exist (lets video jobs skip further OCR)."""
        counts = Counter(r.canonical for r in self.readings if r.canonical and r.confident_format and r.confidence >= min_conf)
        return bool(counts) and counts.most_common(1)[0][1] >= min_reads
