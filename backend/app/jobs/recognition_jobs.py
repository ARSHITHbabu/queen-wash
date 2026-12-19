"""Image and video recognition jobs (run in background workers, never in API requests)."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any

import cv2

from app.domain import plates
from app.domain.recognition_policy import decide
from app.core.clock import utcnow
from app.core.db import session_scope
from app.core.events import emit
from app.domain.enums import EventMethod, JobKind, JobStatus, MediaKind, ProcessingMode
from app.ingest.sources import ImageFrameSource, VideoFrameSource
from app.models import InputSource, PlateRead, ProcessingJob
from app.services.media_service import MediaService
from app.services.settings_service import SettingsService
from app.storage.backend import get_storage
from app.vision import annotate
from app.vision.aggregator import TrackAccumulator
from app.vision.analyzer import AnalyzerParams, FrameAnalyzer
from app.vision.processor import EmitRules, TrackingProcessor
from app.vision.registry import registry

from .emitter import emit_track_event

log = logging.getLogger(__name__)


class JobCancelled(Exception):
    pass


def model_config(settings: SettingsService) -> dict[str, Any]:
    return {
        "vehicle_detector": settings.get("models.vehicle_detector"),
        "plate_detector": settings.get("models.plate_detector"),
        "ocr_model": settings.get("models.ocr_model"),
        "ocr_engines": settings.get("recognition.ocr_engines"),
    }


def build_analyzer(settings: SettingsService, source: InputSource | None) -> FrameAnalyzer:
    if not settings.get("recognition.enabled"):
        raise RuntimeError("AI recognition is switched off in Settings (manual mode)")
    models = registry.get(model_config(settings))
    params = AnalyzerParams(
        min_vehicle_confidence=float(settings.get("recognition.min_vehicle_confidence")),
        min_plate_confidence=float(settings.get("recognition.min_plate_detection_confidence")),
        min_vehicle_area_ratio=float(settings.get("recognition.min_vehicle_area_ratio")),
        roi=source.roi if source else None,
    )
    return FrameAnalyzer(models, params, registry.inference_lock)


def _progress(job_id: int, branch_id: int, processed: int, total: int | None, extra: dict[str, Any] | None = None) -> None:
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        if job is None:
            raise JobCancelled()
        job.frames_processed = processed
        job.progress = min(0.99, processed / total) if total else job.progress
        if job.cancel_requested:
            raise JobCancelled()
        emit(db, "job.progress", {"id": job_id, "progress": job.progress, "frames_processed": processed, "frames_total": total, **(extra or {})}, branch_id)


def run_job(job_id: int) -> None:
    """Entry point executed by the job runner thread."""
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        if job is None or job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
            return
        job.status, job.started_at, job.error = JobStatus.RUNNING, utcnow(), None
        branch_id, kind = job.branch_id, job.kind
        emit(db, "job.updated", {"id": job.id, "status": job.status}, branch_id)
    t0 = time.perf_counter()
    try:
        summary = _run_image(job_id) if kind == JobKind.IMAGE_RECOGNITION else _run_video(job_id)
        status, error = JobStatus.COMPLETED, None
    except JobCancelled:
        summary, status, error = None, JobStatus.CANCELLED, "cancelled by user"
    except Exception as e:  # noqa: BLE001
        log.exception("job %s failed", job_id)
        summary, status, error = None, JobStatus.FAILED, str(e)
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        if job is None:
            return
        job.status, job.error, job.finished_at = status, error, utcnow()
        if summary is not None:
            summary["processing_seconds"] = round(time.perf_counter() - t0, 2)
            job.summary = summary
            job.progress = 1.0
        if status == JobStatus.FAILED:
            from app.services.alert_service import AlertService

            AlertService(db, job.branch_id).raise_alert("JOB_FAILED", f"Recognition job #{job_id} failed: {error}", entity="job", entity_id=job_id, dedup_key=f"job-failed:{job_id}")
        emit(db, "job.updated", {"id": job.id, "status": job.status, "error": error}, job.branch_id)


def _load(job_id: int):
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        src = db.get(InputSource, job.source_id) if job.source_id else None
        media = MediaService(db, job.branch_id).get(job.media_id)
        path = get_storage().local_path(media.storage_key)
        settings = SettingsService(db, job.branch_id)
        settings.all()
        ctx = {
            "branch_id": job.branch_id,
            "mode": ProcessingMode(job.mode),
            "source_id": src.id if src else None,
            "source_code": src.code if src else None,
            "roi": src.roi if src else None,
            "line": src.trigger_line if src else None,
            "started_at": job.media_started_at or job.created_at,
            "threshold": float(src.min_confidence if src and src.min_confidence is not None else settings.get("recognition.confidence_threshold")),
            "sample_fps": float((job.params or {}).get("sample_fps") or (src.sample_fps if src and src.sample_fps else settings.get("recognition.video_sample_fps"))),
            "unidentified_min_frames": int(settings.get("recognition.unidentified_min_frames")),
            "unidentified_min_area_ratio": float(settings.get("recognition.unidentified_min_area_ratio")),
        }
        ctx["policy"] = settings.acceptance_policy(ctx["threshold"])
        analyzer = build_analyzer(settings, src)
    return path, ctx, analyzer


def _store_frame_reads(job_id: int, branch_id: int, frame_index: int, t: float, result, uid: str | None = None) -> None:
    with session_scope() as db:
        for ob in result.observations:
            if ob.plate is None and ob.vehicle is None:
                continue
            db.add(
                PlateRead(
                    branch_id=branch_id,
                    job_id=job_id,
                    frame_index=frame_index,
                    frame_time_seconds=round(t, 3),
                    track_id=None if ob.track_id is None else f"T{ob.track_id}",
                    vehicle_type=ob.vehicle.vehicle_type if ob.vehicle else None,
                    vehicle_class_name=ob.vehicle.class_name if ob.vehicle else None,
                    vehicle_bbox=ob.vehicle.box.as_list() if ob.vehicle else None,
                    vehicle_confidence=ob.vehicle.confidence if ob.vehicle else None,
                    plate_bbox=ob.plate.box.as_list() if ob.plate else None,
                    plate_detection_confidence=ob.plate.confidence if ob.plate else None,
                    raw_text=ob.ocr.text if ob.ocr else None,
                    plate_canonical=ob.analysis.canonical if ob.analysis else None,
                    plate_valid=ob.analysis.is_valid if ob.analysis else None,
                    ocr_confidence=ob.ocr.confidence if ob.ocr else None,
                    char_confidences=ob.ocr.char_confidences if ob.ocr else None,
                    sharpness=ob.sharpness,
                )
            )


def _detections_json(result, policy) -> list[dict]:
    out = []
    for ob in result.observations:
        support = None
        decision = None
        if ob.ocr and ob.analysis and ob.analysis.canonical:
            support = len({r.engine for r in ob.readings if plates.analyse(r.text).canonical == ob.analysis.canonical})  # distinct engines
            decision = decide(confident_format=ob.analysis.is_confident_format, confidence=ob.ocr.confidence, agreement=None, support=support, manual=False, policy=policy, auto_issue=ob.analysis.auto_accept_issue)
        out.append(
            {
                "track_id": None if ob.track_id is None else f"T{ob.track_id}",
                "vehicle": None
                if ob.vehicle is None
                else {"type": ob.vehicle.vehicle_type, "class": ob.vehicle.class_name, "confidence": round(ob.vehicle.confidence, 4), "box": ob.vehicle.box.as_list()},
                "plate": None
                if ob.plate is None
                else {"box": ob.plate.box.as_list(), "confidence": None if ob.plate.confidence is None else round(ob.plate.confidence, 4), "method": ob.plate.method},
                "in_roi": ob.in_roi,
                "ocr": None
                if ob.ocr is None
                else {
                    "raw": ob.ocr.text,
                    "confidence": round(ob.ocr.confidence, 4),
                    "engine": ob.ocr.engine,
                    "char_confidences": [round(c, 3) for c in ob.ocr.char_confidences],
                    "lines": ob.ocr.lines,
                    "low_light_enhanced": ob.enhanced,
                    "readings": [{"raw": r.text, "confidence": round(r.confidence, 4), "engine": r.engine, "variant": r.variant} for r in ob.readings],
                    "selection": ob.selection,
                },
                "plate_analysis": (ob.analysis.to_dict() | {"registration_form": ob.analysis.registration_form}) if ob.analysis else None,
                "plate_colour": ob.plate_colour,
                "support": support,
                "accepted": bool(decision and decision.accepted),
                "not_accepted_reason": None if (decision and decision.accepted) else (decision.reason if decision else ("no plate text read" if ob.plate else "no plate detected")),
            }
        )
    return out


def _run_image(job_id: int) -> dict:
    path, ctx, analyzer = _load(job_id)
    src = ImageFrameSource(path, ctx["started_at"])
    t = time.perf_counter()
    frame = next(src.frames())
    with registry.inference_lock:
        res = analyzer.detect(frame.image)
        t_ocr = time.perf_counter()
        for ob in res.observations:
            analyzer.recognize(frame.image, ob)
        res.timings_ms["ocr"] = (time.perf_counter() - t_ocr) * 1000
    total_ms = (time.perf_counter() - t) * 1000
    annotated = annotate.draw(frame.image, res, threshold=ctx["threshold"], roi=ctx["roi"])
    ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 90])
    crops: list[int | None] = []
    with session_scope() as db:
        media = MediaService(db, ctx["branch_id"])
        ann = media.store_bytes(buf.tobytes(), MediaKind.ANNOTATED_IMAGE, "image/jpeg", retention_class="UPLOAD", width=annotated.shape[1], height=annotated.shape[0])
        for ob in res.observations:
            if ob.plate_crop is not None:
                ok2, cb = cv2.imencode(".jpg", ob.plate_crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
                crops.append(media.store_bytes(cb.tobytes(), MediaKind.PLATE_CROP, "image/jpeg", retention_class="UPLOAD").id)
            else:
                crops.append(None)
        job = db.get(ProcessingJob, job_id)
        job.annotated_media_id = ann.id
        job.frames_total = job.frames_processed = 1
    for i, ob in enumerate(res.observations):
        ob.track_id = i + 1
    _store_frame_reads(job_id, ctx["branch_id"], 0, 0.0, res)
    detections = _detections_json(res, ctx["policy"])
    for d, c in zip(detections, crops):
        d["plate_crop_media_id"] = c
    events = []
    if ctx["source_id"]:
        rules = EmitRules(min_frames=1, unidentified_min_frames=1, unidentified_min_area_ratio=ctx["unidentified_min_area_ratio"], require_roi=bool(ctx["roi"]))
        proc = TrackingProcessor(analyzer, roi=ctx["roi"], rules=rules)
        engine = analyzer.engine_info()
        for i, ob in enumerate(res.observations):
            acc = TrackAccumulator(f"I{i + 1}", ctx["roi"], None)
            acc.add(ob, frame.image, 0.0, 0)
            s = acc.summary()
            ok_, why = proc.qualifies(s)
            if not ok_:
                detections[i]["event"] = {"emitted": False, "reason": why}
                continue
            r = emit_track_event(
                branch_id=ctx["branch_id"],
                source_id=ctx["source_id"],
                summary=s,
                started_at=ctx["started_at"],
                mode=ctx["mode"],
                origin=EventMethod.UPLOADED,
                job_id=job_id,
                engine=engine,
                uid_prefix=f"job{job_id}",
            )
            detections[i]["event"] = {"emitted": True, **r}
            events.append(r)
    return {
        "type": "image",
        "width": res.width,
        "height": res.height,
        "vehicles": sum(1 for o in res.observations if o.vehicle),
        "plates": sum(1 for o in res.observations if o.plate),
        "plates_read": sum(1 for d in detections if d["ocr"]),
        "plates_accepted": sum(1 for d in detections if d["accepted"]),
        "detections": detections,
        "events": events,
        "timings_ms": {k: round(v, 1) for k, v in res.timings_ms.items()} | {"total": round(total_ms, 1)},
        "engine": analyzer.engine_info(),
    }


def _run_video(job_id: int) -> dict:
    path, ctx, analyzer = _load(job_id)
    started: datetime = ctx["started_at"]
    src = VideoFrameSource(path, started, sample_fps=ctx["sample_fps"])
    info = src.info()
    total = src.sampled_total
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        job.frames_total = total
    proc = TrackingProcessor(
        analyzer,
        roi=ctx["roi"],
        trigger_line=ctx["line"],
        sample_fps=ctx["sample_fps"],
        rules=EmitRules(
            min_frames=2,
            unidentified_min_frames=ctx["unidentified_min_frames"],
            unidentified_min_area_ratio=ctx["unidentified_min_area_ratio"],
            require_line_crossing=bool(ctx["line"]),
            require_roi=bool(ctx["roi"]),
        ),
    )
    engine = analyzer.engine_info()
    storage = get_storage()
    with session_scope() as db:
        out_key = MediaService(db, ctx["branch_id"]).new_key(MediaKind.ANNOTATED_VIDEO, ".webm")
    out_path = storage.local_path(out_key)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = None
    events: list[dict] = []
    tracks: list[dict] = []
    skipped: list[dict] = []
    last_progress = 0.0
    processed = 0
    t0 = time.perf_counter()

    def handle(summaries) -> None:
        for s in summaries:
            ok, why = proc.qualifies(s)
            entry = {
                "track_id": s.track_id,
                "frames": s.frames_seen,
                "first_t": round(s.first_t, 2),
                "last_t": round(s.last_t, 2),
                "vehicle_type": s.vehicle_type,
                "plate_raw": s.plate_raw,
                "plate": s.plate_canonical,
                "ocr_confidence": s.ocr_confidence,
                "agreement": s.agreement,
                "support": s.support,
                "observations": s.observations,
                "alternatives": s.alternatives,
                "crossed_line": s.crossed_line,
                "direction": s.direction,
            }
            if not ok:
                skipped.append(entry | {"reason": why})
                continue
            if ctx["source_id"]:
                r = emit_track_event(
                    branch_id=ctx["branch_id"],
                    source_id=ctx["source_id"],
                    summary=s,
                    started_at=started,
                    mode=ctx["mode"],
                    origin=EventMethod.UPLOADED,
                    job_id=job_id,
                    engine=engine,
                    uid_prefix=f"job{job_id}",
                )
                entry["event"] = r
                events.append(r)
            tracks.append(entry)

    try:
        for frame in src.frames():
            res, finished = proc.process(frame)
            if writer is None:
                h, w = frame.image.shape[:2]
                writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"VP80"), max(1.0, ctx["sample_fps"]), (w, h))
            writer.write(annotate.draw(frame.image, res, threshold=ctx["threshold"], roi=ctx["roi"], line=ctx["line"]))
            if any(o.ocr for o in res.observations):
                _store_frame_reads(job_id, ctx["branch_id"], frame.index, frame.t, res)
            handle(finished)
            processed += 1
            now = time.perf_counter()
            if now - last_progress > 1.0:
                last_progress = now
                _progress(job_id, ctx["branch_id"], processed, total, {"active_tracks": len(proc.tracks), "events": len(events)})
        handle(proc.flush())
    finally:
        src.close()
        if writer is not None:
            writer.release()
    with session_scope() as db:
        job = db.get(ProcessingJob, job_id)
        if writer is not None and out_path.exists():
            ann = MediaService(db, ctx["branch_id"]).register_file(
                out_key, MediaKind.ANNOTATED_VIDEO, "video/webm", retention_class="UPLOAD", width=info.width, height=info.height, fps=ctx["sample_fps"], frame_count=processed
            )
            job.annotated_media_id = ann.id
        job.frames_processed = processed
    elapsed = time.perf_counter() - t0
    st = proc.stats
    return {
        "type": "video",
        "source_fps": info.fps,
        "duration_seconds": info.duration_seconds,
        "sample_fps": ctx["sample_fps"],
        "frames_processed": processed,
        "tracks": tracks,
        "tracks_skipped": skipped,
        "events": events,
        "duplicates_suppressed": sum(1 for e in events if e["status"] == "DUPLICATE"),
        "stats": {
            "vehicle_detections": st.vehicle_detections,
            "plate_detections": st.plate_detections,
            "ocr_runs": st.ocr_runs,
            "avg_ms_per_frame": round(elapsed * 1000 / max(1, processed), 1),
            "processing_fps": round(processed / elapsed, 2) if elapsed > 0 else None,
            "ms_totals": {k: round(v, 1) for k, v in st.ms.items()},
        },
        "engine": engine,
    }
