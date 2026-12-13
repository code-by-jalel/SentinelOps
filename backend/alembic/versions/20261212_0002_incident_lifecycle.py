"""Add incident lifecycle timestamps, history, and open-service uniqueness.

Revision ID: 20261212_0002
Revises: 20261210_0001
Create Date: 2026-12-12
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261212_0002"
down_revision: Union[str, None] = "20261210_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OPEN_STATUS_SQL = "'ACTIVE', 'ACKNOWLEDGED', 'REOPENED'"


def upgrade() -> None:
    bind = op.get_bind()
    duplicates = bind.execute(
        sa.text(
            "SELECT service, COUNT(*) AS incident_count FROM incidents "
            "WHERE UPPER(status) IN ('ACTIVE', 'ACKNOWLEDGED', 'REOPENED') "
            "GROUP BY service HAVING COUNT(*) > 1"
        )
    ).all()
    if duplicates:
        services = ", ".join(str(row.service) for row in duplicates)
        raise RuntimeError(
            "Cannot enforce one open incident per service; resolve duplicate open "
            f"incidents before retrying the migration. Services: {services}"
        )

    op.add_column("incidents", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("incidents", sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("incidents", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("incidents", sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True))
    bind.execute(sa.text("UPDATE incidents SET status = UPPER(status), updated_at = started_at"))
    op.create_index("ix_incidents_status", "incidents", ["status"])
    op.create_index("ix_incidents_started_at", "incidents", ["started_at"])
    op.create_index("ix_events_incident_id_severity", "events", ["incident_id", "severity"])

    op.create_table(
        "incident_history",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("incident_id", sa.String(length=128), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["incidents.incident_id"], name="fk_incident_history_incident_id_incidents"
        ),
    )
    op.create_index("ix_incident_history_incident_id", "incident_history", ["incident_id"])
    op.create_index("ix_incident_history_changed_at", "incident_history", ["changed_at"])
    bind.execute(
        sa.text(
            "INSERT INTO incident_history "
            "(incident_id, previous_status, new_status, changed_at, reason, actor) "
            "SELECT incident_id, NULL, status, started_at, "
            "'Initial status recorded during lifecycle migration', 'migration' FROM incidents"
        )
    )
    op.create_index(
        "uq_incidents_open_service",
        "incidents",
        ["service"],
        unique=True,
        sqlite_where=sa.text(f"status IN ({OPEN_STATUS_SQL})"),
        postgresql_where=sa.text(f"status IN ({OPEN_STATUS_SQL})"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    non_active = bind.execute(
        sa.text("SELECT COUNT(*) FROM incidents WHERE status <> 'ACTIVE'")
    ).scalar_one()
    incident_count = bind.execute(sa.text("SELECT COUNT(*) FROM incidents")).scalar_one()
    history_count = bind.execute(sa.text("SELECT COUNT(*) FROM incident_history")).scalar_one()
    if non_active or history_count > incident_count:
        raise RuntimeError(
            "Refusing downgrade because lifecycle state or transition history would be lost. "
            "Keep this revision applied or follow a separately reviewed recovery plan."
        )

    op.drop_index("uq_incidents_open_service", table_name="incidents")
    op.drop_index("ix_events_incident_id_severity", table_name="events")
    op.drop_index("ix_incidents_started_at", table_name="incidents")
    op.drop_index("ix_incidents_status", table_name="incidents")
    op.drop_index("ix_incident_history_changed_at", table_name="incident_history")
    op.drop_index("ix_incident_history_incident_id", table_name="incident_history")
    op.drop_table("incident_history")
    bind.execute(sa.text("UPDATE incidents SET status = LOWER(status)"))
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_column("reopened_at")
        batch_op.drop_column("resolved_at")
        batch_op.drop_column("acknowledged_at")
        batch_op.drop_column("updated_at")
