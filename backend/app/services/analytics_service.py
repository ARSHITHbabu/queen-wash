"""Owner dashboard KPIs, charts and exports (DSH-01..05). Computed only from stored records.

Definitions (blueprint, pending owner sign-off):
* Vehicles washed: visits whose wash completed, counted on the ARRIVAL day.
* Revenue: paid bills, counted on the PAYMENT day.
* Wash time = WASH_COMPLETED - WASH_STARTED (visits flagged MISSING_STEP excluded).
* Wait before wash = WASH_STARTED - ARRIVED (RETROACTIVE visits excluded).
* Time on site = DELIVERED - ARRIVED (RETROACTIVE / LATE_CLOSE excluded).
* Ready-to-pickup = DELIVERED - READY_FOR_PICKUP.
* Bay/line utilisation = union of occupied intervals / opening hours.
* Repeat rate = customers with >= 2 visits in the last 90 days / customers with >= 1.
* WhatsApp delivery rate = (delivered + read) / (sent + delivered + read + failed).
* ANPR auto-read rate = camera plate visits auto-linked and never corrected / camera plate visits.
Every average is reported with its sample size ``n``.
"""

from __future__ import annotations

import csv
import io
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import range_bounds_utc, tz, utcnow
from app.domain.enums import OPEN_STATUSES, EventProcessingStatus, VisitFlag, VisitStatus
from app.models import Bill, Branch, Notification, RecognitionEvent, ReviewItem, SystemAlert, Visit, VisitStatusEvent
from app.services.settings_service import SettingsService



def _type_key(v) -> str:
    """Analytics count a category only once it is confirmed; AI suggestions are reported as UNCONFIRMED
    so an unverified detector guess never shows up as, e.g., a lorry wash."""
    if v.vehicle_type and v.vehicle_type_status == "CONFIRMED":
        return v.vehicle_type
    return "UNCONFIRMED"

def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds() / 60


def _stat(values: list[float]) -> dict[str, Any]:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"avg": None, "median": None, "n": 0}
    return {"avg": round(statistics.fmean(vals), 1), "median": round(statistics.median(vals), 1), "n": len(vals)}


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    out: list[tuple[datetime, datetime]] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


class AnalyticsService:
    def __init__(self, db: Session, branch_id: int) -> None:
        self.db = db
        self.branch_id = branch_id
        branch = db.get(Branch, branch_id)
        self.tz_name = branch.timezone if branch else "Asia/Kolkata"
        self.zone = tz(self.tz_name)
        self.settings = SettingsService(db, branch_id)

    # -------------------------------------------------------------- live
    def live(self) -> dict[str, Any]:
        visits = list(self.db.scalars(select(Visit).where(Visit.branch_id == self.branch_id, Visit.status.in_(OPEN_STATUSES))))
        by_status = Counter(v.status for v in visits)
        by_loc = Counter(v.location for v in visits)
        now = utcnow()
        return {
            "on_site": len(visits),
            "waiting": by_status.get(VisitStatus.ARRIVED, 0),
            "in_wash": by_status.get(VisitStatus.WASH_STARTED, 0),
            "bay1": sum(1 for v in visits if v.status == VisitStatus.WASH_STARTED and v.location == "BAY_1"),
            "bay2": sum(1 for v in visits if v.status == VisitStatus.WASH_STARTED and v.location == "BAY_2"),
            "wash_completed": by_status.get(VisitStatus.WASH_COMPLETED, 0),
            "ready_not_collected": by_status.get(VisitStatus.READY_FOR_PICKUP, 0),
            "by_location": dict(by_loc),
            "needs_review": self.db.scalar(select(func.count()).where(ReviewItem.branch_id == self.branch_id, ReviewItem.status == "OPEN")) or 0,
            "unregistered_open": sum(1 for v in visits if v.has_flag(VisitFlag.UNREGISTERED)),
            "open_alerts": self.db.scalar(select(func.count()).where(SystemAlert.branch_id == self.branch_id, SystemAlert.status != "RESOLVED")) or 0,
            "longest_ready_minutes": round(max((_minutes(v.ready_at, now) or 0) for v in visits if v.status == VisitStatus.READY_FOR_PICKUP), 1)
            if by_status.get(VisitStatus.READY_FOR_PICKUP)
            else None,
        }

    # -------------------------------------------------------------- KPIs
    def _opening_minutes(self, d: date) -> tuple[datetime, datetime] | None:
        oh = self.settings.get("business.opening_hours") or {}
        if d.weekday() not in oh.get("days", list(range(7))):
            return None
        o = time.fromisoformat(oh.get("open", "07:00"))
        c = time.fromisoformat(oh.get("close", "20:00"))
        return datetime.combine(d, o, tzinfo=self.zone), datetime.combine(d, c, tzinfo=self.zone)

    def kpis(self, start: date, end: date) -> dict[str, Any]:
        s_utc, e_utc = range_bounds_utc(start, end, self.tz_name)
        visits = list(
            self.db.scalars(
                select(Visit).where(Visit.branch_id == self.branch_id, Visit.merged_into_visit_id.is_(None), func.coalesce(Visit.arrived_at, Visit.created_at) >= s_utc, func.coalesce(Visit.arrived_at, Visit.created_at) < e_utc)
            )
        )
        real = [v for v in visits if v.status != VisitStatus.CANCELLED]
        washed = [v for v in real if v.wash_completed_at]
        by_type = Counter(_type_key(v) for v in washed)
        bills = list(self.db.scalars(select(Bill).where(Bill.branch_id == self.branch_id, Bill.status == "PAID", Bill.paid_at >= s_utc, Bill.paid_at < e_utc)))
        revenue = sum(b.total_paise for b in bills)
        rev_by_mode = defaultdict(int)
        for b in bills:
            rev_by_mode[b.payment_mode or "UNKNOWN"] += b.total_paise

        wash = _stat([_minutes(v.wash_started_at, v.wash_completed_at) for v in real if not v.has_flag(VisitFlag.MISSING_STEP)])
        wait = _stat([_minutes(v.arrived_at, v.wash_started_at) for v in real if not v.has_flag(VisitFlag.RETROACTIVE)])
        on_site = _stat([_minutes(v.arrived_at, v.delivered_at) for v in real if not (v.has_flag(VisitFlag.RETROACTIVE) or v.has_flag(VisitFlag.LATE_CLOSE))])
        pickup = _stat([_minutes(v.ready_at, v.delivered_at) for v in real if not v.has_flag(VisitFlag.LATE_CLOSE)])

        # Utilisation: wash line (Bay 1 + Bay 2 in series) and per bay where bay 2 entry is known.
        line_iv, bay1_iv, bay2_iv = [], [], []
        for v in real:
            if v.wash_started_at and v.wash_completed_at and v.wash_completed_at > v.wash_started_at:
                line_iv.append((v.wash_started_at, v.wash_completed_at))
                split = v.bay2_entered_at if v.bay2_entered_at and v.wash_started_at < v.bay2_entered_at < v.wash_completed_at else None
                bay1_iv.append((v.wash_started_at, split or v.wash_completed_at))
                if split:
                    bay2_iv.append((split, v.wash_completed_at))
        open_total = 0.0
        windows = []
        d = start
        while d <= end:
            w = self._opening_minutes(d)
            if w:
                windows.append(w)
                open_total += (w[1] - w[0]).total_seconds() / 60
            d += timedelta(days=1)

        def occupied(iv) -> float:
            tot = 0.0
            for s, e in _merge_intervals(iv):
                for ws, we in windows:
                    lo, hi = max(s, ws), min(e, we)
                    if hi > lo:
                        tot += (hi - lo).total_seconds() / 60
            return tot

        def pct(x: float) -> float | None:
            return round(100 * x / open_total, 1) if open_total else None

        # Customers: new vs repeat.
        cust_ids = {v.customer_id for v in real if v.customer_id}
        first_visit = {}
        if cust_ids:
            for cid, first in self.db.execute(
                select(Visit.customer_id, func.min(func.coalesce(Visit.arrived_at, Visit.created_at))).where(Visit.customer_id.in_(cust_ids), Visit.status != VisitStatus.CANCELLED).group_by(Visit.customer_id)
            ):
                first_visit[cid] = first
        new_c = sum(1 for c in cust_ids if first_visit.get(c) and first_visit[c] >= s_utc)
        repeat_c = len(cust_ids) - new_c
        since90 = e_utc - timedelta(days=90)
        counts90 = Counter(
            cid
            for (cid,) in self.db.execute(
                select(Visit.customer_id).where(Visit.branch_id == self.branch_id, Visit.customer_id.is_not(None), Visit.status != VisitStatus.CANCELLED, Visit.arrived_at >= since90, Visit.arrived_at < e_utc)
            )
        )
        repeat_rate = round(100 * sum(1 for c in counts90.values() if c >= 2) / len(counts90), 1) if counts90 else None

        # Notifications.
        notes = list(self.db.scalars(select(Notification).where(Notification.branch_id == self.branch_id, Notification.queued_at >= s_utc, Notification.queued_at < e_utc)))
        ns = Counter(n.status for n in notes)
        attempted = ns["SENT"] + ns["DELIVERED"] + ns["READ"] + ns["FAILED"]
        ready_latency = _stat(
            [
                (n.sent_at - n.queued_at).total_seconds()
                for n in notes
                if n.template_code == "READY" and n.sent_at
            ]
        )

        # Recognition: auto-read and correction rates.
        cam_visits = [v for v in real if v.created_via == "CAMERA" and v.entry_event_id]
        entry_events = {e.id: e for e in self.db.scalars(select(RecognitionEvent).where(RecognitionEvent.id.in_([v.entry_event_id for v in cam_visits])))} if cam_visits else {}
        plate_visits = [v for v in cam_visits if entry_events.get(v.entry_event_id) and entry_events[v.entry_event_id].plate_raw]
        auto_ok = [v for v in plate_visits if entry_events[v.entry_event_id].processing_status == EventProcessingStatus.APPLIED and not entry_events[v.entry_event_id].corrected_plate]
        events = list(self.db.scalars(select(RecognitionEvent).where(RecognitionEvent.branch_id == self.branch_id, RecognitionEvent.received_at >= s_utc, RecognitionEvent.received_at < e_utc, RecognitionEvent.mode == "OPERATIONAL")))
        ev_status = Counter(e.processing_status for e in events)
        corrected = sum(1 for e in events if e.corrected_plate)
        overrides = self.db.scalar(
            select(func.count()).where(VisitStatusEvent.branch_id == self.branch_id, VisitStatusEvent.is_override.is_(True), VisitStatusEvent.recorded_at >= s_utc, VisitStatusEvent.recorded_at < e_utc)
        ) or 0
        manual_status = self.db.scalar(
            select(func.count()).where(VisitStatusEvent.branch_id == self.branch_id, VisitStatusEvent.source == "STAFF", VisitStatusEvent.recorded_at >= s_utc, VisitStatusEvent.recorded_at < e_utc)
        ) or 0
        complete = [v for v in real if v.status == VisitStatus.DELIVERED]
        complete_timeline = sum(
            1 for v in complete if all((v.arrived_at, v.wash_started_at, v.wash_completed_at, v.ready_at, v.delivered_at)) and not v.has_flag(VisitFlag.MISSING_STEP)
        )
        return {
            "range": {"start": start.isoformat(), "end": end.isoformat()},
            "arrivals": len(real),
            "cancelled": len(visits) - len(real),
            "vehicles_washed": len(washed),
            "washed_by_type": dict(by_type),
            "delivered": len(complete),
            "unregistered_visits": sum(1 for v in real if v.has_flag(VisitFlag.UNREGISTERED)),
            "revenue_paise": revenue,
            "revenue_by_mode_paise": dict(rev_by_mode),
            "bills_paid": len(bills),
            "avg_bill_paise": round(revenue / len(bills)) if bills else None,
            "wash_minutes": wash,
            "wait_minutes": wait,
            "on_site_minutes": on_site,
            "ready_to_pickup_minutes": pickup,
            "utilisation": {
                "opening_minutes": round(open_total),
                "wash_line_pct": pct(occupied(line_iv)),
                "bay1_pct": pct(occupied(bay1_iv)),
                "bay2_pct": pct(occupied(bay2_iv)) if bay2_iv else None,
                "bay2_samples": len(bay2_iv),
            },
            "customers": {"total": len(cust_ids), "new": new_c, "repeat": repeat_c, "repeat_rate_90d_pct": repeat_rate},
            "notifications": {
                "total": len(notes),
                "by_status": dict(ns),
                "simulated": sum(1 for n in notes if n.is_simulated),
                "delivery_rate_pct": round(100 * (ns["DELIVERED"] + ns["READ"]) / attempted, 1) if attempted else None,
                "ready_send_latency_seconds": ready_latency,
            },
            "recognition": {
                "events": len(events),
                "by_status": dict(ev_status),
                "camera_plate_visits": len(plate_visits),
                "auto_read_rate_pct": round(100 * len(auto_ok) / len(plate_visits), 1) if plate_visits else None,
                "corrections": corrected,
                "correction_rate_pct": round(100 * corrected / sum(1 for e in events if e.plate_raw), 1) if any(e.plate_raw for e in events) else None,
            },
            "manual": {"overrides": overrides, "staff_status_changes": manual_status},
            "complete_timeline_pct": round(100 * complete_timeline / len(complete), 1) if complete else None,
        }

    def kpis_with_comparison(self, start: date, end: date) -> dict[str, Any]:
        days = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=days - 1)
        return {"current": self.kpis(start, end), "previous": self.kpis(prev_start, prev_end)}

    # -------------------------------------------------------------- charts
    def charts(self, start: date, end: date) -> dict[str, Any]:
        s_utc, e_utc = range_bounds_utc(start, end, self.tz_name)
        visits = list(
            self.db.scalars(select(Visit).where(Visit.branch_id == self.branch_id, Visit.status != VisitStatus.CANCELLED, Visit.merged_into_visit_id.is_(None), Visit.arrived_at >= s_utc, Visit.arrived_at < e_utc))
        )
        bills = list(self.db.scalars(select(Bill).where(Bill.branch_id == self.branch_id, Bill.status == "PAID", Bill.paid_at >= s_utc, Bill.paid_at < e_utc)))
        daily: dict[str, dict[str, Any]] = {}
        d = start
        while d <= end:
            daily[d.isoformat()] = {"date": d.isoformat(), "arrivals": 0, "washed": 0, "revenue_paise": 0}
            d += timedelta(days=1)
        heat = [[0] * 24 for _ in range(7)]
        types = Counter()
        for v in visits:
            local = v.arrived_at.astimezone(self.zone)
            key = local.date().isoformat()
            if key in daily:
                daily[key]["arrivals"] += 1
                if v.wash_completed_at:
                    daily[key]["washed"] += 1
            heat[local.weekday()][local.hour] += 1
            types[_type_key(v)] += 1
        for b in bills:
            key = b.paid_at.astimezone(self.zone).date().isoformat()
            if key in daily:
                daily[key]["revenue_paise"] += b.total_paise
        hourly = Counter(v.arrived_at.astimezone(self.zone).hour for v in visits)
        return {
            "daily": list(daily.values()),
            "heatmap": heat,
            "hourly": [{"hour": h, "arrivals": hourly.get(h, 0)} for h in range(24)],
            "vehicle_types": [{"type": k, "count": n} for k, n in types.most_common()],
        }

    # -------------------------------------------------------------- exports
    def visits_rows(self, start: date, end: date) -> list[dict[str, Any]]:
        from app.models import Customer

        s_utc, e_utc = range_bounds_utc(start, end, self.tz_name)
        rows = []
        q = (
            select(Visit, Customer.name)
            .outerjoin(Customer, Customer.id == Visit.customer_id)
            .where(Visit.branch_id == self.branch_id, func.coalesce(Visit.arrived_at, Visit.created_at) >= s_utc, func.coalesce(Visit.arrived_at, Visit.created_at) < e_utc)
            .order_by(Visit.arrived_at)
        )
        bills = {b.visit_id: b for b in self.db.scalars(select(Bill).where(Bill.branch_id == self.branch_id, Bill.status != "CANCELLED"))}

        def fmt(dt):
            return dt.astimezone(self.zone).strftime("%Y-%m-%d %H:%M") if dt else ""

        for v, cname in self.db.execute(q):
            b = bills.get(v.id)
            rows.append(
                {
                    "visit_no": v.visit_no,
                    "plate": v.plate_display or "",
                    "vehicle_type": v.vehicle_type or "",
                    "vehicle_type_status": v.vehicle_type_status,
                    "customer": cname or "",
                    "status": v.status,
                    "arrived": fmt(v.arrived_at),
                    "wash_started": fmt(v.wash_started_at),
                    "wash_completed": fmt(v.wash_completed_at),
                    "ready": fmt(v.ready_at),
                    "delivered": fmt(v.delivered_at),
                    "wash_minutes": round(_minutes(v.wash_started_at, v.wash_completed_at) or 0, 1) if v.wash_started_at and v.wash_completed_at else "",
                    "bill_no": b.bill_no if b else "",
                    "amount_rupees": f"{b.total_paise / 100:.2f}" if b else "",
                    "payment": (b.payment_mode or "") if b else "",
                    "created_via": v.created_via,
                    "flags": ",".join(v.flags or []),
                }
            )
        return rows

    def bills_rows(self, start: date, end: date) -> list[dict[str, Any]]:
        s_utc, e_utc = range_bounds_utc(start, end, self.tz_name)
        out = []
        for b in self.db.scalars(select(Bill).where(Bill.branch_id == self.branch_id, Bill.created_at >= s_utc, Bill.created_at < e_utc).order_by(Bill.financial_year, Bill.sequence)):
            out.append(
                {
                    "bill_no": b.bill_no,
                    "date": b.created_at.astimezone(self.zone).strftime("%Y-%m-%d %H:%M"),
                    "plate": b.plate_snapshot or "",
                    "vehicle_type": b.vehicle_type_snapshot or "",
                    "customer": b.customer_name_snapshot or "",
                    "subtotal_rupees": f"{b.subtotal_paise / 100:.2f}",
                    "tax_rupees": f"{b.tax_paise / 100:.2f}",
                    "total_rupees": f"{b.total_paise / 100:.2f}",
                    "status": b.status,
                    "payment_mode": b.payment_mode or "",
                    "paid_at": b.paid_at.astimezone(self.zone).strftime("%Y-%m-%d %H:%M") if b.paid_at else "",
                    "cancel_reason": b.cancelled_reason or "",
                }
            )
        return out

    @staticmethod
    def to_csv(rows: list[dict[str, Any]]) -> bytes:
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                # Neutralise spreadsheet formula injection.
                w.writerow({k: _cell_safe(v) for k, v in r.items()})
        return ("﻿" + buf.getvalue()).encode("utf-8")

    @staticmethod
    def to_xlsx(rows: list[dict[str, Any]], title: str) -> bytes:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = title[:31]
        if rows:
            ws.append(list(rows[0].keys()))
            for r in rows:
                ws.append([_cell_safe(v) for v in r.values()])
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "＝", "＋", "－", "＠")


def _cell_safe(v: Any) -> Any:
    """Neutralise spreadsheet formula injection: a leading quote on any text that a spreadsheet could
    treat as a formula, including after leading whitespace/tab/CR and full-width variants (audit L6)."""
    if isinstance(v, str) and v and (v[:1] in _FORMULA_START or v.lstrip(" \t\r\n")[:1] in _FORMULA_START):
        return "'" + v
    return v
