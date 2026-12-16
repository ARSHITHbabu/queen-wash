"""Negative-result experiment: Hungarian vs greedy association (see docs/TRACKING_EVALUATION.md). Not used by the app; needs scipy (pip install scipy), which is not a project dependency."""
import sys, runpy, numpy as np
sys.path.insert(0, "backend"); sys.path.insert(0, "scripts")
from scipy.optimize import linear_sum_assignment
from app.vision import tracker as T
import eval_tracker as E

def assoc(self, tracks, dets, iou_thr):
    if not tracks or not dets:
        return [], list(range(len(tracks))), list(range(len(dets)))
    cost = np.full((len(tracks), len(dets)), 1e6)
    for ti, t in enumerate(tracks):
        pb = t.predicted()
        for dj, (_, box, _) in enumerate(dets):
            iou = pb.iou(box)
            if iou >= iou_thr:
                cost[ti, dj] = 1 - iou
            elif self._close(t, box):
                cx, cy = pb.center; dx, dy = box.center
                cost[ti, dj] = 1 + ((cx-dx)**2+(cy-dy)**2)**0.5 / max(pb.w, pb.h, 1)
    r, c = linear_sum_assignment(cost)
    m = [(i, j) for i, j in zip(r, c) if cost[i, j] < 1e6]
    ut = [i for i in range(len(tracks)) if i not in {a for a, _ in m}]
    ud = [j for j in range(len(dets)) if j not in {b for _, b in m}]
    return m, ut, ud

import statistics
for mode in ("greedy", "hungarian"):
    if mode == "hungarian":
        T.ByteTracker._associate = assoc
    for fps in (2.0, 5.0):
        for name in ("queue", "side", "overtake", "crossing"):
            for drop in (0.0, 0.4):
                runs = [E.run_once(name, s, drop, fps, True) for s in range(150)]
                print(mode, fps, name, drop, round(100*sum(r["id_switches"] for r in runs)/sum(r["gt_objects"] for r in runs),2), round(statistics.mean(r["idf1"] for r in runs),4))
