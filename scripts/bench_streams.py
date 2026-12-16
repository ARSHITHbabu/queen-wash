"""Multi-camera throughput benchmark: N simultaneous video streams through the real pipeline.

Each stream is a thread doing what app/ingest/stream_manager.StreamWorker does: decode a video,
sample frames, run FrameAnalyzer (vehicle -> plate -> OCR) + TrackingProcessor. Streams loop the
video for a fixed wall-clock duration, processing frames as fast as they can, so the result is
the sustainable analysed-frames-per-second per camera on this machine.

Modes
  locked    current app behaviour: one shared model set, one global inference lock
            (registry.inference_lock), onnxruntime intra-op threads = --threads.
  parallel  no global lock: streams run inference concurrently on the shared sessions,
            with --threads intra-op threads each (ONNX Runtime sessions are thread-safe).

Usage: backend/.venv/Scripts/python.exe scripts/bench_streams.py --streams 1 2 3 4 6 --modes locked parallel
Writes docs/evaluation/stream_benchmark.json (append-merge by run label).
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import psutil  # noqa: E402

from app.ingest.sources import VideoFrameSource  # noqa: E402
from app.vision.analyzer import AnalyzerParams, FrameAnalyzer  # noqa: E402
from app.vision.processor import TrackingProcessor  # noqa: E402
from app.vision.registry import ModelRegistry  # noqa: E402


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def stream_worker(idx: int, video: Path, analyzer: FrameAnalyzer, sample_fps: float, stop: threading.Event, out: dict) -> None:
    lat: list[float] = []
    frames = 0
    while not stop.is_set():
        src = VideoFrameSource(video, datetime.now(timezone.utc), sample_fps=sample_fps)
        proc = TrackingProcessor(analyzer, sample_fps=sample_fps, prefix=f"B{idx}-")
        try:
            for fr in src.frames():
                if stop.is_set():
                    break
                t = time.perf_counter()
                proc.process(fr)
                lat.append((time.perf_counter() - t) * 1000)
                frames += 1
        finally:
            src.cap.release()
    out[idx] = {"frames": frames, "latency_ms": lat}


def run_config(models, n: int, mode: str, video: Path, duration: float, sample_fps: float, model_cfg: dict) -> dict:
    lock = models_lock = None
    if mode == "locked":
        models_lock = threading.Lock()
        lock = models_lock
    analyzers = [FrameAnalyzer(models, AnalyzerParams(), lock) for _ in range(n)]
    proc = psutil.Process()
    psutil.cpu_percent(None)
    proc.cpu_percent(None)
    stop = threading.Event()
    out: dict = {}
    threads = [threading.Thread(target=stream_worker, args=(i, video, analyzers[i], sample_fps, stop, out), daemon=True) for i in range(n)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    sys_cpu, proc_cpu, rss = [], [], []
    while time.perf_counter() - t0 < duration:
        time.sleep(1.0)
        sys_cpu.append(psutil.cpu_percent(None))
        proc_cpu.append(proc.cpu_percent(None) / psutil.cpu_count())
        rss.append(proc.memory_info().rss / 2**20)
    stop.set()
    for t in threads:
        t.join(timeout=60)
    wall = time.perf_counter() - t0
    per_stream_fps = [out[i]["frames"] / wall for i in range(n) if i in out]
    lat = [x for i in out for x in out[i]["latency_ms"]]
    return {
        "streams": n,
        "mode": mode,
        "models": model_cfg,
        "wall_seconds": round(wall, 1),
        "total_frames": sum(out[i]["frames"] for i in out),
        "total_fps": round(sum(per_stream_fps), 2),
        "per_stream_fps_min": round(min(per_stream_fps), 2) if per_stream_fps else None,
        "per_stream_fps_mean": round(statistics.mean(per_stream_fps), 2) if per_stream_fps else None,
        "frame_latency_ms_median": round(statistics.median(lat), 1) if lat else None,
        "frame_latency_ms_p95": round(pct(lat, 0.95), 1) if lat else None,
        "system_cpu_pct_mean": round(statistics.mean(sys_cpu[1:] or sys_cpu), 1),
        "process_cpu_pct_mean": round(statistics.mean(proc_cpu[1:] or proc_cpu), 1),
        "rss_mb_max": round(max(rss), 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--streams", type=int, nargs="+", default=[1, 2, 3, 4, 6])
    ap.add_argument("--modes", nargs="+", default=["locked", "parallel"])
    ap.add_argument("--threads", type=int, default=4, help="onnxruntime intra-op threads per session")
    ap.add_argument("--duration", type=float, default=40.0)
    ap.add_argument("--sample-fps", type=float, default=5.0, help="frames sampled per second of video (the per-camera requirement)")
    ap.add_argument("--video", default=str(ROOT / "sample_media" / "videos" / "kochi_traffic_cc0.webm"))
    ap.add_argument("--plate-detector", default=None)
    ap.add_argument("--vehicle-detector", default=None)
    ap.add_argument("--ocr-engines", nargs="+", default=None)
    ap.add_argument("--label", default=None)
    a = ap.parse_args()

    cfg: dict = {}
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
        print("models not ready", models.errors)
        return 2
    rss_idle = psutil.Process().memory_info().rss / 2**20
    video = Path(a.video)
    # warm-up so first-call allocation is not measured
    FrameAnalyzer(models, AnalyzerParams()).analyze(next(VideoFrameSource(video, datetime.now(timezone.utc), sample_fps=1).frames()).image)

    results = []
    for mode in a.modes:
        for n in a.streams:
            r = run_config(models, n, mode, video, a.duration, a.sample_fps, models.config)
            r["threads_per_session"] = a.threads
            results.append(r)
            print(json.dumps({k: v for k, v in r.items() if k != "models"}))

    label = a.label or f"threads{a.threads}"
    doc_path = ROOT / "docs" / "evaluation" / "stream_benchmark.json"
    doc = json.loads(doc_path.read_text(encoding="utf-8")) if doc_path.exists() else {"runs": {}}
    doc["runs"][label] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "machine": {
            "platform": platform.platform(),
            "cpu": platform.processor(),
            "logical_cpus": psutil.cpu_count(),
            "physical_cpus": psutil.cpu_count(logical=False),
            "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
        },
        "video": {"file": video.name, "sample_fps": a.sample_fps},
        "model_load_seconds": round(load_s, 2),
        "rss_mb_after_model_load": round(rss_idle, 0),
        "duration_seconds_per_config": a.duration,
        "results": results,
    }
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
