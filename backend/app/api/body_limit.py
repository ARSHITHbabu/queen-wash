"""Request-body size limits enforced before any parsing or authentication (audit M3).

FastAPI/Starlette parse (and spool to disk) multipart bodies before route dependencies such as
authentication run, and file parts have no size cap. Without this middleware an unauthenticated
client could stream gigabytes to an upload route, or a huge JSON body to /auth/login.

* JSON / form endpoints: 1 MiB.
* Upload endpoints: the configured video limit (QW_MAX_VIDEO_UPLOAD_MB) plus 1 MiB of form overhead;
  the per-type limits are still checked precisely after upload.
* Upload endpoints also refuse requests that carry no credential at all (no session cookie,
  API key or bearer token) before reading the body. Validity is checked later as usual.

Enforced from Content-Length when present, and while streaming otherwise (chunked bodies).
A reverse proxy limit (e.g. nginx client_max_body_size) is still recommended in deployment.
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

DEFAULT_LIMIT = 1 << 20
UPLOAD_PATHS = ("/api/v1/recognition/jobs", "/api/v1/ingest/media")


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, upload_limit: int, default_limit: int = DEFAULT_LIMIT, session_cookie: str = "qw_session") -> None:
        self.app = app
        self.upload_limit = upload_limit
        self.default_limit = default_limit
        self.cookie = session_cookie.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        is_upload = scope["method"] == "POST" and path.rstrip("/") in UPLOAD_PATHS
        limit = self.upload_limit if is_upload else self.default_limit
        headers = dict(scope.get("headers") or [])
        if is_upload and not (b"x-api-key" in headers or b"authorization" in headers or self.cookie + b"=" in headers.get(b"cookie", b"")):
            await _problem(send, 401, "Not signed in")
            return
        cl = headers.get(b"content-length")
        if cl is not None:
            try:
                if int(cl) > limit:
                    await _problem(send, 413, f"Request body too large (limit {limit // (1 << 20)} MiB)")
                    return
            except ValueError:
                await _problem(send, 400, "Invalid Content-Length")
                return
        seen = 0
        response_started = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal seen, rejected, response_started
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    # Answer 413 now; whatever the app does after the exception below is dropped.
                    if not response_started:
                        response_started = rejected = True
                        await _problem(send, 413, f"Request body too large (limit {limit // (1 << 20)} MiB)")
                    raise _TooLarge
            return msg

        async def tracking_send(msg: Message) -> None:
            nonlocal response_started
            if rejected:
                return
            if msg["type"] == "http.response.start":
                response_started = True
            await send(msg)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            pass
        except Exception:
            if not rejected:
                raise


async def _problem(send: Send, status: int, title: str) -> None:
    body = json.dumps({"type": "about:blank", "title": title, "status": status, "code": "request_rejected"}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/problem+json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
