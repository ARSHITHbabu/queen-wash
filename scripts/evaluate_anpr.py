"""Measure the real ANPR pipeline on the labelled sample images.

Usage (from the project root):
    backend\\.venv\\Scripts\\python scripts\\evaluate_anpr.py [--threshold 0.85] [--out docs/evaluation]

For every image in sample_media/manifest.json that has expected plates it runs the same
FrameAnalyzer used by the application (vehicle detector -> plate detector -> OCR ensemble)
and reports, per image and overall:

* plate recall       - expected plates read exactly (after Indian-format normalisation)
* auto-accept recall - expected plates read exactly AND above the auto-accept threshold
* wrong auto-accepts - confident (>= threshold, valid format) readings that are NOT expected
* character accuracy - 1 - normalised edit distance between each expected plate and its best reading
* latency            - wall-clock per image on this machine (CPU)

Nothing is tuned on these images; they are a small, hand-labelled sanity set (labels are
approximate - transcribed by eye), NOT a benchmark. Results are written as JSON and Markdown.
"""

from __future__ import annotations

import argparse
import json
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
from app.domain.recognition_policy import AcceptancePolicy, decide  # noqa: E402
from app.vision.analyzer import AnalyzerParams, FrameAnalyzer  # noqa: E402
from app.vision.registry import ModelRegistry  # noqa: E402


def read_image(path: Path) -> np.ndarray | None:
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--out", default=str(ROOT / "docs" / "evaluation"))
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--min-support", type=int, default=2, help="independent agreeing readings needed to use the normal threshold")
    ap.add_argument("--uncorroborated-threshold", type=float, default=0.97)
    args = ap.parse_args()

    manifest = json.loads((ROOT / "sample_media" / "manifest.json").read_text(encoding="utf-8"))
    reg = ModelRegistry(ROOT / "models", threads=args.threads)
    t0 = time.perf_counter()
    models = reg.get()
    load_s = time.perf_counter() - t0
    if not reg.ready():
        print("Models not ready:", models.errors)
        return 2
    analyzer = FrameAnalyzer(models, AnalyzerParams())

    rows = []
    for item in manifest["items"]:
        if item.get("kind") != "image":
            continue
        path = ROOT / "sample_media" / item["file"]
        expected = [plates.analyse(p, allow_other=True).canonical or p for p in item.get("expected_plates", [])]
        row = {"file": item["file"], "expected": expected, "tags": item.get("tags", [])}
        img = read_image(path) if path.exists() else None
        if img is None:
            row["error"] = "missing or unreadable"
            rows.append(row)
            continue
        analyzer.analyze(img[:64, :64])  # keep the first-call overhead out of the timing
        t = time.perf_counter()
        res = analyzer.analyze(img)
        row["latency_ms"] = round((time.perf_counter() - t) * 1000, 1)
        row["size"] = [int(img.shape[1]), int(img.shape[0])]
        reads = []
        for o in res.observations:
            if not o.ocr:
                reads.append({"raw": None, "canonical": None, "confidence": None, "valid": False, "vehicle": o.vehicle.vehicle_type if o.vehicle else None})
                continue
            a = o.analysis or plates.analyse(o.ocr.text)
            # support = independent readings (all OCR engines) that produced exactly this plate
            support = sum(1 for x in (o.readings or [o.ocr]) if a.canonical and plates.analyse(x.text).canonical == a.canonical and plates.analyse(x.text).is_confident_format)
            reads.append(
                {
                    "raw": o.ocr.text,
                    "engine": o.ocr.engine,
                    "canonical": a.canonical,
                    "valid": bool(a.is_valid),
                    "confident_format": bool(a.is_confident_format),
                    "confidence": round(o.ocr.confidence, 4),
                    "support": support,
                    "all_engines": [(x.engine, x.text, round(x.confidence, 3)) for x in o.readings],
                    "vehicle": o.vehicle.vehicle_type if o.vehicle else None,
                    "plate_det_conf": round(o.plate.confidence, 4) if o.plate and o.plate.confidence is not None else None,
                }
            )
        row["reads"] = reads
        found = {r["canonical"] for r in reads if r["canonical"]}
        confident = {r["canonical"] for r in reads if r["canonical"] and r.get("confident_format") and (r["confidence"] or 0) >= args.threshold}
        policy = AcceptancePolicy(threshold=args.threshold, min_support=args.min_support, uncorroborated_threshold=args.uncorroborated_threshold)
        corroborated = {
            r["canonical"]
            for r in reads
            if r["canonical"] and decide(confident_format=r["confident_format"], confidence=r["confidence"], agreement=None, support=r["support"], manual=False, policy=policy, auto_issue=plates.analyse(r["canonical"]).auto_accept_issue).accepted
        }
        row["corroborated_hits"] = [p for p in expected if p in corroborated]
        row["wrong_corroborated"] = sorted(corroborated - set(expected))
        row["hits"] = [p for p in expected if p in found]
        row["auto_hits"] = [p for p in expected if p in confident]
        row["wrong_auto_accepts"] = sorted(confident - set(expected)) if expected else sorted(confident)
        char_acc = []
        for p in expected:
            cands = [r["canonical"] or plates.clean(r["raw"] or "") for r in reads if r["raw"]]
            best = min((levenshtein(p, c) for c in cands), default=len(p))
            char_acc.append(max(0.0, 1 - best / len(p)))
        row["char_accuracy"] = [round(x, 3) for x in char_acc]
        rows.append(row)
        print(f"{item['file']:<45} exp={','.join(expected) or '-':<24} hits={len(row['hits'])}/{len(expected)} auto={len(row['auto_hits'])} wrong_auto={row['wrong_auto_accepts']} {row['latency_ms']} ms")

    labelled = [r for r in rows if r.get("expected") and "reads" in r]
    n_exp = sum(len(r["expected"]) for r in labelled)
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "machine": {"platform": platform.platform(), "processor": platform.processor(), "python": platform.python_version()},
        "models": models.config,
        "model_load_seconds": round(load_s, 2),
        "threshold": args.threshold,
        "images_evaluated": len([r for r in rows if "reads" in r]),
        "labelled_images": len(labelled),
        "expected_plates": n_exp,
        "plate_recall": round(sum(len(r["hits"]) for r in labelled) / n_exp, 3) if n_exp else None,
        "auto_accept_recall": round(sum(len(r["auto_hits"]) for r in labelled) / n_exp, 3) if n_exp else None,
        "wrong_auto_accepts": sum(len(r["wrong_auto_accepts"]) for r in rows if "reads" in r),
        "min_support": args.min_support,
        "uncorroborated_threshold": args.uncorroborated_threshold,
        "corroborated_auto_accept_recall": round(sum(len(r["corroborated_hits"]) for r in labelled) / n_exp, 3) if n_exp else None,
        "wrong_corroborated_auto_accepts": sum(len(r["wrong_corroborated"]) for r in rows if "reads" in r),
        "mean_char_accuracy": round(statistics.mean([x for r in labelled for x in r["char_accuracy"]]), 3) if n_exp else None,
        "latency_ms_median": round(statistics.median([r["latency_ms"] for r in rows if "latency_ms" in r]), 1),
        "latency_ms_p90": round(sorted(r["latency_ms"] for r in rows if "latency_ms" in r)[int(0.9 * (len([r for r in rows if "latency_ms" in r]) - 1))], 1),
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "anpr_eval.json").write_text(json.dumps({"summary": summary, "images": rows}, indent=2), encoding="utf-8")
    md = [
        "# ANPR evaluation on the sample image set",
        "",
        f"Generated {summary['generated_at']} by `scripts/evaluate_anpr.py` on {summary['machine']['platform']} (CPU only).",
        "",
        "> Small hand-labelled sanity set from Wikimedia Commons (labels transcribed by eye). Not a benchmark;",
        "> not representative of Queen Wash camera angles. Re-run on site footage before go-live.",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for k in ("images_evaluated", "labelled_images", "expected_plates", "plate_recall", "auto_accept_recall", "wrong_auto_accepts", "min_support", "uncorroborated_threshold", "corroborated_auto_accept_recall", "wrong_corroborated_auto_accepts", "mean_char_accuracy", "latency_ms_median", "latency_ms_p90", "model_load_seconds", "threshold"):
        md.append(f"| {k.replace('_', ' ')} | {summary[k]} |")
    md += ["", "## Per image", "", "| Image | Expected | Read (valid, conf, support) | Exact | Auto (threshold only) | Auto (app policy) | Wrong auto-accept | ms |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if "reads" not in r:
            md.append(f"| {r['file']} | {', '.join(r['expected'])} | {r.get('error')} | | | | | |")
            continue
        reads = "; ".join(f"{x['raw']} ({'valid' if x['valid'] else 'invalid'}, {x['confidence']}, {x.get('support')})" for x in r["reads"] if x["raw"]) or "no plate read"
        md.append(
            f"| {r['file']} | {', '.join(r['expected']) or '(unlabelled)'} | {reads} | {len(r['hits'])}/{len(r['expected'])} | {len(r['auto_hits'])} | {len(r['corroborated_hits'])} | {', '.join(r['wrong_auto_accepts']) or '-'} | {r['latency_ms']} |"
        )
    (out / "ANPR_EVALUATION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
