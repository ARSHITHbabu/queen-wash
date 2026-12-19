"""vehicle category confirmation, per-bay timestamps, raw detector class

Additive only (no column dropped or renamed); existing rows are back-filled conservatively:

* vehicle_type_status: CONFIRMED when the visit is linked to a registered vehicle (staff chose its type)
  or was created by staff with a type; SUGGESTED when only the AI supplied a type; UNKNOWN otherwise.
* bay1_entered_at = wash_started_at (every pre-existing wash started in Bay 1 or was flagged otherwise);
  bay2_completed_at = wash_completed_at for visits that reached Bay 2.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

import app.core.db

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("visits", schema=None) as b:
        b.add_column(sa.Column("vehicle_type_status", sa.String(length=12), server_default="UNKNOWN", nullable=False))
        b.add_column(sa.Column("vehicle_type_source", sa.String(length=16), nullable=True))
        b.add_column(sa.Column("vehicle_type_confirmed_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("vehicle_type_confirmed_at", app.core.db.UTCDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("ai_vehicle_class", sa.String(length=24), nullable=True))
        b.add_column(sa.Column("ai_vehicle_type", sa.String(length=16), nullable=True))
        b.add_column(sa.Column("ai_vehicle_confidence", sa.Float(), nullable=True))
        b.add_column(sa.Column("bay1_entered_at", app.core.db.UTCDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("bay1_completed_at", app.core.db.UTCDateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("bay2_completed_at", app.core.db.UTCDateTime(timezone=True), nullable=True))
        b.create_foreign_key(op.f("fk_visits_vehicle_type_confirmed_by_users"), "users", ["vehicle_type_confirmed_by"], ["id"], ondelete="SET NULL")
    with op.batch_alter_table("recognition_events", schema=None) as b:
        b.add_column(sa.Column("vehicle_class", sa.String(length=24), nullable=True))

    op.execute("UPDATE visits SET vehicle_type_status = 'CONFIRMED', vehicle_type_source = 'VEHICLE_RECORD' WHERE vehicle_id IS NOT NULL AND vehicle_type IS NOT NULL")
    op.execute(
        "UPDATE visits SET vehicle_type_status = 'CONFIRMED', vehicle_type_source = 'STAFF' "
        "WHERE vehicle_type_status = 'UNKNOWN' AND vehicle_type IS NOT NULL AND created_via = 'STAFF'"
    )
    op.execute(
        "UPDATE visits SET vehicle_type_status = 'SUGGESTED', vehicle_type_source = 'AI', ai_vehicle_type = vehicle_type "
        "WHERE vehicle_type_status = 'UNKNOWN' AND vehicle_type IS NOT NULL"
    )
    op.execute("UPDATE visits SET bay1_entered_at = wash_started_at WHERE wash_started_at IS NOT NULL")
    op.execute("UPDATE visits SET bay2_completed_at = wash_completed_at WHERE bay2_entered_at IS NOT NULL AND wash_completed_at IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table("recognition_events", schema=None) as b:
        b.drop_column("vehicle_class")
    with op.batch_alter_table("visits", schema=None) as b:
        b.drop_constraint(op.f("fk_visits_vehicle_type_confirmed_by_users"), type_="foreignkey")
        for c in (
            "bay2_completed_at",
            "bay1_completed_at",
            "bay1_entered_at",
            "ai_vehicle_confidence",
            "ai_vehicle_type",
            "ai_vehicle_class",
            "vehicle_type_confirmed_at",
            "vehicle_type_confirmed_by",
            "vehicle_type_source",
            "vehicle_type_status",
        ):
            b.drop_column(c)
