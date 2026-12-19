"""Live source workers (RTSP / IP camera / DVR-NVR channel / webcam / looped file).

This is the CCTV path. Each enabled live source runs one reader thread feeding the same
TrackingProcessor and event emitter used for uploaded videos. Heartbeats update
``last_seen_at`` so the health check can raise CAM-07 alerts.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.clock import utcnow
from app.core.db import session_scope
from app.core.events import emit
from app.core.security import decrypt_field
from app.domain.enums import EventMethod, ProcessingMode, SourceKind, SourceStatus
from app.ingest.sources import StreamFrameSource, VideoFrameSource
from app.models import InputSource
from app.services.settings_service import SettingsService
from app.vision.motion import MotionGate

log = logging.getLogger(__name__)


class StreamWorker(threading.Thread):
    def __init__(self, source_id: int) -> None:
        super().__init__(name=f"qw-stream-{source_id}", daemon=True)
        self.source_id = source_id
        self._stop = threading.Event()
        self.frames = 0
        self.events = 0
        self.skipped_frames = 0  # frames skipped by motion gating
        self.last_error: str | None = None
        self.started_at = time.time()

    def stop(self) -> None:
        self._stop.set()

    def _set_status(self, status: str, message: str | None = None, seen: bool = False) -> None:
        with session_scope() as db:
            src = db.get(InputSource, self.source_id)
            if not src:
                return
            changed = src.status != status
            src.status, src.status_message = status, message
            if seen:
                src.last_seen_at = utcnow()
            if changed:
                emit(db, "source.status", {"id": src.id, "status": status, "message": message}, src.branch_id)

    def run(self) -> None:  # noqa: C901
        from app.jobs.emitter import emit_track_event
        from app.jobs.recognition_jobs import build_analyzer
        from app.vision.processor import EmitRules, TrackingProcessor

        with session_scope() as db:
            src = db.get(InputSource, self.source_id)
            if not src:
                return
            settings = SettingsService(db, src.branch_id)
            branch_id, kind, code = src.branch_id, src.kind, src.code
            url = decrypt_field(src.stream_url_encrypted)
            device_index = src.device_index
            roi, line = src.roi, src.trigger_line
            fps = float(src.sample_fps or 3.0)
            gating = bool(settings.get("recognition.motion_gating"))
            rules = EmitRules(
                unidentified_min_frames=int(settings.get("recognition.unidentified_min_frames")),
                unidentified_min_area_ratio=float(settings.get("recognition.unidentified_min_area_ratio")),
                require_line_crossing=bool(line),
                require_roi=bool(roi),
            )
            try:
                analyzer = build_analyzer(settings, src)
            except Exception as e:  # noqa: BLE001
                self.last_error = str(e)
                src.status, src.status_message = SourceStatus.ERROR, str(e)
                return
        engine = analyzer.engine_info()
        backoff = 5.0  # seconds; doubles on each consecutive failed (re)connect, capped, reset once frames flow

        def flush_open_tracks(proc, started_at) -> None:
            # A dropped connection must not silently discard vehicles that were mid-track: emit what qualifies.
            # Event uids are unique per connection (track prefix includes the connect time) and the
            # recognition service debounces repeats, so a vehicle seen again after reconnect is not double-counted.
            try:
                for s in proc.flush():
                    if proc.qualifies(s)[0]:
                        emit_track_event(branch_id=branch_id, source_id=self.source_id, summary=s, started_at=started_at, mode=ProcessingMode.OPERATIONAL, origin=EventMethod.AUTOMATIC, job_id=None, engine=engine, uid_prefix=f"src{self.source_id}")
                        self.events += 1
            except Exception:  # noqa: BLE001
                log.exception("stream worker %s: flushing open tracks failed", code)

        while not self._stop.is_set():
            if kind == SourceKind.WEBCAM:
                reader = StreamFrameSource(int(device_index or 0), sample_fps=fps)
            elif kind == SourceKind.FILE and url:
                reader = VideoFrameSource(Path(url), datetime.now(timezone.utc), sample_fps=fps)
            else:
                reader = StreamFrameSource(url or "", sample_fps=fps)
            proc = TrackingProcessor(analyzer, roi=roi, trigger_line=line, sample_fps=fps, rules=rules, prefix=f"S{self.source_id}-{int(time.time())}-")
            gate = MotionGate() if gating else None
            last_beat = 0.0
            stream_start = datetime.now(timezone.utc)
            got_frames = False
            try:
                for frame in reader.frames():
                    if self._stop.is_set():
                        break
                    if not got_frames:
                        got_frames, backoff = True, 5.0
                    if kind == SourceKind.FILE:  # replay recorded footage at real speed
                        time.sleep(1.0 / fps)
                    if gate is not None and not gate.should_analyse(frame.image, time.monotonic(), active_tracks=bool(proc.tracker.tracks)):
                        self.skipped_frames += 1
                        finished = []
                    else:
                        _, finished = proc.process(frame)
                        self.frames += 1
                    if time.time() - last_beat > 10:
                        last_beat = time.time()
                        self._set_status(SourceStatus.ONLINE, None, seen=True)
                    for s in finished:
                        ok, _why = proc.qualifies(s)
                        if ok:
                            emit_track_event(
                                branch_id=branch_id,
                                source_id=self.source_id,
                                summary=s,
                                started_at=stream_start if kind != SourceKind.FILE else frame.captured_at - timedelta(seconds=frame.t),
                                mode=ProcessingMode.OPERATIONAL,
                                origin=EventMethod.AUTOMATIC if kind != SourceKind.FILE else EventMethod.UPLOADED,
                                job_id=None,
                                engine=engine,
                                uid_prefix=f"src{self.source_id}",
                            )
                            self.events += 1
                if kind == SourceKind.FILE and not self._stop.is_set():
                    for s in proc.flush():
                        if proc.qualifies(s)[0]:
                            emit_track_event(branch_id=branch_id, source_id=self.source_id, summary=s, started_at=stream_start, mode=ProcessingMode.OPERATIONAL, origin=EventMethod.UPLOADED, job_id=None, engine=engine, uid_prefix=f"src{self.source_id}")
                    continue  # loop the file
                flush_open_tracks(proc, stream_start)
                if not self._stop.is_set():
                    self.last_error = getattr(reader, "last_error", None) or "stream ended"
                    self._set_status(SourceStatus.OFFLINE, f"{self.last_error}; reconnecting in {backoff:.0f}s")
                    self._stop.wait(backoff)
                    backoff = min(backoff * 2, 60.0)
            except Exception as e:  # noqa: BLE001
                log.exception("stream worker %s failed", code)
                flush_open_tracks(proc, stream_start)
                self.last_error = str(e)
                self._set_status(SourceStatus.ERROR, f"{e}; retrying in {backoff:.0f}s")
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60.0)
            finally:
                reader.close()


class StreamManager:
    def __init__(self) -> None:
        self.workers: dict[int, StreamWorker] = {}
        self._lock = threading.Lock()

    def start_source(self, source_id: int) -> None:
        with self._lock:
            w = self.workers.get(source_id)
            if w and w.is_alive():
                return
            w = StreamWorker(source_id)
            self.workers[source_id] = w
            w.start()

    def stop_source(self, source_id: int) -> None:
        with self._lock:
            w = self.workers.pop(source_id, None)
        if w:
            w.stop()

    def status(self, source_id: int) -> dict | None:
        w = self.workers.get(source_id)
        if not w:
            return None
        return {"running": w.is_alive(), "frames": w.frames, "skipped_frames": w.skipped_frames, "events": w.events, "last_error": w.last_error, "uptime_seconds": round(time.time() - w.started_at)}

    def stop_all(self) -> None:
        for sid in list(self.workers):
            self.stop_source(sid)


stream_manager = StreamManager()
