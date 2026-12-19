"""Profile the 847-image Bapatla evaluation set used by the December 2026 technical audit.

The dataset has NO vehicle-type labels and NO boxes. To describe what the images contain, this
script (1) runs the application's vehicle detector (YOLOX-S, same adapter and thresholds as the
app) on every evaluated image and records the predicted classes and how much of the frame the
largest vehicle fills, and (2) writes a random contact sheet for visual inspection.
Model predictions are NOT ground truth; the report labels them as such.

It also reads the plate-detection method recorded in the evaluation cache (datasets/_cache), to
show whether reads came from the plate detector on the full frame, from the vehicle-crop
fallback, or from the "whole image is a plate" fallback.

Usage: backend/.venv/Scripts/python.exe scripts/capability_audit/profile_eval_dataset.py
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_dataset import load_items  # noqa: E402

from app.vision.registry import ModelRegistry  # noqa: E402

OUT = ROOT / "docs" / "evaluation" / "vehicle_category_audit"


def main() -> int:
    items = [it for it in load_items() if it["labels"] and it["valid_label"]]
    reg = ModelRegistry(ROOT / "models", threads=4)
    det = reg.get(None).vehicle
    rows = []
    for i, it in enumerate(items):
        img = cv2.imdecode(np.fromfile(it["path"], np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        h, w = img.shape[:2]
        vs = [v for v in det.detect(img) if v.confidence >= 0.35]
        big = max(vs, key=lambda v: v.box.area, default=None)
        touches = bool(big and (big.box.x1 <= 2 or big.box.y1 <= 2 or big.box.x2 >= w - 2 or big.box.y2 >= h - 2))
        rows.append({"id": it["id"], "split": it["split"], "w": w, "h": h, "n_vehicles": len(vs), "classes": [v.class_name for v in vs],
                     "largest_class": big.class_name if big else None, "largest_area_frac": round(big.box.area / (w * h), 3) if big else 0.0, "largest_touches_border": touches})
        if (i + 1) % 100 == 0:
            print(i + 1)
    # plate method from the cache of the shipped configuration
    cache = {}
    cf = ROOT / "datasets" / "_cache" / "tinylens_small.jsonl"
    for line in cf.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        cache[r["id"]] = r
    methods = Counter()
    plate_with_vehicle = Counter()
    for r in rows:
        c = cache.get(r["id"]) or {}
        for rd in c.get("reads", []):
            if rd.get("raw"):
                methods[rd.get("plate_method") or "detector"] += 1
    n = len(rows)
    frac = sorted(r["largest_area_frac"] for r in rows)
    summary = {
        "images": n,
        "note": "vehicle classes are YOLOX-S PREDICTIONS (no ground-truth vehicle labels exist in this dataset)",
        "largest_vehicle_class_predicted": Counter(r["largest_class"] or "none" for r in rows).most_common(),
        "any_class_present_predicted": Counter(c for r in rows for c in set(r["classes"])).most_common(),
        "images_with_no_vehicle_detected": sum(1 for r in rows if not r["classes"]),
        "images_with_2plus_vehicles": sum(1 for r in rows if r["n_vehicles"] >= 2),
        "largest_vehicle_area_fraction_quartiles": [frac[int(q * (n - 1))] for q in (0.25, 0.5, 0.75)] if n else None,
        "largest_vehicle_touches_image_border": sum(1 for r in rows if r["largest_touches_border"]),
        "image_sizes": Counter(f"{r['w']}x{r['h']}" for r in rows).most_common(8),
        "plate_read_method_in_cache": methods.most_common(),
    }
    (OUT / "eval_dataset_profile.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    # random contact sheet (seeded) for visual inspection
    random.seed(20261219)
    pick = random.sample(items, 24)
    tiles = []
    for it in pick:
        img = cv2.imdecode(np.fromfile(it["path"], np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        s = min(300 / w, 300 / h)
        t = cv2.resize(img, (int(w * s), int(h * s)))
        c = np.full((300, 300, 3), 0, np.uint8)
        c[: t.shape[0], : t.shape[1]] = t
        tiles.append(c)
    sheet = np.vstack([np.hstack(tiles[j : j + 6]) for j in range(0, 24, 6)])
    cv2.imwrite(str(OUT / "eval_dataset_random_sample.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 80])
    (OUT / "eval_dataset_random_sample.txt").write_text("\n".join(it["id"] + "  " + it["labels"][0] for it in pick) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
