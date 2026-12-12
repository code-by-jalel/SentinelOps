"""Preserve incident analysis report history.

Revision ID: 20261213_0003
Revises: 20261212_0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261213_0003"
down_revision: Union[str, None] = "20261212_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incident_analysis_reports",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("incident_id", sa.String(length=128), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["incidents.incident_id"],
            name="fk_incident_analysis_reports_incident_id_incidents",
        ),
    )
    op.create_index("ix_incident_analysis_reports_incident_id", "incident_analysis_reports", ["incident_id"])
    op.create_index("ix_incident_analysis_reports_created_at", "incident_analysis_reports", ["created_at"])
    op.create_index(
        "ix_incident_analysis_reports_incident_created",
        "incident_analysis_reports",
        ["incident_id", "created_at"],
    )
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO incident_analysis_reports (incident_id, report, created_at) "
        "SELECT incident_id, report, COALESCE(updated_at, started_at) "
        "FROM incidents WHERE report IS NOT NULL"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    multiple_reports = bind.execute(sa.text(
        "SELECT COUNT(*) FROM (SELECT incident_id FROM incident_analysis_reports "
        "GROUP BY incident_id HAVING COUNT(*) > 1) AS report_groups"
    )).scalar_one()
    unmirrored_reports = bind.execute(sa.text(
        "SELECT COUNT(*) FROM incident_analysis_reports history "
        "JOIN incidents ON incidents.incident_id = history.incident_id "
        "WHERE incidents.report IS NULL"
    )).scalar_one()
    if multiple_reports or unmirrored_reports:
        raise RuntimeError(
            "Refusing downgrade because analysis report history would be lost. "
            "Keep this revision applied or preserve report history before downgrading."
        )
    op.drop_index("ix_incident_analysis_reports_incident_created", table_name="incident_analysis_reports")
    op.drop_index("ix_incident_analysis_reports_created_at", table_name="incident_analysis_reports")
    op.drop_index("ix_incident_analysis_reports_incident_id", table_name="incident_analysis_reports")
    op.drop_table("incident_analysis_reports")
