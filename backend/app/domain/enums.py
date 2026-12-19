"""Domain vocabulary shared by every module. Stored as strings for DB portability."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    OWNER = "OWNER"  # admin: everything
    COUNTER = "COUNTER"  # front desk
    BAY = "BAY"  # wash crew tablet


class VehicleType(StrEnum):
    CAR = "CAR"
    BIKE = "BIKE"
    LORRY = "LORRY"
    AUTO = "AUTO"  # auto-rickshaw
    BUS = "BUS"
    VAN = "VAN"
    OTHER = "OTHER"


class VehicleTypeStatus(StrEnum):
    """Is the visit's business category settled? Only CONFIRMED may price a bill."""

    CONFIRMED = "CONFIRMED"  # staff chose it, or the registered vehicle record has it
    SUGGESTED = "SUGGESTED"  # AI suggestion awaiting confirmation
    UNKNOWN = "UNKNOWN"  # nothing known (plate-only read, manual visit without type)


class VehicleTypeSource(StrEnum):
    VEHICLE_RECORD = "VEHICLE_RECORD"  # registered vehicle (staff-entered when registered)
    STAFF = "STAFF"
    AI = "AI"


class VisitStatus(StrEnum):
    ARRIVED = "ARRIVED"
    WASH_STARTED = "WASH_STARTED"
    WASH_COMPLETED = "WASH_COMPLETED"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


OPEN_STATUSES = (
    VisitStatus.ARRIVED,
    VisitStatus.WASH_STARTED,
    VisitStatus.WASH_COMPLETED,
    VisitStatus.READY_FOR_PICKUP,
)
TERMINAL_STATUSES = (VisitStatus.DELIVERED, VisitStatus.CANCELLED)


class Location(StrEnum):
    WAITING_AREA = "WAITING_AREA"
    BAY_1 = "BAY_1"
    BAY_2 = "BAY_2"
    PICKUP_AREA = "PICKUP_AREA"
    EXITED = "EXITED"
    UNKNOWN = "UNKNOWN"


class VisitFlag(StrEnum):
    NEEDS_REVIEW = "NEEDS_REVIEW"  # blocks WhatsApp until resolved
    UNIDENTIFIED = "UNIDENTIFIED"  # no plate read; blocks WhatsApp
    NEW_VEHICLE = "NEW_VEHICLE"  # plate not in register (counter alert)
    UNREGISTERED = "UNREGISTERED"  # no customer linked; no WhatsApp
    RETROACTIVE = "RETROACTIVE"  # created from a bay event; arrival unknown
    MISSING_STEP = "MISSING_STEP"  # a stage was skipped / not observed
    SKIPPED_BAY = "SKIPPED_BAY"  # permitted bay skip (e.g. Bay 1 only)
    OVERRIDDEN = "OVERRIDDEN"  # at least one override event exists
    LATE_EVENTS = "LATE_EVENTS"  # out-of-order / buffered events were applied
    POSSIBLE_DUPLICATE = "POSSIBLE_DUPLICATE"
    MERGED = "MERGED"
    OVERSTAY = "OVERSTAY"
    LATE_CLOSE = "LATE_CLOSE"
    BAY_CONFLICT = "BAY_CONFLICT"  # a camera/staff move into a full bay was held; staff to resolve


class EventSource(StrEnum):
    """Who caused a status/location change (PRD 6.3 StatusEvent.source)."""

    CAMERA = "CAMERA"
    STAFF = "STAFF"
    SYSTEM = "SYSTEM"


class EventMethod(StrEnum):
    """How an event was produced — shown in the UI so simulated data is never mistaken for live."""

    AUTOMATIC = "AUTOMATIC"  # live camera / edge device
    MANUAL = "MANUAL"  # staff action
    UPLOADED = "UPLOADED"  # derived from uploaded/recorded media assigned to a virtual source
    SIMULATED = "SIMULATED"  # explicitly simulated (test tools)


class SourceRole(StrEnum):
    """Logical detection points. A physical camera may serve one role."""

    ENTRY = "ENTRY"  # vehicle entrance -> ARRIVED
    BAY1_ENTRY = "BAY1_ENTRY"  # mouth of Bay 1 -> WASH_STARTED, location BAY_1
    BAY1_TO_BAY2 = "BAY1_TO_BAY2"  # transition -> location BAY_2
    BAY2_EXIT = "BAY2_EXIT"  # exit of Bay 2 -> WASH_COMPLETED
    PICKUP_EXIT = "PICKUP_EXIT"  # site exit -> location EXITED (does not deliver)
    DIAGNOSTIC = "DIAGNOSTIC"  # recognition only, never drives visits


class SourceKind(StrEnum):
    VIRTUAL = "VIRTUAL"  # uploaded images/videos assigned to a logical point
    RTSP = "RTSP"  # IP camera / NVR channel
    WEBCAM = "WEBCAM"  # local capture device index
    FILE = "FILE"  # recorded footage on local disk, replayed as a stream
    EXTERNAL = "EXTERNAL"  # edge box / ANPR camera posting events via API


class SourceStatus(StrEnum):
    IDLE = "IDLE"  # virtual source awaiting uploads
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"
    DISABLED = "DISABLED"
    ERROR = "ERROR"


class RecognitionEventType(StrEnum):
    PLATE_READ = "PLATE_READ"  # vehicle + plate text
    VEHICLE_NO_PLATE = "VEHICLE_NO_PLATE"  # vehicle detected, no plate read
    MANUAL_ENTRY = "MANUAL_ENTRY"  # staff typed the plate


class RecognitionMethod(StrEnum):
    ANPR_PIPELINE = "ANPR_PIPELINE"
    EXTERNAL_DEVICE = "EXTERNAL_DEVICE"
    MANUAL = "MANUAL"
    SIMULATED = "SIMULATED"


class EventProcessingStatus(StrEnum):
    PENDING = "PENDING"
    APPLIED = "APPLIED"  # changed or created a visit
    DUPLICATE = "DUPLICATE"  # suppressed by debounce / idempotency
    NEEDS_REVIEW = "NEEDS_REVIEW"
    IGNORED = "IGNORED"  # e.g. recognition-only, diagnostic source, stale
    FAILED = "FAILED"


class ProcessingMode(StrEnum):
    RECOGNITION_ONLY = "RECOGNITION_ONLY"
    OPERATIONAL = "OPERATIONAL"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class JobKind(StrEnum):
    IMAGE_RECOGNITION = "IMAGE_RECOGNITION"
    VIDEO_RECOGNITION = "VIDEO_RECOGNITION"


class MediaKind(StrEnum):
    UPLOAD_IMAGE = "UPLOAD_IMAGE"
    UPLOAD_VIDEO = "UPLOAD_VIDEO"
    SNAPSHOT = "SNAPSHOT"  # full / vehicle frame
    PLATE_CROP = "PLATE_CROP"
    ANNOTATED_IMAGE = "ANNOTATED_IMAGE"
    ANNOTATED_VIDEO = "ANNOTATED_VIDEO"
    EXPORT = "EXPORT"


class ReviewKind(StrEnum):
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    INVALID_PLATE = "INVALID_PLATE"
    AMBIGUOUS_PLATE = "AMBIGUOUS_PLATE"
    NEAR_MATCH = "NEAR_MATCH"
    UNIDENTIFIED_VEHICLE = "UNIDENTIFIED_VEHICLE"
    RETROACTIVE_VISIT = "RETROACTIVE_VISIT"
    POSSIBLE_DUPLICATE_VISIT = "POSSIBLE_DUPLICATE_VISIT"
    CONFLICTING_READS = "CONFLICTING_READS"
    UNMATCHED_BAY_EVENT = "UNMATCHED_BAY_EVENT"
    BAY_CONFLICT = "BAY_CONFLICT"  # vehicle reported entering a bay that is already full
    PLATE_ONLY_READ = "PLATE_ONLY_READ"  # unconfirmed plate text with no vehicle evidence: no visit created


class ReviewStatus(StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"


class NotificationTemplate(StrEnum):
    CHECK_IN = "CHECK_IN"
    READY = "READY"
    RECEIPT = "RECEIPT"
    OPT_OUT_CONFIRM = "OPT_OUT_CONFIRM"
    DAILY_SUMMARY = "DAILY_SUMMARY"


class NotificationStatus(StrEnum):
    QUEUED = "QUEUED"
    SENDING = "SENDING"  # claimed and committed just before the provider call
    UNCERTAIN = "UNCERTAIN"  # provider call outcome unknown (crash / timeout); never auto-resent
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"  # dropped before send (visit cancelled, consent withdrawn)


NOTIFICATION_STATUS_RANK = {
    NotificationStatus.QUEUED: 0,
    NotificationStatus.SENDING: 0,
    NotificationStatus.UNCERTAIN: 0,
    NotificationStatus.SENT: 1,
    NotificationStatus.DELIVERED: 2,
    NotificationStatus.READ: 3,
}


class ConsentPurpose(StrEnum):
    WHATSAPP_SERVICE = "WHATSAPP_SERVICE"
    MARKETING = "MARKETING"


class ConsentAction(StrEnum):
    GRANT = "GRANT"
    WITHDRAW = "WITHDRAW"


class ConsentMethod(StrEnum):
    COUNTER_VERBAL = "COUNTER_VERBAL"
    COUNTER_WRITTEN = "COUNTER_WRITTEN"
    WHATSAPP_STOP = "WHATSAPP_STOP"
    WHATSAPP_START = "WHATSAPP_START"
    ANONYMISATION = "ANONYMISATION"


class PaymentMode(StrEnum):
    CASH = "CASH"
    UPI = "UPI"
    CARD = "CARD"


class BillStatus(StrEnum):
    UNPAID = "UNPAID"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class BillLineKind(StrEnum):
    BASE = "BASE"  # from price list
    EXTRA = "EXTRA"  # additional charge
    ADJUSTMENT = "ADJUSTMENT"  # discount (negative) or correction


class AlertKind(StrEnum):
    SOURCE_DOWN = "SOURCE_DOWN"
    OVERSTAY = "OVERSTAY"
    NOTIFICATION_FAILED = "NOTIFICATION_FAILED"
    JOB_FAILED = "JOB_FAILED"


class AlertStatus(StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
