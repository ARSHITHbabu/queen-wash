"""Background job execution. Local thread pool now; swap for a queue-backed worker later.

Jobs are persisted in ``processing_jobs`` so they survive restarts: on start-up, jobs left
RUNNING by a crash are re-queued. A distributed runner (RQ/Celery/Arq or a PostgreSQL
SKIP LOCKED worker) only needs to implement ``submit`` and ``cancel``.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.enums import JobStatus
from app.models import ProcessingJob

log = logging.getLogger(__name__)


class JobRunner(Protocol):
    def submit(self, job_id: int) -> None: ...
    def cancel(self, job_id: int) -> None: ...


class LocalThreadJobRunner:
    def __init__(self, workers: int | None = None) -> None:
        self.workers = workers or get_settings().job_workers
        self._pool: ThreadPoolExecutor | None = None

    def start(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="qw-job")
        with session_scope() as db:
            stuck = list(db.scalars(select(ProcessingJob).where(ProcessingJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))))
            for j in stuck:
                if j.status == JobStatus.RUNNING:
                    j.status = JobStatus.QUEUED
                    j.error = "restarted after application restart"
            ids = [j.id for j in stuck]
        for job_id in ids:
            self.submit(job_id)
        if ids:
            log.info("re-queued %d unfinished job(s)", len(ids))

    def submit(self, job_id: int) -> None:
        from app.jobs.recognition_jobs import run_job

        if self._pool is None:
            self.start()
        assert self._pool is not None
        self._pool.submit(self._safe, run_job, job_id)

    @staticmethod
    def _safe(fn, job_id: int) -> None:
        try:
            fn(job_id)
        except Exception:  # noqa: BLE001
            log.exception("job %s crashed", job_id)

    def cancel(self, job_id: int) -> None:
        with session_scope() as db:
            job = db.get(ProcessingJob, job_id)
            if job and job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                job.cancel_requested = True
                if job.status == JobStatus.QUEUED:
                    job.status = JobStatus.CANCELLED

    def shutdown(self) -> None:
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None


class InlineJobRunner:
    """Runs jobs synchronously (tests and CLI tools)."""

    def start(self) -> None:
        pass

    def submit(self, job_id: int) -> None:
        from app.jobs.recognition_jobs import run_job

        run_job(job_id)

    def cancel(self, job_id: int) -> None:
        LocalThreadJobRunner.cancel(self, job_id)  # type: ignore[arg-type]

    def shutdown(self) -> None:
        pass


_runner: JobRunner | None = None


def get_runner() -> JobRunner:
    global _runner
    if _runner is None:
        _runner = LocalThreadJobRunner()
    return _runner


def set_runner(r: JobRunner | None) -> None:
    global _runner
    _runner = r
