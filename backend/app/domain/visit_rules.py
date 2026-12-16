"""Visit lifecycle rules (PRD 4.1 + blueprint transition matrix). Pure functions, no I/O.

Transition kinds:
* NORMAL       – allowed for camera/system or a normal staff tap.
* FORWARD_SKIP – allowed but the visit gets the MISSING_STEP flag (a stage was not observed).
* OVERRIDE     – staff only, reason mandatory, audited; visit gets OVERRIDDEN.
* INVALID      – never allowed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.domain.enums import Location, Role, SourceRole, VisitStatus

S = VisitStatus


class TransitionKind(StrEnum):
    NORMAL = "NORMAL"
    FORWARD_SKIP = "FORWARD_SKIP"
    OVERRIDE = "OVERRIDE"
    INVALID = "INVALID"
    SAME = "SAME"


STATUS_RANK = {S.ARRIVED: 0, S.WASH_STARTED: 1, S.WASH_COMPLETED: 2, S.READY_FOR_PICKUP: 3, S.DELIVERED: 4}

_N, _F, _O, _X = TransitionKind.NORMAL, TransitionKind.FORWARD_SKIP, TransitionKind.OVERRIDE, TransitionKind.INVALID

TRANSITIONS: dict[VisitStatus, dict[VisitStatus, TransitionKind]] = {
    S.ARRIVED: {
        S.WASH_STARTED: _N,
        S.WASH_COMPLETED: _F,
        S.READY_FOR_PICKUP: _O,
        S.DELIVERED: _O,
        S.CANCELLED: _N,
    },
    S.WASH_STARTED: {
        S.ARRIVED: _O,  # undo a false start
        S.WASH_COMPLETED: _N,
        S.READY_FOR_PICKUP: _F,
        S.DELIVERED: _O,
        S.CANCELLED: _N,
    },
    S.WASH_COMPLETED: {
        S.ARRIVED: _O,
        S.WASH_STARTED: _O,  # re-wash
        S.READY_FOR_PICKUP: _N,
        S.DELIVERED: _N,  # READY recorded at the same moment, no ready message
        S.CANCELLED: _N,
    },
    S.READY_FOR_PICKUP: {
        S.ARRIVED: _O,
        S.WASH_STARTED: _O,  # re-wash after complaint
        S.WASH_COMPLETED: _O,
        S.DELIVERED: _N,
        S.CANCELLED: _O,
    },
    S.DELIVERED: {
        S.READY_FOR_PICKUP: _O,  # undo accidental delivery
        S.ARRIVED: _X,
        S.WASH_STARTED: _X,
        S.WASH_COMPLETED: _X,
        S.CANCELLED: _X,
    },
    S.CANCELLED: {
        S.ARRIVED: _O,  # reopen (owner)
        S.WASH_STARTED: _O,
        S.WASH_COMPLETED: _O,
        S.READY_FOR_PICKUP: _O,
        S.DELIVERED: _X,
    },
}

# Transitions only the owner may perform.
OWNER_ONLY = {
    (S.DELIVERED, S.READY_FOR_PICKUP),
    (S.READY_FOR_PICKUP, S.CANCELLED),
    *((S.CANCELLED, t) for t in (S.ARRIVED, S.WASH_STARTED, S.WASH_COMPLETED, S.READY_FOR_PICKUP)),
}

# Which staff roles may *request* a target status (normal taps). Overrides add the reason rule.
ROLE_TARGETS: dict[Role, set[VisitStatus]] = {
    Role.OWNER: set(S),
    Role.COUNTER: set(S),  # counter PC also acts as bay fallback in a small team
    Role.BAY: {S.ARRIVED, S.WASH_STARTED, S.WASH_COMPLETED, S.READY_FOR_PICKUP},
}

REASONS_REQUIRED_FOR = {S.CANCELLED}

OVERRIDE_REASONS = [
    "Camera missed the vehicle",
    "Camera read the wrong vehicle",
    "Re-wash requested",
    "Started by mistake",
    "Customer collected early",
    "Credit / pay later (owner approved)",
    "Correcting a staff mistake",
    "Other",
]

CANCEL_REASONS = ["Customer left", "Duplicate visit", "False detection", "Test entry", "Other"]

DEFAULT_LOCATION = {
    S.ARRIVED: Location.WAITING_AREA,
    S.WASH_STARTED: Location.BAY_1,
    S.WASH_COMPLETED: Location.PICKUP_AREA,
    S.READY_FOR_PICKUP: Location.PICKUP_AREA,
    S.DELIVERED: Location.EXITED,
}

# Logical detection points -> the status they evidence (None = location only).
SOURCE_ROLE_STATUS: dict[SourceRole, VisitStatus | None] = {
    SourceRole.ENTRY: S.ARRIVED,
    SourceRole.BAY1_ENTRY: S.WASH_STARTED,
    SourceRole.BAY1_TO_BAY2: None,
    SourceRole.BAY2_EXIT: S.WASH_COMPLETED,
    SourceRole.PICKUP_EXIT: None,
    SourceRole.DIAGNOSTIC: None,
}
SOURCE_ROLE_LOCATION: dict[SourceRole, Location | None] = {
    SourceRole.ENTRY: Location.WAITING_AREA,
    SourceRole.BAY1_ENTRY: Location.BAY_1,
    SourceRole.BAY1_TO_BAY2: Location.BAY_2,
    SourceRole.BAY2_EXIT: Location.PICKUP_AREA,
    SourceRole.PICKUP_EXIT: Location.EXITED,
    SourceRole.DIAGNOSTIC: None,
}

# For bay events: which visit statuses are plausible candidates (small set, helps near-matching).
SOURCE_ROLE_CANDIDATE_STATUSES: dict[SourceRole, tuple[VisitStatus, ...]] = {
    SourceRole.ENTRY: (S.ARRIVED,),
    SourceRole.BAY1_ENTRY: (S.ARRIVED,),
    SourceRole.BAY1_TO_BAY2: (S.WASH_STARTED,),
    SourceRole.BAY2_EXIT: (S.WASH_STARTED,),
    SourceRole.PICKUP_EXIT: (S.READY_FOR_PICKUP, S.WASH_COMPLETED, S.DELIVERED),
    SourceRole.DIAGNOSTIC: (),
}

TIMESTAMP_FIELD = {
    S.ARRIVED: "arrived_at",
    S.WASH_STARTED: "wash_started_at",
    S.WASH_COMPLETED: "wash_completed_at",
    S.READY_FOR_PICKUP: "ready_at",
    S.DELIVERED: "delivered_at",
    S.CANCELLED: "cancelled_at",
}


def classify(current: VisitStatus, target: VisitStatus) -> TransitionKind:
    if current == target:
        return TransitionKind.SAME
    return TRANSITIONS.get(current, {}).get(target, TransitionKind.INVALID)


@dataclass(frozen=True)
class TransitionDecision:
    allowed: bool
    kind: TransitionKind
    message: str = ""
    requires_reason: bool = False


def check_staff_transition(
    current: VisitStatus, target: VisitStatus, role: Role, *, reason: str | None, override: bool
) -> TransitionDecision:
    kind = classify(current, target)
    if kind == TransitionKind.SAME:
        return TransitionDecision(False, kind, f"Visit is already {current.value}")
    if kind == TransitionKind.INVALID:
        return TransitionDecision(False, kind, f"{current.value} -> {target.value} is not allowed; create a new visit instead")
    if target not in ROLE_TARGETS[role]:
        return TransitionDecision(False, kind, f"Role {role.value} cannot set {target.value}")
    if (current, target) in OWNER_ONLY and role != Role.OWNER:
        return TransitionDecision(False, kind, "Only the owner can perform this override", True)
    needs_reason = kind == TransitionKind.OVERRIDE or target in REASONS_REQUIRED_FOR
    if kind == TransitionKind.OVERRIDE and not override:
        return TransitionDecision(False, kind, "This change is an override; confirm it and give a reason", True)
    if needs_reason and not (reason and reason.strip()):
        return TransitionDecision(False, kind, "A reason is required", True)
    return TransitionDecision(True, kind, requires_reason=needs_reason)


@dataclass(frozen=True)
class CameraDecision:
    action: str  # "advance" | "duplicate" | "backfill" | "ignore"
    kind: TransitionKind
    message: str


def check_camera_transition(current: VisitStatus, target: VisitStatus, has_timestamp: bool) -> CameraDecision:
    """Camera/system events never move a visit backwards and never override staff decisions."""
    if current in (S.DELIVERED, S.CANCELLED):
        return CameraDecision("ignore", TransitionKind.INVALID, f"visit already {current.value}")
    if current == target:
        return CameraDecision("duplicate", TransitionKind.SAME, "status already recorded")
    if STATUS_RANK[target] < STATUS_RANK[current]:
        if not has_timestamp:
            return CameraDecision("backfill", TransitionKind.NORMAL, "late event fills a missing timestamp")
        return CameraDecision("ignore", TransitionKind.INVALID, "event is older than current status")
    kind = classify(current, target)
    if kind in (TransitionKind.NORMAL, TransitionKind.FORWARD_SKIP):
        return CameraDecision("advance", kind, "")
    return CameraDecision("ignore", kind, f"camera cannot perform {current.value} -> {target.value}")
