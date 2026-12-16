"""WebSocket endpoint: authenticated by the session cookie, origin-checked, fed by the hub."""

from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.api.deps import SESSION_COOKIE
from app.core.config import get_settings
from app.core.db import read_session_factory
from app.core.errors import AppError
from app.realtime.hub import Client, hub
from app.services.auth_service import AuthService

log = logging.getLogger(__name__)
router = APIRouter()
REVALIDATE_SECONDS = 30.0


@router.websocket("/ws")
async def websocket(ws: WebSocket):
    origin = ws.headers.get("origin")
    host = ws.headers.get("host", "")
    allowed = set(get_settings().cors_origins) | {f"http://{host}", f"https://{host}"}
    if origin and origin not in allowed:
        await ws.close(code=4403)
        return
    token = ws.cookies.get(SESSION_COOKIE)  # cookie only: tokens in URLs leak into logs

    def _auth() -> Client:
        # Blocking DB work must not run on the event loop (it would stall every request).
        db = read_session_factory()()
        try:
            user, _ = AuthService(db).authenticate(token)
            return Client(user_id=user.id, role=user.role, branch_id=user.branch_id)
        finally:
            db.close()

    try:
        client = await run_in_threadpool(_auth)
    except AppError:
        await ws.close(code=4401)
        return

    await ws.accept()
    hub.register(client)
    await ws.send_json({"seq": 0, "topic": "hello", "data": {"user_id": client.user_id}})

    async def pump() -> None:
        while True:
            msg = await client.queue.get()
            await ws.send_text(msg)

    sender = asyncio.create_task(pump())
    last_check = time.monotonic()
    try:
        while True:
            # Clients send "ping" keepalives; anything else is ignored.
            text = await ws.receive_text()
            if text == "ping":
                # Re-validate the session at most every 30 s, so a logged-out, disabled or
                # password-changed account stops receiving live data (audit L3).
                if time.monotonic() - last_check >= REVALIDATE_SECONDS:
                    last_check = time.monotonic()
                    try:
                        await run_in_threadpool(_auth)
                    except AppError:
                        await ws.close(code=4401)
                        break
                await ws.send_text('{"topic":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        log.debug("websocket closed", exc_info=True)
    finally:
        sender.cancel()
        hub.unregister(client)
