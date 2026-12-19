"""Business-tunable settings stored per branch (ADM-02), with typed defaults."""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import AppSetting

# Every setting the UI can edit. Values are JSON; validation by type & bounds.
DEFAULTS: dict[str, Any] = {
    # Recognition
    "recognition.confidence_threshold": 0.85,  # PRD 4.4 auto-link threshold
    "recognition.min_plate_detection_confidence": 0.35,
    "recognition.min_vehicle_confidence": 0.35,
    "recognition.min_vehicle_area_ratio": 0.02,  # ignore tiny background vehicles
    "recognition.video_sample_fps": 5.0,
    "recognition.unidentified_min_frames": 3,
    "recognition.create_unidentified_visits": True,
    # Live streams: skip full analysis of unchanging frames when no vehicle is tracked (app/vision/motion.py).
    "recognition.motion_gating": True,
    "recognition.ocr_engines": ["fast_plate_ocr", "rapidocr"],
    "recognition.enabled": True,  # Scenario J: AI can be switched off, manual mode remains
    "recognition.min_agreement": 0.6,  # share of valid reads (frames x engines) agreeing with the chosen plate
    # Corroboration: readings confirmed by fewer than min_support independent reads (other OCR engine /
    # other frames) need the stricter uncorroborated threshold. See app/domain/recognition_policy.py.
    "recognition.min_support": 2,
    # 1.0 = strict: a single OCR engine/frame never auto-accepts. Chosen on the calibration split for the
    # default detector; every measured wrong auto-accept came from single-engine reads
    # (docs/ACCURACY_IMPROVEMENTS.md). Relax only after calibrating on site data.
    "recognition.uncorroborated_threshold": 1.0,
    "recognition.unidentified_min_area_ratio": 0.08,
    # Series-less plates (KL159051) are valid but look exactly like a dropped-series misread; by default
    # they always need confirmation. When on, an otherwise-accepted series-less read that EXACTLY matches a
    # registered vehicle (and no registered plate could be its series-bearing original) is accepted.
    # Off by default: no labelled evaluation data supports it yet.
    "recognition.accept_series_less_registered": False,
    # Models (must exist in ./models; see scripts/download_models.py)
    "models.vehicle_detector": "yolox_s",
    "models.plate_detector": "tinylens-license-plate-detector-small",  # Apache-2.0 (audit 2026-12)
    "models.ocr_model": "cct-s-v2-global-model",
    # Debounce / deduplication (CAM-05)
    "dedup.entry_seconds": 600,
    "dedup.bay_seconds": 120,
    "visits.stale_open_visit_hours": 12,
    # Workflow
    "workflow.ready_delay_minutes": 0,  # PRD 4.1 drying/finishing delay
    "workflow.require_paid_bill_for_delivery": True,  # blueprint D20
    "workflow.allow_bay_skip": True,  # Q14: some vehicles get Bay 1 only
    # Sequential bays; each holds this many vehicles at once (several vehicles at different stages).
    "workflow.bay_capacity": {"BAY_1": 1, "BAY_2": 1},
    # Category & billing safeguards (critical-fixes 2026-12): the detector cannot tell autos, vans and
    # pickups from lorries/buses, so an AI category is only a SUGGESTION until staff (or a registered
    # vehicle record) confirm it, and a bill needs a confirmed category.
    "billing.require_confirmed_vehicle_type": True,
    # AI categories that count as confirmed without staff. Empty by default: no category has been
    # validated on site footage (see docs/AI_RESEARCH_DEPENDENCIES.md).
    "vehicle_category.ai_auto_confirm_types": [],
    "workflow.overstay_minutes": {"ARRIVED": 60, "WASH_STARTED": 45, "WASH_COMPLETED": 30, "READY_FOR_PICKUP": 120},
    # Notifications
    "notifications.checkin_enabled": False,  # PRD 4.3 configurable; blueprint default off
    "notifications.ready_enabled": True,
    "notifications.receipt_enabled": True,
    "notifications.language": "en",
    "notifications.max_attempts": 3,
    "notifications.retry_backoff_seconds": [30, 120, 600],
    "notifications.mock_failure_phone_suffix": "0000",  # mock provider: numbers ending with this fail
    # Billing
    "billing.gst_enabled": False,
    "billing.gst_rate_percent": 18.0,
    "billing.sac_code": "999799",
    "billing.counter_cancel_same_day_only": True,
    "billing.max_counter_discount_percent": 20.0,
    # Health
    "health.source_offline_seconds": 120,  # CAM-07: alert after 2 minutes
    # Retention (DPDP; pending legal review)
    "retention.media_days": 90,
    "retention.unregistered_read_days": 30,
    "retention.upload_days": 30,
    "retention.inactive_customer_years": 3,
    # Business
    "business.opening_hours": {"open": "07:00", "close": "20:00", "days": [0, 1, 2, 3, 4, 5, 6]},
    "business.consent_notice_version": "v1",
    "business.consent_notice_text": (
        "Queen Wash records your vehicle number, phone number and camera images of your vehicle to track "
        "your wash, send WhatsApp updates about it and issue bills. Images are deleted after 90 days. "
        "You can stop messages any time by replying STOP, or ask us to delete your data."
    ),
}

_NUMERIC_BOUNDS: dict[str, tuple[float, float]] = {
    "recognition.confidence_threshold": (0.0, 1.0),
    "recognition.min_plate_detection_confidence": (0.05, 0.99),
    "recognition.min_vehicle_confidence": (0.05, 0.99),
    "recognition.min_vehicle_area_ratio": (0.0, 0.5),
    "recognition.video_sample_fps": (0.5, 30.0),
    "recognition.unidentified_min_frames": (1, 100),
    "recognition.min_agreement": (0.0, 1.0),
    "recognition.min_support": (1, 20),
    "recognition.uncorroborated_threshold": (0.0, 1.0),
    "recognition.unidentified_min_area_ratio": (0.0, 1.0),
    "dedup.entry_seconds": (0, 86400),
    "dedup.bay_seconds": (0, 86400),
    "visits.stale_open_visit_hours": (1, 168),
    "workflow.ready_delay_minutes": (0, 240),
    "notifications.max_attempts": (1, 10),
    "billing.gst_rate_percent": (0, 28),
    "billing.max_counter_discount_percent": (0, 100),
    "health.source_offline_seconds": (30, 3600),
    "retention.media_days": (1, 3650),
    "retention.unregistered_read_days": (1, 3650),
    "retention.upload_days": (1, 3650),
    "retention.inactive_customer_years": (1, 10),
}


def _validate(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise ValidationFailed(f"Unknown setting '{key}'")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValidationFailed(f"{key} must be true/false")
    elif isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationFailed(f"{key} must be a number")
        lo, hi = _NUMERIC_BOUNDS.get(key, (float("-inf"), float("inf")))
        if not lo <= value <= hi:
            raise ValidationFailed(f"{key} must be between {lo} and {hi}")
        if isinstance(default, int) and not isinstance(default, bool):
            value = int(value)
    elif isinstance(default, str):
        if not isinstance(value, str) or len(value) > 4000:
            raise ValidationFailed(f"{key} must be text")
    elif isinstance(default, list):
        if not isinstance(value, list):
            raise ValidationFailed(f"{key} must be a list")
    elif isinstance(default, dict):
        if not isinstance(value, dict):
            raise ValidationFailed(f"{key} must be an object")
        if key == "workflow.bay_capacity":
            if set(value) != {"BAY_1", "BAY_2"} or not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 10 for v in value.values()):
                raise ValidationFailed("Bay capacity needs BAY_1 and BAY_2, each a whole number from 1 to 10")
    if key == "vehicle_category.ai_auto_confirm_types":
        from app.domain.enums import VehicleType  # noqa: PLC0415

        if not all(isinstance(v, str) and v in VehicleType.__members__ for v in value):
            raise ValidationFailed("Unknown vehicle type in the auto-confirm list")
    return value


class SettingsService:
    def __init__(self, db: Session, branch_id: int) -> None:
        self.db = db
        self.branch_id = branch_id
        self._cache: dict[str, Any] | None = None

    def all(self) -> dict[str, Any]:
        if self._cache is None:
            rows = self.db.scalars(select(AppSetting).where(AppSetting.branch_id == self.branch_id)).all()
            stored = {r.key: r.value for r in rows}
            self._cache = {k: copy.deepcopy(stored.get(k, v)) for k, v in DEFAULTS.items()}
        return self._cache

    def get(self, key: str) -> Any:
        return self.all()[key]

    def set_many(self, values: dict[str, Any], user_id: int | None) -> dict[str, tuple[Any, Any]]:
        """Returns {key: (old, new)} for audit logging."""
        changes: dict[str, tuple[Any, Any]] = {}
        current = self.all()
        for key, raw in values.items():
            value = _validate(key, raw)
            if current.get(key) == value:
                continue
            row = self.db.scalar(select(AppSetting).where(AppSetting.branch_id == self.branch_id, AppSetting.key == key))
            if row is None:
                row = AppSetting(branch_id=self.branch_id, key=key, value=value, updated_by=user_id)
                self.db.add(row)
            else:
                row.value = value
                row.updated_by = user_id
            changes[key] = (current.get(key), value)
        self._cache = None
        return changes

    def acceptance_policy(self, threshold: float | None = None):
        from app.domain.recognition_policy import AcceptancePolicy

        return AcceptancePolicy(
            threshold=float(threshold if threshold is not None else self.get("recognition.confidence_threshold")),
            min_agreement=float(self.get("recognition.min_agreement")),
            min_support=int(self.get("recognition.min_support")),
            uncorroborated_threshold=float(self.get("recognition.uncorroborated_threshold")),
        )

    def dedup_seconds_for_role(self, role: str) -> int:
        return int(self.get("dedup.entry_seconds") if role == "ENTRY" else self.get("dedup.bay_seconds"))
