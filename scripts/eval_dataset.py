"""Leakage-free ANPR evaluation on the downloaded datasets (datasets/*/manifest.jsonl).

Two stages:
  run       run the real application pipeline (FrameAnalyzer: vehicle -> plate -> OCR ensemble,
            exactly as an image upload does) on every manifest image for one model configuration
            and cache the raw readings to datasets/_cache/<config>.jsonl (resumable).
  report    compute metrics from the caches; calibrate the acceptance policy on the CALIBRATION
            split only, then apply the frozen policy once to the TEST split.

Splits: by the manifest ``group`` (near-duplicate images share a group, so they never straddle
splits). split = calibration if sha256("qw-split-v1:" + group) mod 100 < 40, else test.
No model is trained here, so there is no training split; the calibration split is the only data
any threshold is chosen on. The test split is never used for a decision.

Label caveat (Bapatla): one plate is labelled per image even when several are readable, and there
are no boxes. So an accepted read that differs from the label is only counted as a WRONG accept
when it is a misread of the labelled plate (edit distance 1-2 from it); other accepted reads are
reported as "unverifiable accepts" (possibly a correct read of another, unlabelled plate).

Usage:
  python scripts/eval_dataset.py run --config current
  python scripts/eval_dataset.py run --config tinylens_small --plate-detector tinylens-license-plate-detector-small
  python scripts/eval_dataset.py report --configs current tinylens_small
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from app.domain import plates  # noqa: E402
from app.domain.plates import levenshtein  # noqa: E402

DATASETS = ROOT / "datasets"
CACHE = DATASETS / "_cache"
OUT = ROOT / "docs" / "evaluation"
CAL_PCT = 40
EXCLUDED_SUBSETS = {"web_state", "web_misc"}  # rights doubtful (uploader probably not the owner)


def split_of(group: str) -> str:
    h = int(hashlib.sha256(f"qw-split-v1:{group}".encode()).hexdigest(), 16) % 100
    return "calibration" if h < CAL_PCT else "test"


def load_items() -> list[dict]:
    items = []
    for mf in sorted(DATASETS.glob("*/manifest.jsonl")):
        ds = mf.parent.name
        for line in mf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            labels = [plates.analyse(p, allow_other=True).canonical or plates.clean(p) for p in r.get("plates") or []]
            items.append(
                {
                    "id": f"{ds}/{r['file']}",
                    "dataset": ds,
                    "path": str(mf.parent / r["file"]),
                    "labels": labels,
                    "valid_label": bool(r.get("label_format_ok", True)) and all(plates.analyse(p).is_valid for p in labels),
                    "subset": r.get("subset") or ds,
                    "group": f"{ds}:{r.get('group') or r['file']}",
                    "two_line": r.get("two_line"),
                }
            )
    # Rights: only subsets whose provenance is clear are used (see datasets/*/SOURCE.md and
    # docs/DATASET_EVALUATION.md). Bapatla's two web-scraped subsets are excluded.
    items = [it for it in items if it["subset"] not in EXCLUDED_SUBSETS]
    # Leakage control: the same vehicle (same labelled plate) or near-duplicate photos must stay in
    # one split -> union-find over the manifest group and the label.
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for it in items:
        for lab in it["labels"]:
            parent[find(f"plate:{it['dataset']}:{lab}")] = find(it["group"])
    for it in items:
        it["group"] = find(it["group"])
        it["split"] = split_of(it["group"])
    return items


# ---------------------------------------------------------------------------------------- run


def cmd_run(a) -> int:
    from app.vision.analyzer import AnalyzerParams, FrameAnalyzer
    from app.vision.registry import ModelRegistry

    cfg = {}
    if a.plate_detector:
        cfg["plate_detector"] = a.plate_detector
    if a.vehicle_detector:
        cfg["vehicle_detector"] = a.vehicle_detector
    if a.ocr_engines:
        cfg["ocr_engines"] = a.ocr_engines
    reg = ModelRegistry(ROOT / "models", threads=a.threads)
    t = time.perf_counter()
    models = reg.get(cfg or None)
    load_s = time.perf_counter() - t
    if not reg.ready():
        print("models not ready:", models.errors)
        return 2
    analyzer = FrameAnalyzer(models, AnalyzerParams())
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{a.config}.jsonl"
    meta = CACHE / f"{a.config}.meta.json"
    meta.write_text(json.dumps({"config": a.config, "models": models.config, "threads": a.threads, "model_load_seconds": round(load_s, 2), "machine": platform.platform(), "processor": platform.processor(), "started": datetime.now(timezone.utc).isoformat()}, indent=2), encoding="utf-8")
    done = set()
    if cache.exists():
        done = {json.loads(x)["id"] for x in cache.read_text(encoding="utf-8").splitlines() if x.strip()}
    items = [it for it in load_items() if it["id"] not in done]
    if a.split:
        items = [it for it in items if it["split"] == a.split]
    if a.limit:
        items = items[: a.limit]
    print(f"{a.config}: {len(done)} cached, {len(items)} to run; models {models.config}")
    analyzer.analyze(np.zeros((64, 64, 3), np.uint8))
    with cache.open("a", encoding="utf-8") as fh:
        for i, it in enumerate(items):
            t0 = time.perf_counter()
            img = cv2.imdecode(np.fromfile(it["path"], dtype=np.uint8), cv2.IMREAD_COLOR)
            t1 = time.perf_counter()
            rec = {"id": it["id"]}
            if img is None:
                rec["error"] = "unreadable"
            else:
                res = analyzer.analyze(img)
                t2 = time.perf_counter()
                rec.update({"decode_ms": round((t1 - t0) * 1000, 1), "pipeline_ms": round((t2 - t1) * 1000, 1), "size": [int(img.shape[1]), int(img.shape[0])], "timings": {k: round(v, 1) for k, v in res.timings_ms.items()}})
                reads = []
                for o in res.observations:
                    if not o.ocr:
                        reads.append({"plate_found": o.plate is not None, "raw": None})
                        continue
                    an = o.analysis or plates.analyse(o.ocr.text)
                    readings = o.readings or [o.ocr]
                    reads.append(
                        {
                            "plate_found": True,
                            "raw": o.ocr.text,
                            "engine": o.ocr.engine,
                            "canonical": an.canonical,
                            "valid": bool(an.is_valid),
                            "confident_format": bool(an.is_confident_format),
                            "confidence": round(float(o.ocr.confidence), 4),
                            "min_char": round(float(o.ocr.min_char_confidence), 4) if o.ocr.min_char_confidence is not None else None,
                            "char_probs": [round(float(x), 4) for x in (o.ocr.char_confidences or [])],
                            "plate_det_conf": round(float(o.plate.confidence), 4) if o.plate and o.plate.confidence is not None else None,
                            "plate_method": getattr(o.plate, "method", None) if o.plate else None,
                            "engines": [{"engine": x.engine, "text": x.text, "canonical": plates.analyse(x.text).canonical, "confident_format": plates.analyse(x.text).is_confident_format, "confidence": round(float(x.confidence), 4), "min_char": round(float(x.min_char_confidence), 4) if x.min_char_confidence is not None else None} for x in readings],
                        }
                    )
                rec["reads"] = reads
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            if (i + 1) % 25 == 0:
                print(f"  {i + 1}/{len(items)}  last {rec.get('pipeline_ms')} ms")
    return 0


# ---------------------------------------------------------------------------------------- policy


def support_of(read: dict) -> int:
    c = read.get("canonical")
    # distinct engines (the app counts one vote per engine per frame; original + enhanced re-read of the same crop is one vote)
    return len({e["engine"] for e in read.get("engines", []) if c and e["canonical"] == c and e["confident_format"]}) if c else 0


def accepted(read: dict, p: dict) -> bool:
    """The acceptance rule, parameterised. Mirrors app/domain/recognition_policy.decide for single images
    (support = OCR engines agreeing on the exact plate), plus an optional minimum per-character
    probability gate (min_char) evaluated on the fast-plate-ocr reading when one exists."""
    if not read.get("canonical") or not read.get("confident_format"):
        return False
    if p.get("format_gate") and plates.analyse(read["canonical"]).auto_accept_issue:
        return False
    conf = read.get("confidence") or 0.0
    sup = support_of(read)
    if conf < p["threshold"]:
        return False
    if sup < p["min_support"] and (p["uncorroborated"] >= 1.0 or conf < p["uncorroborated"]):  # >= 1.0 = strict (as the app)
        return False
    if p.get("min_char") is not None:
        mcs = [e["min_char"] for e in read.get("engines", []) if e.get("min_char") is not None and e["canonical"] == read["canonical"]]
        if mcs and max(mcs) < p["min_char"]:
            return False
        if not mcs and p.get("require_char_probs"):
            return False
    return True


CURRENT_POLICY = {"name": "current (pre-audit) policy", "threshold": 0.85, "min_support": 2, "uncorroborated": 0.97, "min_char": None, "format_gate": False}
# Same thresholds + the truncation gate (rule derived from calibration-split errors, see DATASET_EVALUATION.md).
SHIPPED_POLICY = {"name": "shipped default (0.85, strict, gate)", "threshold": 0.85, "min_support": 2, "uncorroborated": 1.0, "min_char": None, "format_gate": True}  # mirrors settings_service defaults

GATED_POLICY = {"name": "pre-audit thresholds + format gate", "threshold": 0.85, "min_support": 2, "uncorroborated": 0.97, "min_char": None, "format_gate": True}


# ---------------------------------------------------------------------------------------- metrics


def evaluate(items: list[dict], cache: dict[str, dict], policy: dict) -> dict:
    n = exact = top_exact = detected = auto_ok = wrong = unverifiable = review = noread = 0
    char_acc, lat, dec = [], [], []
    per_item = []
    for it in items:
        rec = cache.get(it["id"])
        if rec is None or "reads" not in rec:
            continue
        n += 1
        label = it["labels"][0]
        reads = rec["reads"]
        lat.append(rec["pipeline_ms"])
        dec.append(rec["decode_ms"])
        texts = [r for r in reads if r.get("raw")]
        if any(r.get("plate_found") for r in reads):
            detected += 1
        cands = [r.get("canonical") or plates.clean(r["raw"]) for r in texts]
        best_d = min((levenshtein(label, c) for c in cands), default=len(label))
        char_acc.append(max(0.0, 1 - best_d / max(1, len(label))))
        if label in {r.get("canonical") for r in texts}:
            exact += 1
        if texts and max(texts, key=lambda r: r.get("confidence") or 0).get("canonical") == label:
            top_exact += 1
        acc = [r for r in texts if accepted(r, policy)]
        acc_c = {r["canonical"] for r in acc}
        ok = label in acc_c
        auto_ok += ok
        w = [c for c in acc_c if c != label and levenshtein(c, label) <= 2]
        u = [c for c in acc_c if c != label and levenshtein(c, label) > 2]
        wrong += len(w)
        unverifiable += len(u)
        if not texts:
            noread += 1
        elif not acc_c:
            review += 1
        per_item.append({"id": it["id"], "label": label, "accepted": sorted(acc_c), "wrong": w, "unverifiable": u})
    if not n:
        return {"n": 0}
    lo, hi = wilson(auto_ok, n)
    return {
        "n": n,
        "plate_found_rate": round(detected / n, 4),
        "exact_any_read": round(exact / n, 4),
        "exact_top_read": round(top_exact / n, 4),
        "mean_char_accuracy": round(statistics.mean(char_acc), 4),
        "auto_accept_correct": auto_ok,
        "auto_accept_rate": round(auto_ok / n, 4),
        "auto_accept_rate_95ci": [round(lo, 4), round(hi, 4)],
        "wrong_accepts": wrong,
        "wrong_accept_per_image": round(wrong / n, 5),
        "wrong_accept_95_upper": round(clopper_pearson_upper(wrong, n), 5),
        "unverifiable_accepts": unverifiable,
        "review_rate": round(review / n, 4),
        "no_read_rate": round(noread / n, 4),
        "pipeline_ms_median": round(statistics.median(lat), 1),
        "pipeline_ms_p95": round(pct(lat, 0.95), 1),
        "decode_ms_median": round(statistics.median(dec), 1),
        "_items": per_item,
    }


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided 95 % upper bound on a binomial rate (exact, by bisection on the beta CDF via the binomial sum)."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0

    def cdf(p):  # P(X <= k | n, p)
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))

    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if cdf(mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def calibrate(items: list[dict], cache: dict[str, dict]) -> tuple[dict, list[dict]]:
    """Choose the policy on the calibration split: maximise correct auto-accepts subject to ZERO
    wrong accepts on calibration; ties -> the more conservative (higher thresholds)."""
    grid = []
    for th, sup, unc, mc, fg in itertools.product([0.80, 0.85, 0.90, 0.93, 0.95], [1, 2], [0.95, 0.97, 0.99, 1.01], [None, 0.5, 0.6, 0.7, 0.8, 0.9], [False, True]):
        if unc < th:
            continue
        p = {"threshold": th, "min_support": sup, "uncorroborated": unc, "min_char": mc, "format_gate": fg}
        m = evaluate(items, cache, p)
        grid.append({**p, "auto_accept_correct": m["auto_accept_correct"], "wrong_accepts": m["wrong_accepts"], "unverifiable_accepts": m["unverifiable_accepts"], "n": m["n"]})
    ok = [g for g in grid if g["wrong_accepts"] == 0]
    ok.sort(key=lambda g: (-g["auto_accept_correct"], g["unverifiable_accepts"], -g["threshold"], -(g["min_char"] or 0), -g["format_gate"], -g["min_support"], -g["uncorroborated"]))
    best = ok[0] if ok else max(grid, key=lambda g: (-g["wrong_accepts"], g["auto_accept_correct"]))
    chosen = {"name": "calibrated on calibration split", **{k: best[k] for k in ("threshold", "min_support", "uncorroborated", "min_char", "format_gate")}}
    return chosen, grid


def cmd_report(a) -> int:
    items = [it for it in load_items() if it["labels"] and it["valid_label"]]
    excluded = [it for it in load_items() if not (it["labels"] and it["valid_label"])]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split_rule": f"sha256('qw-split-v1:'+group) % 100 < {CAL_PCT} -> calibration, else test",
        "items_total": len(items) + len(excluded),
        "items_excluded_non_indian_or_invalid_label": len(excluded),
        "split_sizes": {s: sum(1 for it in items if it["split"] == s) for s in ("calibration", "test")},
        "groups": {s: len({it["group"] for it in items if it["split"] == s}) for s in ("calibration", "test")},
        "group_overlap_between_splits": len({it["group"] for it in items if it["split"] == "calibration"} & {it["group"] for it in items if it["split"] == "test"}),
        "configs": {},
    }
    for cfg in a.configs:
        cf = CACHE / f"{cfg}.jsonl"
        if not cf.exists():
            print("no cache for", cfg)
            continue
        cache = {r["id"]: r for r in (json.loads(x) for x in cf.read_text(encoding="utf-8").splitlines() if x.strip())}
        meta = json.loads((CACHE / f"{cfg}.meta.json").read_text(encoding="utf-8"))
        cal = [it for it in items if it["split"] == "calibration"]
        test = [it for it in items if it["split"] == "test"]
        chosen, grid = calibrate(cal, cache)
        out = {"meta": meta, "calibrated_policy": chosen, "results": {}}
        for pol in (CURRENT_POLICY, GATED_POLICY, SHIPPED_POLICY, chosen):
            for split_name, subset in (("calibration", cal), ("test", test)):
                m = evaluate(subset, cache, pol)
                key = f"{pol['name']} | {split_name}"
                out["results"][key] = {k: v for k, v in m.items() if not k.startswith("_")}
                out["results"][key]["by_subset"] = {
                    s: {k: v for k, v in evaluate([it for it in subset if it["subset"] == s], cache, pol).items() if not k.startswith("_") and k in ("n", "exact_any_read", "auto_accept_rate", "wrong_accepts", "unverifiable_accepts", "review_rate", "pipeline_ms_median")}
                    for s in sorted({it["subset"] for it in subset})
                }
                if split_name == "test":
                    out["results"][key]["wrong_accept_examples"] = [x for x in m["_items"] if x["wrong"]][:25]
        out["calibration_grid_top10"] = sorted([g for g in grid if g["wrong_accepts"] == 0], key=lambda g: -g["auto_accept_correct"])[:10]
        report["configs"][cfg] = out
        print(f"\n=== {cfg}  models={meta['models']}")
        print("calibrated policy:", chosen)
        for k, v in out["results"].items():
            print(f"  {k:<55} n={v['n']} exact={v['exact_any_read']} auto={v['auto_accept_rate']} {v['auto_accept_rate_95ci']} wrong={v['wrong_accepts']} (95%UB {v['wrong_accept_95_upper']}) unverif={v['unverifiable_accepts']} review={v['review_rate']} noread={v['no_read_rate']} ms={v['pipeline_ms_median']}/{v['pipeline_ms_p95']}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dataset_eval.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", required=True)
    r.add_argument("--plate-detector")
    r.add_argument("--vehicle-detector")
    r.add_argument("--ocr-engines", nargs="+")
    r.add_argument("--threads", type=int, default=4)
    r.add_argument("--split", choices=["calibration", "test"])
    r.add_argument("--limit", type=int)
    p = sub.add_parser("report")
    p.add_argument("--configs", nargs="+", required=True)
    a = ap.parse_args()
    return cmd_run(a) if a.cmd == "run" else cmd_report(a)


if __name__ == "__main__":
    raise SystemExit(main())
