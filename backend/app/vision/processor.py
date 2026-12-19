"""Source-independent tracking processor: frames in, per-vehicle track summaries out.

Used identically for recorded videos (jobs) and live streams (stream workers), which is
what lets uploaded footage be replaced by CCTV without touching the recognition logic.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.ingest.sources import Frame
from app.vision.aggregator import TrackAccumulator, TrackSummary
from app.vision.analyzer import FrameAnalyzer, FrameResult
from app.vision.tracker import ByteTracker


@dataclass
class EmitRules:
    min_frames: int = 2
    unidentified_min_frames: int = 3
    unidentified_min_area_ratio: float = 0.08
    require_line_crossing: bool = False
    require_roi: bool = False


@dataclass
class ProcessorStats:
    frames: int = 0
    vehicle_detections: int = 0
    plate_detections: int = 0
    ocr_runs: int = 0
    ms: dict[str, float] = field(default_factory=lambda: {"vehicle_detection": 0.0, "plate_detection": 0.0, "ocr": 0.0})


class TrackingProcessor:
    def __init__(self, analyzer: FrameAnalyzer, *, roi=None, trigger_line=None, sample_fps: float = 5.0, rules: EmitRules | None = None, prefix: str = "T") -> None:
        self.analyzer = analyzer
        self.roi = roi
        self.line = trigger_line
        self.rules = rules or EmitRules(require_line_crossing=bool(trigger_line), require_roi=bool(roi))
        # Keep tracks ~2 s after they disappear (occlusions, missed detections).
        self.tracker = ByteTracker(max_missed=max(3, int(sample_fps * 2)))
        self.tracks: dict[int, TrackAccumulator] = {}
        self.stats = ProcessorStats()
        self.prefix = prefix

    def process(self, frame: Frame) -> tuple[FrameResult, list[TrackSummary]]:
        lock = self.analyzer._lock
        if lock:
            lock.acquire()
        try:
            res = self.analyzer.detect(frame.image)
            vboxes = [ob.vehicle.box for ob in res.observations if ob.vehicle is not None]
            anchors = [self._anchor(ob, vboxes) for ob in res.observations]
            assignment, finished = self.tracker.update(anchors)
            t_ocr = time.perf_counter()
            for i, ob in enumerate(res.observations):
                tid = assignment.get(i)
                ob.track_id = tid
                acc = self.tracks.get(tid) if tid is not None else None
                if ob.plate is not None and (acc is None or not acc.has_confident_plate()):
                    self.analyzer.recognize(frame.image, ob)
                    self.stats.ocr_runs += 1
            res.timings_ms["ocr"] = (time.perf_counter() - t_ocr) * 1000
        finally:
            if lock:
                lock.release()
        for i, ob in enumerate(res.observations):
            if ob.track_id is None:
                continue
            acc = self.tracks.setdefault(ob.track_id, TrackAccumulator(f"{self.prefix}{ob.track_id}", self.roi, self.line))
            acc.add(ob, frame.image, frame.t, frame.index)
        self.stats.frames += 1
        self.stats.vehicle_detections += sum(1 for o in res.observations if o.vehicle)
        self.stats.plate_detections += sum(1 for o in res.observations if o.plate)
        for k, v in res.timings_ms.items():
            self.stats.ms[k] = self.stats.ms.get(k, 0.0) + v
        summaries = [self.tracks.pop(t.id).summary() for t in finished if t.id in self.tracks]
        return res, summaries

    def _anchor(self, ob, vboxes):
        """Tracking anchor of one observation. A plate seen WITHOUT a vehicle box (the detector missed
        the vehicle this frame, or the box was cut by the frame edge) is anchored to the live VEHICLE
        track whose predicted box contains the plate centre - when exactly one does - so its readings
        join that vehicle instead of starting a plate-only track (capability audit: a bus video split
        into a bus track and plate-only fragments, and the visit lost its BUS category)."""
        if ob.vehicle is not None or ob.plate is None:
            return (ob.anchor_box, ob.confidence)
        cx, cy = ob.plate.box.center
        hosts = []
        for t in self.tracker.tracks:
            acc = self.tracks.get(t.id)
            if acc is None or not acc.types:  # only tracks that are vehicles
                continue
            pb = t.predicted()
            if any(pb.iou(vb) >= 0.2 for vb in vboxes):
                continue  # the vehicle itself was detected this frame: it keeps its own track
            mx, my = pb.w * 0.08, pb.h * 0.08
            if pb.x1 - mx <= cx <= pb.x2 + mx and pb.y1 - my <= cy <= pb.y2 + my:
                hosts.append(t)
        if len(hosts) == 1:
            ob.association = "track"
            return (hosts[0].predicted(), max(ob.confidence, self.tracker.high))
        if len(hosts) > 1:
            ob.association = "ambiguous"
        return (ob.anchor_box, ob.confidence)

    def flush(self) -> list[TrackSummary]:
        self.tracker.flush()
        out = [acc.summary() for acc in self.tracks.values()]
        self.tracks.clear()
        return out

    def qualifies(self, s: TrackSummary) -> tuple[bool, str]:
        r = self.rules
        if s.frames_seen < r.min_frames and not s.plate_raw:
            return False, "too few frames"
        if r.require_roi and s.frames_in_roi == 0:
            return False, "outside detection region"
        if r.require_line_crossing and not s.crossed_line:
            return False, "did not cross trigger line"
        if s.vehicle_type is None and not s.plate_canonical:
            # Text that never formed a valid plate and no vehicle was ever detected with it: a fragment
            # or a sign/sticker. Reported in the job summary, not emitted as an arrival.
            return False, "plate-only text without a valid plate or a vehicle"
        if not s.plate_raw:
            if s.vehicle_type is None:
                return False, "no vehicle and no plate"
            if s.frames_seen < r.unidentified_min_frames or s.max_area_ratio < r.unidentified_min_area_ratio:
                return False, "vehicle too small/brief to treat as an arrival"
        return True, "ok"
