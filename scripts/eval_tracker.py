"""Tracker evaluation on SYNTHETIC trajectories with exact ground truth.

No labelled multi-object tracking footage of a car wash is available (see docs/DATASET_EVALUATION.md),
so this measures the tracker's association logic in isolation on generated scenes that mimic the
Queen Wash cameras at CPU sampling rates (2-5 fps):

  queue      vehicles enter one after another along a lane, stop-and-go, with gaps
  side       two lanes, vehicles side by side moving in parallel
  overtake   a faster vehicle passes a slower one (boxes overlap while passing)
  crossing   vehicles moving in opposite directions crossing in front of the camera

Each scenario is run with detection drop-out rates (missed detections) of 0 %, 20 % and 40 %, box
jitter, occasional low-confidence detections and false positives, over many random seeds.

Metrics (per standard MOT definitions, simplified):
  id_switches     a GT object's matched track id changes between frames
  fragments_per_gt distinct track ids assigned to one GT object (1.0 = ideal)
  purity          share of a track's matched frames that belong to its majority GT object
  false_tracks    tracks whose detections are mostly false positives
  idf1-like       2*IDTP / (GT dets + track dets) with one-to-one GT<->track identity matching

Usage: backend/.venv/Scripts/python.exe scripts/eval_tracker.py [--seeds 200]
Writes docs/evaluation/tracker_eval.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.vision.tracker import ByteTracker  # noqa: E402
from app.vision.types import Box  # noqa: E402

W, H = 1920, 1080


def _vehicle(start_f: int, x0: float, y0: float, vx: float, vy: float, w: float, h: float, stop=None):
    return {"start": start_f, "x": x0, "y": y0, "vx": vx, "vy": vy, "w": w, "h": h, "stop": stop}


def scenario(name: str, rng: random.Random, fps: float) -> list[dict]:
    k = 5.0 / fps  # motion per sampled frame scales with the sampling interval
    if name == "queue":
        # One lane, same speed, bumper gaps >= 15 % of a car length; the whole queue stops and
        # starts together (stop-and-go at the wash entrance).
        out, f = [], 0
        speed = rng.uniform(55, 80) * k
        stop = (rng.randint(8, 14), rng.randint(2, 6))
        y = 450 + rng.uniform(-30, 30)
        for _ in range(rng.randint(3, 5)):
            w = rng.uniform(380, 460)
            out.append(_vehicle(f, -300, y + rng.uniform(-10, 10), speed, 0, w, rng.uniform(230, 280), stop=stop))
            f += int(-(-(1.15 * 460) // speed)) + rng.randint(0, 3)
        return out
    if name == "side":
        return [
            _vehicle(0, -300, 300, rng.uniform(60, 75) * k, 0, 400, 240),
            _vehicle(rng.randint(0, 2), -320, 640, rng.uniform(60, 75) * k, 0, 420, 250),
        ]
    if name == "overtake":
        return [
            _vehicle(0, 200, 470, 30 * k, 0, 420, 250),
            _vehicle(2, -400, 430, 95 * k, 0, 430, 260),
        ]
    if name == "crossing":
        return [
            _vehicle(0, -300, 420, 80 * k, 0, 400, 240),
            _vehicle(0, W + 50, 470, -80 * k, 0, 400, 240),
        ]
    raise ValueError(name)


def gt_boxes(v: dict, f: int) -> Box | None:
    t = f - v["start"]
    if t < 0:
        return None
    if v["stop"]:
        s_at, s_len = v["stop"]
        # frames spent stopped since this vehicle appeared
        stopped = max(0, min(f, s_at + s_len) - max(s_at, v["start"]))
        t = t - stopped
    x, y = v["x"] + v["vx"] * t, v["y"] + v["vy"] * t
    b = Box(x, y, x + v["w"], y + v["h"])
    visible = min(b.x2, W) - max(b.x1, 0)
    if visible < 0.35 * v["w"]:
        return None
    return b.clamp(W, H)


def run_once(name: str, seed: int, drop: float, fps: float, gap_aware: bool) -> dict:
    rng = random.Random(seed)
    vehicles = scenario(name, rng, fps)
    tracker = ByteTracker(max_missed=max(3, int(fps * 2)), gap_aware=gap_aware)
    det_rng = random.Random(seed * 7919 + int(drop * 100))
    frames = 140
    gt_track_seq: dict[int, list[int | None]] = defaultdict(list)  # gt -> matched track per frame it is present
    track_gt: dict[int, Counter] = defaultdict(Counter)
    gt_dets = trk_dets = 0
    pair_counts: Counter = Counter()
    for f in range(frames):
        dets, owners = [], []
        for gi, v in enumerate(vehicles):
            b = gt_boxes(v, f)
            if b is None:
                continue
            gt_dets += 1
            if det_rng.random() < drop:
                gt_track_seq[gi].append(None)
                continue
            j = 0.03 * b.w
            jb = Box(b.x1 + det_rng.gauss(0, j), b.y1 + det_rng.gauss(0, j), b.x2 + det_rng.gauss(0, j), b.y2 + det_rng.gauss(0, j))
            conf = det_rng.uniform(0.25, 0.5) if det_rng.random() < 0.15 else det_rng.uniform(0.55, 0.95)
            dets.append((jb, conf))
            owners.append(gi)
        if det_rng.random() < 0.05:  # false positive
            x, y = det_rng.uniform(0, W - 200), det_rng.uniform(0, H - 150)
            dets.append((Box(x, y, x + det_rng.uniform(80, 300), y + det_rng.uniform(60, 200)), det_rng.uniform(0.5, 0.7)))
            owners.append(None)
        assign, _ = tracker.update(dets)
        for di, owner in enumerate(owners):
            tid = assign.get(di)
            if tid is not None:
                trk_dets += 1
                track_gt[tid][owner] += 1
                if owner is not None:
                    pair_counts[(owner, tid)] += 1
            if owner is not None:
                gt_track_seq[owner].append(tid)
    switches = 0
    frags = []
    for gi, seq in gt_track_seq.items():
        ids = [t for t in seq if t is not None]
        switches += sum(1 for a, b in zip(ids, ids[1:]) if a != b)
        frags.append(len(set(ids)) if ids else 0)
    purity_num = sum(c.most_common(1)[0][1] for c in track_gt.values() if c)
    purity_den = sum(sum(c.values()) for c in track_gt.values())
    false_tracks = sum(1 for c in track_gt.values() if c and c.most_common(1)[0][0] is None)
    # identity matching (greedy by overlap count, one-to-one)
    used_g, used_t, idtp = set(), set(), 0
    for (g, t), n in pair_counts.most_common():
        if g in used_g or t in used_t:
            continue
        used_g.add(g)
        used_t.add(t)
        idtp += n
    return {
        "id_switches": switches,
        "gt_objects": len(gt_track_seq),
        "fragments_per_gt": statistics.mean(frags) if frags else 0,
        "purity": purity_num / purity_den if purity_den else 1.0,
        "false_tracks": false_tracks,
        "idf1": 2 * idtp / (gt_dets + trk_dets) if gt_dets + trk_dets else 1.0,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--fps", type=float, nargs="+", default=[2.0, 5.0])
    a = ap.parse_args()
    results = []
    for fps in a.fps:
        for name in ("queue", "side", "overtake", "crossing"):
            for drop in (0.0, 0.2, 0.4):
                row = {"scenario": name, "fps": fps, "drop": drop}
                for label, gap in (("before", False), ("after", True)):
                    runs = [run_once(name, s, drop, fps, gap) for s in range(a.seeds)]
                    row[label] = {
                        "id_switches_per_100_gt": round(100 * sum(r["id_switches"] for r in runs) / sum(r["gt_objects"] for r in runs), 2),
                        "fragments_per_gt": round(statistics.mean(r["fragments_per_gt"] for r in runs), 3),
                        "purity": round(statistics.mean(r["purity"] for r in runs), 4),
                        "false_tracks_per_run": round(statistics.mean(r["false_tracks"] for r in runs), 3),
                        "idf1": round(statistics.mean(r["idf1"] for r in runs), 4),
                    }
                results.append(row)
                b, f = row["before"], row["after"]
                print(f"{fps:>3} fps {name:<9} drop={drop:.1f}  IDsw/100 {b['id_switches_per_100_gt']:>6} -> {f['id_switches_per_100_gt']:<6}  frag {b['fragments_per_gt']} -> {f['fragments_per_gt']}  IDF1 {b['idf1']} -> {f['idf1']}")
    out = ROOT / "docs" / "evaluation" / "tracker_eval.json"
    out.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "seeds": a.seeds, "synthetic": True, "results": results}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
