from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import DB, AnyStaff, Owner, WriteDB
from app.core.clock import today
from app.core.errors import ValidationFailed
from app.services import audit_service
from app.services.analytics_service import AnalyticsService

router = APIRouter(tags=["analytics"], prefix="/analytics")


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or today()
    start = start or end
    if start > end:
        raise ValidationFailed("Start date is after end date")
    if (end - start).days > 366:
        raise ValidationFailed("Choose a range of at most one year")
    return start, end


@router.get("/live")
def live(cur: AnyStaff, db: DB):
    return AnalyticsService(db, cur.actor.branch_id).live()


@router.get("/kpis")
def kpis(cur: Owner, db: DB, start: date | None = None, end: date | None = None):
    s, e = _range(start, end)
    return AnalyticsService(db, cur.actor.branch_id).kpis_with_comparison(s, e)


@router.get("/charts")
def charts(cur: Owner, db: DB, start: date | None = None, end: date | None = None):
    s, e = _range(start or (today() - timedelta(days=29)), end)
    return AnalyticsService(db, cur.actor.branch_id).charts(s, e)


@router.get("/export")
def export(
    cur: Owner, db: WriteDB, dataset: str = Query("visits", pattern="^(visits|bills)$"), fmt: str = Query("csv", pattern="^(csv|xlsx)$"),
    start: date | None = None, end: date | None = None,
):
    s, e = _range(start, end)
    svc = AnalyticsService(db, cur.actor.branch_id)
    rows = svc.visits_rows(s, e) if dataset == "visits" else svc.bills_rows(s, e)
    audit_service.record(db, cur.actor, "report.export", "report", dataset, new={"format": fmt, "start": str(s), "end": str(e), "rows": len(rows)})
    db.commit()
    name = f"queen-wash-{dataset}-{s}-to-{e}.{fmt}"
    if fmt == "csv":
        body, ctype = svc.to_csv(rows), "text/csv; charset=utf-8"
    else:
        body, ctype = svc.to_xlsx(rows, dataset.title()), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(body, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="{name}"'})
