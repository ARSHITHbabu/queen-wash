"""First-run initialisation: branch, staff accounts, virtual sources, prices, templates."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.enums import Role, SourceKind, SourceRole, SourceStatus
from app.models import Branch, InputSource, PriceListEntry, User
from app.services.context import Actor
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)

# Development-only accounts (refused in production). Change or disable before go-live.
DEV_USERS = [
    ("Owner (dev)", "owner@queenwash.local", "OWNER", "Owner@2026"),
    ("Counter (dev)", "counter@queenwash.local", "COUNTER", "Counter@2026"),
    ("Bay tablet (dev)", "bay@queenwash.local", "BAY", "Bay@2026"),
]

# Logical detection points (blueprint camera plan). Virtual until real cameras are mapped.
DEFAULT_SOURCES = [
    ("CAM-1", "Entrance", SourceRole.ENTRY, 600),
    ("CAM-2", "Wash Bay 1 entrance", SourceRole.BAY1_ENTRY, 120),
    ("CAM-2B", "Bay 1 to Bay 2 transition", SourceRole.BAY1_TO_BAY2, 120),
    ("CAM-3", "Wash Bay 2 exit", SourceRole.BAY2_EXIT, 120),
    ("TEST", "Recognition test bench", SourceRole.DIAGNOSTIC, None),
]

# Illustrative prices only (blueprint mock-up) - the owner must set real prices (open question 5).
DEFAULT_PRICES_RUPEES = {"CAR": 400, "BIKE": 150, "LORRY": 900, "AUTO": 250, "BUS": 1200, "VAN": 500, "OTHER": 400}


def bootstrap(db: Session, *, with_dev_users: bool | None = None) -> Branch:
    s = get_settings()
    branch = db.scalar(select(Branch).order_by(Branch.id).limit(1))
    if branch is None:
        branch = Branch(name="Queen Wash", address="Kerala, India", timezone="Asia/Kolkata", bill_prefix="QW", opening_hours={"open": "07:00", "close": "20:00"})
        db.add(branch)
        db.flush()
        log.info("created branch %s", branch.id)
    if with_dev_users is None:
        with_dev_users = s.environment != "production"
    if with_dev_users and s.environment == "production":
        raise RuntimeError("Refusing to create development accounts in production")
    if with_dev_users and not db.scalar(select(User.id).limit(1)):
        for name, email, role, pw in DEV_USERS:
            db.add(User(branch_id=branch.id, name=name, email=email, role=role, password_hash=hash_password(pw), active=True))
        log.warning("created DEVELOPMENT accounts (see README) - not for production")
    for code, name, role, dedup in DEFAULT_SOURCES:
        if not db.scalar(select(InputSource.id).where(InputSource.branch_id == branch.id, InputSource.code == code)):
            db.add(
                InputSource(
                    branch_id=branch.id,
                    code=code,
                    name=name,
                    role=role,
                    kind=SourceKind.VIRTUAL,
                    status=SourceStatus.IDLE,
                    dedup_window_seconds=None,
                    notes="Virtual source: assign uploaded images/videos. Map to a physical camera after the site survey.",
                )
            )
    if not db.scalar(select(PriceListEntry.id).where(PriceListEntry.branch_id == branch.id).limit(1)):
        for vt, rupees in DEFAULT_PRICES_RUPEES.items():
            db.add(PriceListEntry(branch_id=branch.id, vehicle_type=vt, amount_paise=rupees * 100, note="initial illustrative price - confirm with owner"))
    NotificationService(db, Actor.system(branch.id)).ensure_default_templates()
    db.flush()
    return branch


def ensure_owner(db: Session, branch_id: int, name: str, email: str, password: str) -> User:
    u = db.scalar(select(User).where(User.email == email.lower()))
    if u:
        return u
    u = User(branch_id=branch_id, name=name, email=email.lower(), role=Role.OWNER, password_hash=hash_password(password), active=True)
    db.add(u)
    db.flush()
    return u
