"""Domain event bus: services queue events on the session; they are published only after commit.

This guarantees the UI never sees a change that was rolled back. Subscribers
(realtime hub, notification triggers) are registered at startup.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

_PENDING_KEY = "qw_pending_events"
_subscribers: list[Callable[[str, dict[str, Any], int | None], None]] = []


def subscribe(fn: Callable[[str, dict[str, Any], int | None], None]) -> None:
    _subscribers.append(fn)


def clear_subscribers() -> None:
    _subscribers.clear()


def emit(session: Session, topic: str, data: dict[str, Any] | None = None, branch_id: int | None = None) -> None:
    session.info.setdefault(_PENDING_KEY, []).append((topic, data or {}, branch_id))


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    pending = session.info.pop(_PENDING_KEY, [])
    for topic, data, branch_id in pending:
        for fn in _subscribers:
            try:
                fn(topic, data, branch_id)
            except Exception:  # never let a subscriber break the request
                log.exception("event subscriber failed for %s", topic)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_PENDING_KEY, None)
