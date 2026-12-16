"""In-process WebSocket fan-out hub.

Thread-safe: background jobs (worker threads) publish through ``publish()``, which
hands messages to the asyncio loop. To scale to several API processes later,
replace this with a Redis/PostgreSQL LISTEN-NOTIFY backed implementation of the
same ``publish`` signature.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger(__name__)


@dataclass(eq=False)
class Client:
    user_id: int
    role: str
    branch_id: int
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))


class RealtimeHub:
    def __init__(self) -> None:
        self._clients: set[Client] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._seq = 0

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def register(self, client: Client) -> None:
        with self._lock:
            self._clients.add(client)

    def unregister(self, client: Client) -> None:
        with self._lock:
            self._clients.discard(client)

    def publish(self, topic: str, data: dict[str, Any] | None = None, *, branch_id: int | None = None) -> None:
        with self._lock:
            self._seq += 1
            message = json.dumps(
                {
                    "seq": self._seq,
                    "topic": topic,
                    "data": data or {},
                    "ts": datetime.now(timezone.utc).isoformat(),
                },
                default=str,
            )
            clients = [c for c in self._clients if branch_id is None or c.branch_id == branch_id]
        if not clients or self._loop is None:
            return
        for client in clients:
            try:
                self._loop.call_soon_threadsafe(self._offer, client, message)
            except RuntimeError:  # loop closed during shutdown
                return

    @staticmethod
    def _offer(client: Client, message: str) -> None:
        try:
            client.queue.put_nowait(message)
        except asyncio.QueueFull:
            # Slow client: drop oldest, the client resyncs via REST on "resync" anyway.
            try:
                client.queue.get_nowait()
                client.queue.put_nowait(json.dumps({"topic": "resync", "data": {}}))
            except asyncio.QueueEmpty:
                pass


hub = RealtimeHub()
