"""Recognition event ingestion: the single entry point from any producer into business logic.

Pipeline (per event):
  idempotency -> source resolution -> plate validation -> debounce/dedup ->
  confidence gate -> visit matching -> visit create / camera transition / review item.

Rules implemented from PRD 4.4 and CAM-05; extended per blueprint (bay matching
against a small candidate set, retroactive visits, open visits absorbing reads).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.core.events import emit
from app.domain import plates
from app.domain.recognition_policy import decide
from app.domain.enums import (
    OPEN_STATUSES,
    EventMethod,
    EventProcessingStatus,
    EventSource,
    Location,
    ProcessingMode,
    RecognitionEventType,
    RecognitionMethod,
    ReviewKind,
    SourceRole,
    SourceStatus,
    VisitFlag,
    VisitStatus,
)
from app.domain.visit_rules import SOURCE_ROLE_CANDIDATE_STATUSES
from app.models import InputSource, RecognitionEvent, Vehicle, Visit
from app.schemas.events import RecognitionEventIn
from app.services.context import Actor
from app.services.review_service import ReviewService
from app.services.settings_service import SettingsService
from app.services.visit_service import VisitService

log = logging.getLogger(__name__)
P = EventProcessingStatus

RETRO_STATUS = {
    SourceRole.BAY1_ENTRY: (VisitStatus.WASH_STARTED, Location.BAY_1),
    SourceRole.BAY1_TO_BAY2: (VisitStatus.WASH_STARTED, Location.BAY_2),
    SourceRole.BAY2_EXIT: (VisitStatus.WASH_COMPLETED, Location.PICKUP_AREA),
}


class RecognitionService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id
        self.settings = SettingsService(db, actor.branch_id)
        self.visits = VisitService(db, actor)
        self.reviews = ReviewService(db, actor)

    # ------------------------------------------------------------------ entry point
    def ingest(self, data: RecognitionEventIn) -> tuple[RecognitionEvent, bool]:
        """Returns (event, is_new). Re-posting the same event_uid is a no-op (CAM-08 replay safety)."""
        existing = self.db.scalar(select(RecognitionEvent).where(RecognitionEvent.event_uid == data.event_uid))
        if existing:
            return existing, False
        source = self._resolve_source(data)
        role = SourceRole(source.role)
        analysis = plates.analyse(data.plate_raw, allow_other=data.method == RecognitionMethod.MANUAL) if data.plate_raw else None
        ev = RecognitionEvent(
            branch_id=self.branch_id,
            event_uid=data.event_uid,
            source_id=source.id,
            source_role=role,
            event_type=data.event_type if (analysis and analysis.cleaned) else RecognitionEventType.VEHICLE_NO_PLATE,
            method=data.method,
            origin=data.origin,
            mode=data.mode,
            plate_raw=data.plate_raw,
            plate_canonical=analysis.canonical if analysis else None,
            plate_display=analysis.display if analysis else None,
            plate_format=analysis.format.value if analysis else None,
            plate_valid=analysis.is_valid if analysis else None,
            plate_ambiguous=analysis.is_ambiguous if analysis else None,
            plate_issues=analysis.issues if analysis else None,
            plate_candidates=[c.__dict__ | {"format": c.format.value} for c in analysis.candidates] if analysis else None,
            vehicle_type=data.vehicle_type,
            vehicle_class=data.vehicle_class,
            detection_confidence=data.detection_confidence,
            plate_detection_confidence=data.plate_detection_confidence,
            ocr_confidence=data.ocr_confidence,
            char_confidences=data.char_confidences,
            observations=data.observations,
            agreement=data.agreement,
            support=data.support,
            alternatives=data.alternatives,
            track_id=data.track_id,
            direction=data.direction,
            captured_at=data.captured_at,
            snapshot_media_id=data.snapshot_media_id,
            plate_crop_media_id=data.plate_crop_media_id,
            job_id=data.job_id,
            engine=data.engine,
            created_by=self.actor.user_id,
        )
        self.db.add(ev)
        self.db.flush()
        now = utcnow()
        source.last_event_at = max(source.last_event_at or data.captured_at, data.captured_at)
        if source.kind not in ("VIRTUAL",):
            source.last_seen_at = now
            if source.status in (SourceStatus.OFFLINE, SourceStatus.IDLE):
                source.status = SourceStatus.ONLINE
        try:
            try:
                with self.db.begin_nested():
                    self._process(ev, source, role, analysis)
            except IntegrityError:
                # A concurrent event for the same plate created the open visit first (the database
                # allows one open visit per plate). Re-run: this event now matches that visit.
                log.info("recognition event %s raced another event; re-processing", ev.event_uid)
                with self.db.begin_nested():
                    self._process(ev, source, role, analysis)
        except ValidationFailed:
            raise
        except Exception as e:  # keep the event; surface the failure
            log.exception("recognition event %s failed", ev.event_uid)
            ev.processing_status, ev.outcome = P.FAILED, f"processing error: {e}"
        ev.processed_at = utcnow()
        emit(
            self.db,
            "recognition.event",
            {
                "id": ev.id,
                "source_id": source.id,
                "source_role": role.value,
                "plate": ev.plate_display or ev.plate_raw,
                "status": ev.processing_status,
                "outcome": ev.outcome,
                "visit_id": ev.visit_id,
                "mode": ev.mode,
                "job_id": ev.job_id,
            },
            self.branch_id,
        )
        return ev, True

    def _resolve_source(self, data: RecognitionEventIn) -> InputSource:
        src = None
        if data.source_id:
            src = self.db.get(InputSource, data.source_id)
        elif data.source_code:
            src = self.db.scalar(select(InputSource).where(InputSource.branch_id == self.branch_id, InputSource.code == data.source_code))
        if not src or src.branch_id != self.branch_id:
            raise NotFound("Input source not found")
        if not src.enabled and data.mode == ProcessingMode.OPERATIONAL:
            raise ValidationFailed(f"Source {src.code} is disabled")
        return src

    # ------------------------------------------------------------------ processing
    def _threshold(self, source: InputSource) -> float:
        return float(source.min_confidence if source.min_confidence is not None else self.settings.get("recognition.confidence_threshold"))

    def _process(self, ev: RecognitionEvent, source: InputSource, role: SourceRole, a: plates.PlateAnalysis | None) -> None:
        if ev.mode == ProcessingMode.RECOGNITION_ONLY:
            ev.processing_status, ev.outcome = P.IGNORED, "recognition-only mode: no visit changes"
            return
        if role == SourceRole.DIAGNOSTIC:
            ev.processing_status, ev.outcome = P.IGNORED, "diagnostic source: no visit changes"
            return

        has_text = bool(a and a.cleaned)
        if not has_text:
            self._handle_no_plate(ev, source, role)
            return

        manual = ev.method in (RecognitionMethod.MANUAL,)
        conf = ev.ocr_confidence
        threshold = self._threshold(source)
        decision = decide(
            confident_format=bool(a and a.is_confident_format),
            confidence=conf,
            agreement=ev.agreement,
            support=ev.support,
            manual=manual,
            policy=self.settings.acceptance_policy(threshold),
            auto_issue=self._auto_issue(a),
        )
        confident = decision.accepted
        self._reject_reason = decision.reason
        canonical = a.canonical if a else None

        # Debounce (CAM-05): same plate at the same detection point within the window.
        if canonical:
            dup = self._find_duplicate(ev, source, role, canonical)
            if dup is not None:
                ev.processing_status, ev.duplicate_of_id = P.DUPLICATE, dup.id
                ev.visit_id = dup.visit_id
                ev.outcome = f"duplicate of event #{dup.id} (within debounce window)"
                v = self.db.get(Visit, dup.visit_id) if dup.visit_id else None
                if v is not None:
                    # The later event can carry what the first lacked (e.g. the BUS category of the full
                    # vehicle track after a plate-only fragment created the visit): enrich, never overwrite.
                    added = self.visits.enrich_from_event(v, ev)
                    if added:
                        ev.outcome += "; visit enriched: " + ", ".join(added)
                return

        if role == SourceRole.ENTRY:
            self._handle_entry(ev, source, a, confident, conf, threshold)
        else:
            self._handle_bay(ev, source, role, a, confident, conf, threshold)

    def _auto_issue(self, a: plates.PlateAnalysis | None) -> str | None:
        """The plate-text objection to automatic acceptance (truncation signs). A series-less read may be
        waived ONLY when the owner enabled it AND it exactly matches a registered vehicle AND no registered
        plate could be its series-bearing original (same state, RTO and number with series letters)."""
        if a is None:
            return None
        issue = a.auto_accept_issue
        if issue == plates.SERIES_LESS_ISSUE and a.canonical and self.settings.get("recognition.accept_series_less_registered"):
            registered = self.db.scalar(select(Vehicle.id).where(Vehicle.branch_id == self.branch_id, Vehicle.plate_canonical == a.canonical))
            if registered:
                m = plates._STANDARD.match(a.canonical)
                state, rto, _series, number = m.groups() if m else ("", "", "", "")
                lookalikes = [
                    p
                    for p in self.db.scalars(select(Vehicle.plate_canonical).where(Vehicle.branch_id == self.branch_id, Vehicle.plate_canonical.like(f"{state}{rto}%{number}")))
                    if p != a.canonical
                ]
                if not lookalikes:
                    return None
        return issue

    def _find_duplicate(self, ev: RecognitionEvent, source: InputSource, role: SourceRole, canonical: str) -> RecognitionEvent | None:
        window = source.dedup_window_seconds if source.dedup_window_seconds is not None else self.settings.dedup_seconds_for_role(role)
        if window <= 0:
            return None
        lo, hi = ev.captured_at - timedelta(seconds=window), ev.captured_at + timedelta(seconds=window)
        return self.db.scalar(
            select(RecognitionEvent)
            .where(
                RecognitionEvent.branch_id == self.branch_id,
                RecognitionEvent.id != ev.id,
                RecognitionEvent.source_role == role,
                RecognitionEvent.mode == ProcessingMode.OPERATIONAL,
                RecognitionEvent.processing_status.in_([P.APPLIED, P.NEEDS_REVIEW]),
                RecognitionEvent.captured_at >= lo,
                RecognitionEvent.captured_at <= hi,
                (RecognitionEvent.plate_canonical == canonical) | (RecognitionEvent.corrected_plate == canonical),
            )
            .order_by(RecognitionEvent.captured_at)
            .limit(1)
        )

    def _suggestions(self, a: plates.PlateAnalysis, *, candidate_visits: list[Visit] | None = None) -> list[dict[str, Any]]:
        """Suggestions for one-tap confirmation: format fixes, registered near-matches, open visits."""
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        registered = {v.plate_canonical: v for v in self.db.scalars(select(Vehicle).where(Vehicle.branch_id == self.branch_id))}
        read = a.canonical or a.cleaned
        if candidate_visits:
            for m in plates.find_near_matches(read, [v.plate_canonical for v in candidate_visits if v.plate_canonical]):
                visit = next(v for v in candidate_visits if v.plate_canonical == m.plate)
                out.append({"type": "open_visit", "plate": m.plate, "visit_id": visit.id, "visit_no": visit.visit_no, "reason": m.reason})
                seen.add(m.plate)
        if a.canonical and a.canonical in registered and a.canonical not in seen:
            out.append({"type": "registered", "plate": a.canonical, "vehicle_id": registered[a.canonical].id, "reason": "exact match (low confidence)"})
            seen.add(a.canonical)
        for c in a.candidates:
            if c.canonical not in seen:
                out.append({"type": "format_fix", "plate": c.canonical, "registered": c.canonical in registered, "reason": c.note})
                seen.add(c.canonical)
        for m in plates.find_near_matches(read, list(registered)):
            if m.plate not in seen:
                out.append({"type": "registered", "plate": m.plate, "vehicle_id": registered[m.plate].id, "reason": m.reason})
                seen.add(m.plate)
        # Registered candidates first: "if exactly one candidate is registered" is the strongest hint.
        out.sort(key=lambda s: (s["type"] != "open_visit", not (s["type"] == "registered" or s.get("registered"))))
        return out[:6]

    def _review_kind(self, a: plates.PlateAnalysis, confident_format: bool) -> ReviewKind:
        if not a.is_valid:
            return ReviewKind.INVALID_PLATE
        if a.is_ambiguous:
            return ReviewKind.AMBIGUOUS_PLATE
        return ReviewKind.LOW_CONFIDENCE

    # ------------------------------------------------------------------ entry
    def _handle_entry(self, ev, source, a, confident, conf, threshold) -> None:
        canonical = a.canonical
        if canonical:
            open_visit = self.visits.open_visit_for_plate(canonical)
            if open_visit:
                ev.visit_id, ev.matched_vehicle_id = open_visit.id, open_visit.vehicle_id
                stale_h = int(self.settings.get("visits.stale_open_visit_hours"))
                if open_visit.status == VisitStatus.ARRIVED and ev.captured_at - (open_visit.arrived_at or ev.captured_at) < timedelta(hours=stale_h):
                    ev.processing_status, ev.outcome = P.DUPLICATE, f"already checked in as {open_visit.visit_no}"
                    added = self.visits.enrich_from_event(open_visit, ev)
                    if added:
                        ev.outcome += "; visit enriched: " + ", ".join(added)
                    return
                # Seen at the entry again while washing/ready, or an old visit was never closed.
                open_visit.add_flag(VisitFlag.POSSIBLE_DUPLICATE)
                self.reviews.create(
                    ReviewKind.POSSIBLE_DUPLICATE_VISIT,
                    f"{open_visit.plate_display} seen at the entry again while visit {open_visit.visit_no} is {open_visit.status}",
                    visit=open_visit,
                    event=ev,
                    details={"open_status": open_visit.status},
                )
                ev.processing_status, ev.outcome = P.NEEDS_REVIEW, f"open visit {open_visit.visit_no} exists; flagged possible duplicate"
                return

        if confident:
            v = self.visits.create_visit(
                plate_canonical=canonical,
                plate_display=a.display,
                vehicle_type=ev.vehicle_type,
                ai_vehicle_class=ev.vehicle_class,
                ai_vehicle_confidence=ev.detection_confidence,
                occurred_at=ev.captured_at,
                source=EventSource.CAMERA,
                origin=EventMethod(ev.origin),
                source_id=source.id,
                recognition_event_id=ev.id,
                snapshot_media_id=ev.snapshot_media_id,
                plate_crop_media_id=ev.plate_crop_media_id,
            )
            ev.visit_id, ev.matched_vehicle_id = v.id, v.vehicle_id
            ev.processing_status = P.APPLIED
            if v.vehicle_id:
                ev.outcome = f"visit {v.visit_no} created, linked to registered vehicle"
            else:
                ev.outcome = f"visit {v.visit_no} created for NEW vehicle"
                near = [s for s in self._suggestions(a) if s["type"] == "registered" and s["plate"] != canonical]
                if near:
                    v.add_flag(VisitFlag.NEEDS_REVIEW)
                    v.needs_review = True
                    self.reviews.create(
                        ReviewKind.NEAR_MATCH,
                        f"{a.display} is not registered but is close to a known vehicle",
                        visit=v,
                        event=ev,
                        suggestions=near,
                    )
                    ev.outcome += "; close to a registered plate, sent to review"
            return

        if not a.is_valid and not ev.vehicle_type and ev.method != RecognitionMethod.MANUAL:
            # Text that is not a plate format AND no vehicle was detected with it (a plate-only track
            # fragment, a sign, a sticker): too weak to create a visit (capability audit: a fragment of a
            # bus video read "1175" and created a false visit). Kept for review; no visit is created.
            self.reviews.create(
                ReviewKind.PLATE_ONLY_READ,
                f"{source.name}: text '{ev.plate_raw}' read without a detected vehicle; no visit created",
                event=ev,
                suggestions=self._suggestions(a, candidate_visits=self.visits.open_visits((VisitStatus.ARRIVED,))),
                details={"raw": ev.plate_raw, "confidence": conf, "issues": a.issues},
            )
            ev.processing_status, ev.outcome = P.NEEDS_REVIEW, "plate-only read in no valid format and no vehicle detected: no visit created"
            return

        # Low confidence / invalid / ambiguous: create the visit so the wash is not blocked, flag for review.
        if a.is_confident_format and self._reject_reason:
            reason = self._reject_reason
        else:
            reason = "; ".join(a.issues) or self._reject_reason or "unconfirmed"
        tentative = canonical if (a.is_valid and canonical and not self.visits.open_visit_for_plate(canonical)) else None
        v = self.visits.create_visit(
            plate_canonical=tentative,
            plate_display=a.display if tentative else None,
            vehicle_type=ev.vehicle_type,
            ai_vehicle_class=ev.vehicle_class,
            ai_vehicle_confidence=ev.detection_confidence,
            occurred_at=ev.captured_at,
            source=EventSource.CAMERA,
            origin=EventMethod(ev.origin),
            source_id=source.id,
            recognition_event_id=ev.id,
            snapshot_media_id=ev.snapshot_media_id,
            plate_crop_media_id=ev.plate_crop_media_id,
            flags=[VisitFlag.NEEDS_REVIEW],
        )
        if not tentative:
            v.remove_flag(VisitFlag.UNIDENTIFIED)  # a plate WAS read, just not confirmed
            v.add_flag(VisitFlag.NEEDS_REVIEW)
        v.needs_review = True
        self.reviews.create(
            self._review_kind(a, a.is_confident_format),
            f"Plate read '{ev.plate_raw}' needs confirmation ({reason})",
            visit=v,
            event=ev,
            suggestions=self._suggestions(a),
            details={"raw": ev.plate_raw, "confidence": conf, "threshold": threshold, "support": ev.support, "agreement": ev.agreement, "issues": a.issues, "reason": reason},
        )
        ev.visit_id, ev.matched_vehicle_id = v.id, v.vehicle_id
        ev.processing_status, ev.outcome = P.NEEDS_REVIEW, f"visit {v.visit_no} created as NEEDS REVIEW ({reason})"

    # ------------------------------------------------------------------ bays / exit
    def _candidates(self, role: SourceRole) -> list[Visit]:
        statuses = SOURCE_ROLE_CANDIDATE_STATUSES.get(role, ())
        if not statuses:
            return []
        rows = self.visits.open_visits(tuple(s for s in statuses if s in OPEN_STATUSES))
        if VisitStatus.DELIVERED in statuses:
            cutoff = utcnow() - timedelta(hours=3)
            rows += list(
                self.db.scalars(
                    select(Visit).where(Visit.branch_id == self.branch_id, Visit.status == VisitStatus.DELIVERED, Visit.delivered_at >= cutoff, Visit.location != Location.EXITED)
                )
            )
        return rows

    def _handle_bay(self, ev, source, role, a, confident, conf, threshold) -> None:
        canonical = a.canonical
        visit = self.visits.open_visit_for_plate(canonical) if canonical else None
        if visit is None and canonical and role == SourceRole.PICKUP_EXIT:
            visit = next((v for v in self._candidates(role) if v.plate_canonical == canonical), None)

        if visit is not None and (confident or canonical == visit.plate_canonical):
            # An exact match against an open visit corroborates even a low-confidence read.
            outcome = self.visits.camera_observed(
                visit, role, ev.captured_at, origin=EventMethod(ev.origin), source_id=source.id, recognition_event_id=ev.id, snapshot_media_id=ev.snapshot_media_id
            )
            ev.visit_id, ev.matched_vehicle_id = visit.id, visit.vehicle_id
            ignored = outcome.startswith("ignored") or outcome in ("no change", "status already recorded")
            ev.processing_status = P.IGNORED if outcome.startswith("ignored") else (P.DUPLICATE if ignored else P.APPLIED)
            ev.outcome = f"{visit.visit_no}: {outcome}"
            return

        candidates = self._candidates(role)
        if not confident:
            suggestions = self._suggestions(a, candidate_visits=candidates)
            if not suggestions and candidates:
                suggestions = [{"type": "open_visit", "visit_id": c.id, "visit_no": c.visit_no, "plate": c.plate_canonical, "reason": "waiting in queue (oldest first)"} for c in candidates[:5]]
            kind = ReviewKind.NEAR_MATCH if any(s["type"] == "open_visit" for s in suggestions) else ReviewKind.UNMATCHED_BAY_EVENT
            self.reviews.create(
                kind,
                f"{source.name}: plate read '{ev.plate_raw}' could not be matched confidently",
                event=ev,
                suggestions=suggestions,
                details={"raw": ev.plate_raw, "confidence": conf, "threshold": threshold, "issues": a.issues, "role": role.value},
            )
            ev.processing_status, ev.outcome = P.NEEDS_REVIEW, "bay read needs confirmation; no status changed"
            return

        # Confident read with no open visit.
        if role == SourceRole.PICKUP_EXIT:
            ev.processing_status, ev.outcome = P.IGNORED, "exit read with no matching visit"
            return
        status, loc = RETRO_STATUS[role]
        v = self.visits.create_visit(
            plate_canonical=canonical,
            plate_display=a.display,
            vehicle_type=ev.vehicle_type,
            ai_vehicle_class=ev.vehicle_class,
            ai_vehicle_confidence=ev.detection_confidence,
            occurred_at=ev.captured_at,
            source=EventSource.CAMERA,
            origin=EventMethod(ev.origin),
            initial_status=status,
            location=loc,
            source_id=source.id,
            recognition_event_id=ev.id,
            snapshot_media_id=ev.snapshot_media_id,
            plate_crop_media_id=ev.plate_crop_media_id,
        )
        unidentified = [c for c in self.visits.open_visits((VisitStatus.ARRIVED,)) if c.has_flag(VisitFlag.UNIDENTIFIED) and c.id != v.id]
        self.reviews.create(
            ReviewKind.RETROACTIVE_VISIT,
            f"{a.display} was first seen at {source.name}; visit created retroactively (entry not recorded)",
            visit=v,
            event=ev,
            suggestions=[{"type": "merge", "visit_id": c.id, "visit_no": c.visit_no, "reason": "unidentified vehicle waiting"} for c in unidentified[:5]],
        )
        ev.visit_id, ev.matched_vehicle_id = v.id, v.vehicle_id
        ev.processing_status, ev.outcome = P.APPLIED, f"retroactive visit {v.visit_no} created at {status.value}"

    def _handle_no_plate(self, ev, source, role) -> None:
        if role == SourceRole.ENTRY:
            if not self.settings.get("recognition.create_unidentified_visits"):
                ev.processing_status, ev.outcome = P.IGNORED, "vehicle without readable plate (unidentified visits disabled)"
                return
            v = self.visits.create_visit(
                plate_canonical=None,
                plate_display=None,
                vehicle_type=ev.vehicle_type,
                ai_vehicle_class=ev.vehicle_class,
                ai_vehicle_confidence=ev.detection_confidence,
                occurred_at=ev.captured_at,
                source=EventSource.CAMERA,
                origin=EventMethod(ev.origin),
                source_id=source.id,
                recognition_event_id=ev.id,
                snapshot_media_id=ev.snapshot_media_id,
                plate_crop_media_id=ev.plate_crop_media_id,
            )
            self.reviews.create(
                ReviewKind.UNIDENTIFIED_VEHICLE,
                f"Vehicle ({(ev.vehicle_type or 'unknown type').lower()}) entered without a readable plate",
                visit=v,
                event=ev,
            )
            ev.visit_id = v.id
            ev.processing_status, ev.outcome = P.NEEDS_REVIEW, f"unidentified visit {v.visit_no} created"
            return
        candidates = self._candidates(role)
        self.reviews.create(
            ReviewKind.UNMATCHED_BAY_EVENT,
            f"{source.name}: vehicle detected without a readable plate. Which vehicle was it?",
            event=ev,
            suggestions=[
                {"type": "open_visit", "visit_id": c.id, "visit_no": c.visit_no, "plate": c.plate_canonical, "reason": "in queue (oldest first)"} for c in candidates[:6]
            ],
            details={"role": role.value},
        )
        ev.processing_status, ev.outcome = P.NEEDS_REVIEW, "vehicle without plate at bay; staff to confirm which visit"

    # ------------------------------------------------------------------ manual plate entry
    def manual_event(self, source_id: int, plate: str, vehicle_type: str | None) -> RecognitionEvent:
        """Staff types what the camera should have read at a detection point (same business path)."""
        if not plates.analyse(plate, allow_other=True).is_valid:
            raise ValidationFailed("Plate is not in a recognised format")
        a = plates.analyse(plate, allow_other=True)
        data = RecognitionEventIn(
            source_id=source_id,
            event_type=RecognitionEventType.MANUAL_ENTRY,
            method=RecognitionMethod.MANUAL,
            origin=EventMethod.MANUAL,
            plate_raw=a.canonical,
            vehicle_type=vehicle_type,
            captured_at=utcnow(),
        )
        ev, _ = self.ingest(data)
        return ev
