"""Vehicle-category and full-image ANPR capability tests through the REAL application path.

Starts an isolated server (fresh data folder demo_data/capability_audit, real models, default
settings), signs in, and uploads every test image to POST /api/v1/recognition/jobs in
RECOGNITION_ONLY mode - exactly what the "AI Recognition" page does. The job's own result JSON
(vehicle boxes and classes, plate boxes, plate crops, raw OCR per engine, acceptance decision) is
what is scored; nothing is re-implemented here except drawing the annotated summary images.

Videos (real and synthetic) are uploaded the same way and their per-track output is recorded.

Outputs (docs/evaluation/vehicle_category_audit/):
  results.json           per-image raw job summaries + scores
  per_category.json      aggregated metrics with denominators
  video_results.json     per-video track summaries
  annotated/<id>.jpg     original + vehicle boxes/classes + plate boxes + plate crops + OCR text

Usage: backend/.venv/Scripts/python.exe scripts/capability_audit/run_capability_tests.py
"""

from __future__ import annotations

import json
import shutil
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "capability_audit"))
sys.path.insert(0, str(ROOT / "backend"))

from run_demos import H, Server  # noqa: E402
from test_set import COMMONS, GROUPS, SAMPLE  # noqa: E402

from app.domain import plates  # noqa: E402
from app.domain.plates import levenshtein  # noqa: E402

OUT = ROOT / "docs" / "evaluation" / "vehicle_category_audit"
ANN = OUT / "annotated"
PORT = 8031
APP_TYPE = {"CAR": "CAR", "TWO_WHEELER": "BIKE", "LORRY": "LORRY", "BUS": "BUS", "AUTO": "AUTO", "LCV": "VAN"}  # what a person would pick in the app
COLOURS = {"CAR": (60, 180, 75), "BIKE": (255, 160, 0), "BUS": (0, 130, 255), "LORRY": (200, 0, 200), None: (128, 128, 128)}


def items() -> list[dict]:
    out = []
    for f, cat, present, framing, pl, unc, tests, note in SAMPLE:
        out.append({"id": f"sample:{Path(f).stem}", "file": f"sample_media/images/{f}", "category": cat, "present": present, "framing": framing, "plates": pl, "uncertain": unc, "tests": tests.split(), "note": note, "source": "sample_media/manifest.json"})
    cands = [json.loads(x) for x in (ROOT / "datasets/vehicle_categories/candidates.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    for i, (cat, present, framing, pl, unc, tests, note) in COMMONS.items():
        c = cands[i]
        out.append({"id": f"commons:{i}", "file": c["file"], "category": cat, "present": present, "framing": framing, "plates": pl, "uncertain": unc, "tests": tests.split(), "note": note,
                    "source": c["source_page"], "licence": c["licence"], "author": c["author"], "group": GROUPS.get(f"commons:{i}")})
    return out


def char_acc(label: str, read: str | None) -> float:
    if not read:
        return 0.0
    return max(0.0, 1 - levenshtein(label, read) / max(len(label), 1))


def score(it: dict, summ: dict) -> dict:
    dets = summ["detections"]
    vehicles = [d["vehicle"] for d in dets if d["vehicle"]]
    types = [v["type"] for v in vehicles]
    largest = max(vehicles, key=lambda v: (v["box"][2] - v["box"][0]) * (v["box"][3] - v["box"][1]), default=None)
    reads = []
    for d in dets:
        if not d["ocr"]:
            continue
        an = d["plate_analysis"] or {}
        reads.append({"raw": d["ocr"]["raw"], "canonical": an.get("canonical"), "accepted": d["accepted"], "vehicle_type": d["vehicle"]["type"] if d["vehicle"] else None, "confidence": d["ocr"]["confidence"], "engines": d["ocr"]["readings"], "reason": d["not_accepted_reason"]})
    labels = it["plates"]
    per_label = []
    for lab in labels:
        best = max(reads, key=lambda r: char_acc(lab, r["canonical"] or plates.clean(r["raw"])), default=None)
        txt = (best["canonical"] or plates.clean(best["raw"])) if best else None
        per_label.append({"label": lab, "best_read": txt, "exact": txt == lab, "char_accuracy": round(char_acc(lab, txt), 3),
                          "associated_vehicle_type": best["vehicle_type"] if best and txt == lab else None,
                          "accepted": bool(best and best["accepted"] and txt == lab)})
    wrong, unverifiable = [], []
    for r in reads:
        if not r["accepted"]:
            continue
        c = r["canonical"] or plates.clean(r["raw"])
        if c in labels:
            continue
        if any(1 <= levenshtein(lab, c) <= 2 for lab in labels) or it["category"] == "NONE" and it["framing"] == "NONE":
            wrong.append(c)
        else:
            unverifiable.append(c)
    exp_type = APP_TYPE.get(it["category"])
    return {
        "vehicles_detected": len(vehicles),
        "vehicle_types_detected": types,
        "largest_vehicle_type": largest["type"] if largest else None,
        "primary_category_expected_app_type": exp_type,
        "primary_category_detected": bool(largest),
        "primary_category_correct": bool(largest and largest["type"] == exp_type),
        "plates_detected": sum(1 for d in dets if d["plate"]),
        "plate_methods": sorted({(d["plate"] or {}).get("method") or "detector" for d in dets if d["plate"]}),
        "plates_read": len(reads),
        "labels": per_label,
        "accepted_reads": [r["canonical"] for r in reads if r["accepted"]],
        "wrong_accepts": wrong,
        "unverifiable_accepts": unverifiable,
        "reads": reads,
        "latency_ms": summ.get("timings_ms", {}),
    }


def draw(it: dict, img: np.ndarray, summ: dict, crops: dict[int, np.ndarray], sc: dict) -> np.ndarray:
    h, w = img.shape[:2]
    s = 1280 / max(w, h)
    canvas = cv2.resize(img, (int(w * s), int(h * s)))
    th = max(2, int(3 * canvas.shape[1] / 1280))
    for d in summ["detections"]:
        if d["vehicle"]:
            x1, y1, x2, y2 = (int(v * s) for v in d["vehicle"]["box"])
            col = COLOURS.get(d["vehicle"]["type"], (128, 128, 128))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), col, th)
            cv2.putText(canvas, f"{d['vehicle']['type']} ({d['vehicle']['class']}) {d['vehicle']['confidence']:.2f}", (x1 + 3, max(18, y1 + 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
        if d["plate"]:
            x1, y1, x2, y2 = (int(v * s) for v in d["plate"]["box"])
            cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 0, 255), th)
    panel_w = 560
    rows = []
    for i, d in enumerate(summ["detections"]):
        if not d["plate"]:
            continue
        crop = crops.get(i)
        row = np.full((150, panel_w, 3), 255, np.uint8)
        if crop is not None and crop.size:
            ch, cw = crop.shape[:2]
            k = min(200 / cw, 80 / ch)
            c2 = cv2.resize(crop, (max(1, int(cw * k)), max(1, int(ch * k))))
            row[5 : 5 + c2.shape[0], 5 : 5 + c2.shape[1]] = c2
        veh = d["vehicle"]["type"] if d["vehicle"] else "no vehicle"
        lines = [f"plate det conf {d['plate']['confidence']}  ({veh})"]
        if d["ocr"]:
            for r in d["ocr"]["readings"][:3]:
                lines.append(f"{r['engine'][:9]}: {r['raw']}  {r['confidence']:.2f}")
            an = d["plate_analysis"] or {}
            lines.append(f"=> {an.get('canonical') or '(invalid)'}  {'ACCEPTED' if d['accepted'] else 'REVIEW: ' + (d['not_accepted_reason'] or '')[:40]}")
        else:
            lines.append("no text read")
        for j, t in enumerate(lines):
            cv2.putText(row, t, (210 if j < 4 else 5, 22 + j * 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        rows.append(row)
    head = np.full((110, panel_w, 3), 255, np.uint8)
    for j, t in enumerate([it["id"], f"truth: {it['category']} / {it['framing']} / {','.join(it['plates']) or '-'}", f"vehicles: {', '.join(sc['vehicle_types_detected']) or 'none'}", f"exact: {sum(l['exact'] for l in sc['labels'])}/{len(sc['labels'])}  accepted: {','.join(sc['accepted_reads']) or '-'}"]):
        cv2.putText(head, t[:70], (5, 22 + j * 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    panel = np.vstack([head] + rows[:6]) if rows else head
    H_ = max(canvas.shape[0], panel.shape[0])
    out = np.full((H_, canvas.shape[1] + panel_w, 3), 255, np.uint8)
    out[: canvas.shape[0], : canvas.shape[1]] = canvas
    out[: panel.shape[0], canvas.shape[1] :] = panel
    return out


def main() -> int:
    global OUT, ANN
    import argparse  # noqa: PLC0415

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=("all", "images", "videos"), default="all")
    ap.add_argument("--out", default=None, help="output directory (default: the original audit directory)")
    args = ap.parse_args()
    if args.out:
        OUT = ROOT / args.out
        ANN = OUT / "annotated"
    data = ROOT / "demo_data" / "capability_audit"
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    ANN.mkdir(parents=True, exist_ok=True)
    srv = Server(data, PORT)
    srv.start()
    results, videos = [], []
    try:
        c = httpx.Client(base_url=f"http://127.0.0.1:{PORT}/api/v1", headers=H, timeout=300)
        c.post("/auth/login", json={"login": "owner@queenwash.local", "password": "Owner@2026"}).raise_for_status()
        settings = c.get("/settings").json().get("values", {})
        models = c.get("/recognition/models").json() if c.get("/recognition/models").status_code == 200 else None

        def run(path: Path, extra: dict | None = None) -> dict:
            with path.open("rb") as fh:
                r = c.post("/recognition/jobs", data={"mode": "RECOGNITION_ONLY"} | (extra or {}), files={"file": (path.name, fh)})
            r.raise_for_status()
            jid = r.json()["id"]
            while True:
                j = c.get(f"/recognition/jobs/{jid}").json()
                if j["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
                    return j
                time.sleep(0.5)

        for it in (items() if args.only in ("all", "images") else []):
            p = ROOT / it["file"]
            job = run(p)
            if job["status"] != "COMPLETED":
                results.append(it | {"job_status": job["status"], "error": job.get("error")})
                print("FAILED", it["id"], job.get("error"))
                continue
            summ = job["summary"]
            crops = {}
            for i, d in enumerate(summ["detections"]):
                if d.get("plate_crop_media_id"):
                    b = c.get(f"/media/{d['plate_crop_media_id']}").content
                    crops[i] = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
            sc = score(it, summ)
            img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
            safe = it["id"].replace(":", "_")
            cv2.imwrite(str(ANN / f"{safe}.jpg"), draw(it, img, summ, crops, sc), [cv2.IMWRITE_JPEG_QUALITY, 82])
            results.append(it | {"job_id": job["id"], "job_status": job["status"], "summary": summ, "score": sc, "annotated": f"annotated/{safe}.jpg"})
            ex = sum(l["exact"] for l in sc["labels"])
            print(f"{it['id']:32s} {it['category']:11s} veh={','.join(sc['vehicle_types_detected'])[:30]:30s} plates={sc['plates_detected']} exact={ex}/{len(sc['labels'])} acc={sc['accepted_reads']} wrong={sc['wrong_accepts']}")

        vids = [("real", "sample_media/videos/kochi_traffic_cc0.webm"), ("real", "sample_media/videos/kurtc_volvo_bus_thiruvalla.webm"),
                ("synthetic", "sample_media/demo_videos/two_vehicles_in_sequence.webm"), ("synthetic", "sample_media/demo_videos/single_auto_KL07AA8514.webm")]
        for kind, rel in (vids if args.only in ("all", "videos") else []):
            p = ROOT / rel
            if not p.exists():
                videos.append({"file": rel, "kind": kind, "status": "missing"})
                continue
            job = run(p, {"sample_fps": "5"})
            s = job.get("summary") or {}
            videos.append({"file": rel, "kind": kind, "status": job["status"], "error": job.get("error"), "summary": s})
            print("VIDEO", rel, job["status"], {k: s.get(k) for k in ("frames_processed", "tracks", "events") if k in s})
        # OPERATIONAL mode on the real bus clip: are recognition events emitted, and is the same
        # plate (seen on several fragment tracks) turned into one visit or into duplicates?
        src = {x["code"]: x["id"] for x in c.get("/sources").json()}
        p = ROOT / "sample_media/videos/kurtc_volvo_bus_thiruvalla.webm"
        if p.exists() and "CAM-1" in src and args.only in ("all", "videos"):
            job = run(p, {"sample_fps": "5", "mode": "OPERATIONAL", "source_id": str(src["CAM-1"])})
            s = job.get("summary") or {}
            visits = c.get("/visits", params={"limit": 50}).json().get("items", [])
            videos.append({"file": str(p.relative_to(ROOT)), "kind": "real", "mode": "OPERATIONAL", "status": job["status"], "summary": s,
                           "visits_created": [{"visit_no": v.get("visit_no"), "plate": v.get("plate_canonical"), "vehicle_type": v.get("vehicle_type"), "status": v.get("status"), "flags": v.get("flags")} for v in visits]})
            print("VIDEO OPERATIONAL", job["status"], [(e.get("plate"), e.get("status")) for e in s.get("events", [])], len(visits), "visits")
    finally:
        srv.stop()

    (OUT / "results.json").write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "settings_recognition": {k: v for k, v in settings.items() if str(k).startswith(("recognition", "models"))} if isinstance(settings, dict) else settings, "models": models, "items": results}, indent=1, default=str), encoding="utf-8")
    (OUT / "video_results.json").write_text(json.dumps(videos, indent=1, default=str), encoding="utf-8")
    aggregate(results)
    return 0


def aggregate(results: list[dict]) -> None:
    agg = {}
    for cat in ("CAR", "TWO_WHEELER", "AUTO", "LCV", "LORRY", "BUS", "NONE"):
        rs = [r for r in results if r["category"] == cat and "score" in r]
        labs = [l for r in rs for l in r["score"]["labels"]]
        full = [r for r in rs if r["framing"] in ("FULL", "SCENE", "PARTIAL")]
        lat = [r["score"]["latency_ms"].get("total") for r in rs if r["score"]["latency_ms"].get("total")]
        agg[cat] = {
            "images": len(rs),
            "images_with_vehicle_in_frame": len(full),
            "vehicle_detected": sum(1 for r in full if r["score"]["vehicles_detected"]),
            "largest_vehicle_class_matches_app_type": sum(1 for r in full if r["score"]["primary_category_correct"]),
            "largest_vehicle_types": [r["score"]["largest_vehicle_type"] for r in full],
            "images_with_any_plate_detection": sum(1 for r in rs if r["score"]["plates_detected"]),
            "labelled_plates": len(labs),
            "labelled_plates_read_exactly": sum(l["exact"] for l in labs),
            "mean_char_accuracy_labelled": round(statistics.mean([l["char_accuracy"] for l in labs]), 3) if labs else None,
            "labelled_plates_auto_accepted": sum(l["accepted"] for l in labs),
            "wrong_accepts": sum(len(r["score"]["wrong_accepts"]) for r in rs),
            "unverifiable_accepts": sum(len(r["score"]["unverifiable_accepts"]) for r in rs),
            "latency_ms_median": round(statistics.median(lat), 0) if lat else None,
        }
    (OUT / "per_category.json").write_text(json.dumps(agg, indent=1), encoding="utf-8")
    for k, v in agg.items():
        print(k, {kk: vv for kk, vv in v.items() if kk != "largest_vehicle_types"})


if __name__ == "__main__":
    sys.exit(main())
