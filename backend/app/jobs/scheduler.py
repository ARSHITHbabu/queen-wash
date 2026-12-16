"""Periodic work: ready-delay promotion, WhatsApp dispatch/retry, overstay & camera health, retention.

Runs as an asyncio task inside the API process; each tick executes in a worker thread.
In production this can move to a separate worker process without code changes (call ``tick``).
"""

from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.models import Branch
from app.services.context import Actor

log = logging.getLogger(__name__)

_last: dict[str, float] = {}


def _due(name: str, every: float) -> bool:
    now = time.monotonic()
    if now - _last.get(name, 0) >= every:
        _last[name] = now
        return True
    return False


def tick(force_all: bool = False) -> None:
    from app.services.notification_service import NotificationService
    from app.services.retention_service import RetentionService
    from app.services.source_service import SourceService
    from app.services.visit_service import VisitService

    with session_scope() as db:
        branch_ids = list(db.scalars(select(Branch.id).where(Branch.active.is_(True))))
    for bid in branch_ids:
        actor = Actor.system(bid, "system")
        for name, every, fn in (
            ("ready", 0, lambda db: VisitService(db, actor).promote_due_ready()),
            ("notify", 0, lambda db: NotificationService(db, actor).dispatch_due(commit_each=True)),
            ("overstay", 30, lambda db: VisitService(db, actor).check_overstay()),
            ("health", 30, lambda db: SourceService(db, actor).check_health()),
            ("retention", 3600, lambda db: RetentionService(db, bid).run()),
        ):
            if force_all or _due(f"{bid}:{name}", every):
                try:
                    with session_scope() as db:
                        fn(db)
                except Exception:  # noqa: BLE001
                    log.exception("scheduler task %s failed", name)


async def run_forever(stop: asyncio.Event) -> None:
    interval = get_settings().scheduler_interval_seconds
    while not stop.is_set():
        try:
            await asyncio.to_thread(tick)
        except Exception:  # noqa: BLE001
            log.exception("scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass
