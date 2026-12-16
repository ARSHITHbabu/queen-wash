"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.base import Base
from app.models.billing import Bill, BillLine, BillSequence, PriceListEntry
from app.models.customers import ConsentRecord, Customer, Vehicle, VehicleOwnership
from app.models.notifications import InboundMessage, MessageTemplate, Notification, NotificationEvent
from app.models.org import AppSetting, AuditLog, Branch, SystemAlert, User, UserSession
from app.models.recognition import PlateRead, RecognitionEvent, ReviewItem
from app.models.sources import InputSource, MediaFile, ProcessingJob
from app.models.visits import Visit, VisitLocationEvent, VisitStatusEvent

__all__ = [
    "AppSetting",
    "AuditLog",
    "Base",
    "Bill",
    "BillLine",
    "BillSequence",
    "Branch",
    "ConsentRecord",
    "Customer",
    "InboundMessage",
    "InputSource",
    "MediaFile",
    "MessageTemplate",
    "Notification",
    "NotificationEvent",
    "PlateRead",
    "PriceListEntry",
    "ProcessingJob",
    "RecognitionEvent",
    "ReviewItem",
    "SystemAlert",
    "User",
    "UserSession",
    "Vehicle",
    "VehicleOwnership",
    "Visit",
    "VisitLocationEvent",
    "VisitStatusEvent",
]
