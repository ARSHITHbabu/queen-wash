"""Multi-object vehicle tracker (ByteTrack-style two-stage association).

A small, dependency-free implementation: constant-velocity box prediction, greedy IoU
association of high-confidence detections first, then low-confidence ones, with a
centre-distance fallback for the low frame rates used on CPU (2-5 fps sampling).
Tracking IDs are only meaningful within one source/job; cross-camera identity is decided
by plate matching in the business layer.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from app.vision.types import Box


@dataclass
class Track:
    id: int
    box: Box
    confidence: float
    hits: int = 1
    missed: int = 0
    velocity: tuple[float, float] = (0.0, 0.0)
    payload: Any = None
    centers: list[tuple[float, float]] = field(default_factory=list)
    gap_aware: bool = True

    def predicted(self) -> Box:
        # Constant velocity over every frame since the last observation (OC-SORT style), not
        # just one frame: after k missed frames the vehicle has moved k + 1 steps.
        vx, vy = self.velocity
        steps = self.missed + 1 if self.gap_aware else 1
        return self.box.offset(vx * steps, vy * steps)


class ByteTracker:
    def __init__(
        self, *, high_threshold: float = 0.5, match_iou: float = 0.25, low_match_iou: float = 0.4, max_missed: int = 8, min_hits: int = 1, gap_aware: bool = True
    ) -> None:
        self.gap_aware = gap_aware  # False = pre-audit behaviour (kept for the tracking evaluation)
        self.high = high_threshold
        self.match_iou = match_iou
        self.low_match_iou = low_match_iou
        self.max_missed = max_missed
        self.min_hits = min_hits
        self.tracks: list[Track] = []
        self._ids = itertools.count(1)

    @staticmethod
    def _close(track: Track, det: Box) -> bool:
        pb = track.predicted()
        cx, cy = pb.center
        dx, dy = det.center
        scale = max(pb.w, pb.h, 1.0)
        size_ratio = det.area / pb.area if pb.area > 0 else 0
        return ((cx - dx) ** 2 + (cy - dy) ** 2) ** 0.5 < 0.6 * scale and 0.4 < size_ratio < 2.5

    def _associate(self, tracks: list[Track], dets: list[tuple[int, Box, float]], iou_thr: float):
        pairs = []
        for ti, t in enumerate(tracks):
            pb = t.predicted()
            for dj, (_, box, _) in enumerate(dets):
                iou = pb.iou(box)
                if iou >= iou_thr or self._close(t, box):
                    pairs.append((iou + (0.01 if iou >= iou_thr else 0), ti, dj))
        pairs.sort(reverse=True)
        used_t, used_d, matches = set(), set(), []
        for _, ti, dj in pairs:
            if ti in used_t or dj in used_d:
                continue
            used_t.add(ti)
            used_d.add(dj)
            matches.append((ti, dj))
        return matches, [i for i in range(len(tracks)) if i not in used_t], [j for j in range(len(dets)) if j not in used_d]

    def update(self, detections: list[tuple[Box, float]]) -> tuple[dict[int, int], list[Track]]:
        """Returns ({detection_index: track_id}, finished_tracks)."""
        indexed = [(i, b, c) for i, (b, c) in enumerate(detections)]
        high = [d for d in indexed if d[2] >= self.high]
        low = [d for d in indexed if d[2] < self.high]
        assignment: dict[int, int] = {}

        m1, unmatched_t, unmatched_high = self._associate(self.tracks, high, self.match_iou)
        for ti, dj in m1:
            self._apply(self.tracks[ti], high[dj])
            assignment[high[dj][0]] = self.tracks[ti].id
        remaining = [self.tracks[i] for i in unmatched_t]
        m2, unmatched_t2, _ = self._associate(remaining, low, self.low_match_iou)
        for ti, dj in m2:
            self._apply(remaining[ti], low[dj])
            assignment[low[dj][0]] = remaining[ti].id
        for ti in unmatched_t2:
            remaining[ti].missed += 1
        for dj in unmatched_high:
            idx, box, conf = high[dj]
            t = Track(id=next(self._ids), box=box, confidence=conf, centers=[box.bottom_center], gap_aware=self.gap_aware)
            self.tracks.append(t)
            assignment[idx] = t.id
        finished = [t for t in self.tracks if t.missed > self.max_missed]
        self.tracks = [t for t in self.tracks if t.missed <= self.max_missed]
        return assignment, finished

    @staticmethod
    def _apply(t: Track, det: tuple[int, Box, float]) -> None:
        _, box, conf = det
        (ox, oy), (nx, ny) = t.box.center, box.center
        # Re-acquired after a gap: the displacement spans missed + 1 frames (observation-centric
        # velocity, as in OC-SORT); treating it as one frame overshoots the next prediction.
        steps = t.missed + 1 if t.gap_aware else 1
        vx, vy = (nx - ox) / steps, (ny - oy) / steps
        t.velocity = (0.6 * vx + 0.4 * t.velocity[0], 0.6 * vy + 0.4 * t.velocity[1])
        t.box, t.confidence = box, conf
        t.hits += 1
        t.missed = 0
        t.centers.append(box.bottom_center)

    def flush(self) -> list[Track]:
        done, self.tracks = self.tracks, []
        return done
