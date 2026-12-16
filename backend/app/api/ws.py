"""WebSocket endpoint: authenticated by the session cookie, origin-checked, fed by the hub."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.deps import SESSION_COOKIE
from app.core.config import get_settings
from app.core.db import session_factory
from app.core.errors import AppError
from app.realtime.hub import Client, hub
from app.services.auth_service import AuthService

log = logging.getLogger(__name__)
router = APIRouter()


@router.websocket("/ws")
async def websocket(ws: WebSocket):
    origin = ws.headers.get("origin")
    host = ws.headers.get("host", "")
    allowed = set(get_settings().cors_origins) | {f"http://{host}", f"https://{host}"}
    if origin and origin not in allowed:
        await ws.close(code=4403)
        return
    token = ws.cookies.get(SESSION_COOKIE)  # cookie only: tokens in URLs leak into logs
    db = session_factory()()
    try:
        user, _ = AuthService(db).authenticate(token)
        client = Client(user_id=user.id, role=user.role, branch_id=user.branch_id)
    except AppError:
        await ws.close(code=4401)
        return
    finally:
        db.close()

    await ws.accept()
    hub.register(client)
    await ws.send_json({"seq": 0, "topic": "hello", "data": {"user_id": client.user_id}})

    async def pump() -> None:
        while True:
            msg = await client.queue.get()
            await ws.send_text(msg)

    sender = asyncio.create_task(pump())
    try:
        while True:
            # Clients send "ping" keepalives; anything else is ignored.
            text = await ws.receive_text()
            if text == "ping":
                await ws.send_text('{"topic":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        log.debug("websocket closed", exc_info=True)
    finally:
        sender.cancel()
        hub.unregister(client)
