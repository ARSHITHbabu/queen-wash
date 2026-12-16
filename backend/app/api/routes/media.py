"""Authenticated media access. Files are never served from a public static directory."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.api.deps import DB, AnyStaff
from app.services.media_service import MediaService

router = APIRouter(tags=["media"])


@router.get("/media/{media_id}")
def get_media(media_id: int, cur: AnyStaff, db: DB):
    svc = MediaService(db, cur.actor.branch_id)
    mf = svc.get(media_id)
    path = svc.path(mf)
    # FileResponse supports HTTP Range requests (video seeking).
    return FileResponse(
        path,
        media_type=mf.content_type,
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"},
    )
