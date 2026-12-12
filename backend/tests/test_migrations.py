from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

ALEMBIC_CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def run_migration(database_url: str, revision: str, *, downgrade: bool = False) -> None:
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    if downgrade:
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


def test_fresh_database_migrates_and_persists_records(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_migration(database_url, "head")
    from app.models.records import EventRecord, IncidentAnalysisReportRecord, IncidentRecord

    command.check(Config(str(ALEMBIC_CONFIG)))
    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert {"alembic_version", "events", "incidents", "incident_history", "incident_analysis_reports"}.issubset(
        set(inspector.get_table_names())
    )
    assert {index["name"] for index in inspector.get_indexes("events")} == {
        "ix_events_event_id", "ix_events_service", "ix_events_severity", "ix_events_timestamp",
        "ix_events_incident_id_severity",
    }
    assert {index["name"] for index in inspector.get_indexes("incidents")} == {
        "ix_incidents_incident_id", "ix_incidents_service", "ix_incidents_status",
        "ix_incidents_started_at", "uq_incidents_open_service"
    }
    foreign_key = inspector.get_foreign_keys("events")[0]
    assert foreign_key["referred_table"] == "incidents"
    assert foreign_key["constrained_columns"] == ["incident_id"]
    assert foreign_key["referred_columns"] == ["incident_id"]
    assert {"updated_at", "acknowledged_at", "resolved_at", "reopened_at"}.issubset(
        {column["name"] for column in inspector.get_columns("incidents")}
    )
    assert {"incident_id", "report", "created_at"}.issubset(
        {column["name"] for column in inspector.get_columns("incident_analysis_reports")}
    )

    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as session:
        incident = IncidentRecord(
            incident_id="INC-MIGRATION-001",
            service="payment-service",
            started_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        )
        session.add(incident)
        session.flush()
        session.add(EventRecord(
            event_id="EVT-MIGRATION-001",
            service="payment-service",
            timestamp=datetime(2026, 12, 10, tzinfo=timezone.utc),
            severity="HIGH",
            payload={"event_id": "EVT-MIGRATION-001"},
            incident_id=incident.incident_id,
        ))
        session.commit()

    engine.dispose()
    reopened_engine = create_engine(database_url)
    reopened_sessions = sessionmaker(bind=reopened_engine)
    with reopened_sessions() as session:
        event = session.scalar(select(EventRecord).where(EventRecord.event_id == "EVT-MIGRATION-001"))
        incident = session.scalar(select(IncidentRecord).where(IncidentRecord.incident_id == "INC-MIGRATION-001"))
        assert event.payload == {"event_id": "EVT-MIGRATION-001"}
        assert event.incident_id == incident.incident_id
    reopened_engine.dispose()


def test_downgrade_preserves_existing_event_and_incident_rows(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'downgrade.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_migration(database_url, "head")
    from app.models.records import EventRecord, IncidentAnalysisReportRecord, IncidentHistoryRecord, IncidentRecord

    engine = create_engine(database_url)
    sessions = sessionmaker(bind=engine)
    with sessions() as session:
        incident = IncidentRecord(
            incident_id="INC-DOWNGRADE-001",
            service="payment-service",
            started_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
            updated_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
            report={"summary": "one report"},
        )
        session.add(incident)
        session.flush()
        session.add(EventRecord(
            event_id="EVT-DOWNGRADE-001",
            service="payment-service",
            timestamp=datetime(2026, 12, 10, tzinfo=timezone.utc),
            severity="HIGH",
            payload={"event_id": "EVT-DOWNGRADE-001"},
            incident_id=incident.incident_id,
        ))
        session.add(IncidentHistoryRecord(
            incident_id=incident.incident_id,
            previous_status=None,
            new_status="ACTIVE",
            changed_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
            reason="created",
            actor="system",
        ))
        session.add(IncidentAnalysisReportRecord(
            incident_id=incident.incident_id,
            report={"summary": "one report"},
            created_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        ))
        session.commit()
    engine.dispose()

    run_migration(database_url, "20261210_0001", downgrade=True)
    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert {"events", "incidents"}.issubset(set(inspector.get_table_names()))
    assert "incident_history" not in inspector.get_table_names()
    assert {column["name"] for column in inspector.get_columns("incidents")} == {
        "id", "incident_id", "service", "status", "started_at", "report"
    }
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT status FROM incidents WHERE incident_id = :incident_id"),
            {"incident_id": "INC-DOWNGRADE-001"},
        ).scalar_one() == "active"
        assert connection.execute(text("SELECT COUNT(*) FROM events")).scalar_one() == 1
    engine.dispose()


def test_upgrade_preserves_legacy_records_and_seeds_history(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_migration(database_url, "20261210_0001")
    from app.models.records import EventRecord, IncidentAnalysisReportRecord, IncidentHistoryRecord, IncidentRecord

    engine = create_engine(database_url)
    sessions = sessionmaker(bind=engine)
    with sessions() as session:
        session.execute(
            text(
                "INSERT INTO incidents (incident_id, service, status, started_at, report) "
                "VALUES (:incident_id, :service, :status, :started_at, :report)"
            ),
            {
                "incident_id": "INC-LEGACY-001",
                "service": "legacy-service",
                "status": "active",
                "started_at": "2026-12-11 00:00:00.000000",
                "report": '{"summary":"legacy report"}',
            },
        )
        session.add(EventRecord(
            event_id="EVT-LEGACY-001",
            service="legacy-service",
            timestamp=datetime(2026, 12, 11, tzinfo=timezone.utc),
            severity="HIGH",
            payload={"event_id": "EVT-LEGACY-001"},
            incident_id="INC-LEGACY-001",
        ))
        session.commit()
    engine.dispose()

    run_migration(database_url, "head")
    engine = create_engine(database_url)
    sessions = sessionmaker(bind=engine)
    with sessions() as session:
        incident = session.scalar(select(IncidentRecord).where(IncidentRecord.incident_id == "INC-LEGACY-001"))
        event = session.scalar(select(EventRecord).where(EventRecord.event_id == "EVT-LEGACY-001"))
        history = session.scalar(
            select(IncidentHistoryRecord).where(IncidentHistoryRecord.incident_id == incident.incident_id)
        )
        assert incident.status == "ACTIVE"
        assert incident.updated_at == incident.started_at
        assert incident.report == {"summary": "legacy report"}
        assert event.incident_id == incident.incident_id
        assert history.new_status == "ACTIVE"
        report = session.scalar(
            select(IncidentAnalysisReportRecord).where(
                IncidentAnalysisReportRecord.incident_id == incident.incident_id
            )
        )
        assert report.report == {"summary": "legacy report"}
    engine.dispose()


def test_migration_refuses_duplicate_open_incidents_without_changing_schema(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'duplicate-open.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_migration(database_url, "20261210_0001")

    engine = create_engine(database_url)
    with engine.begin() as connection:
        for incident_id in ("INC-DUPLICATE-OPEN-001", "INC-DUPLICATE-OPEN-002"):
            connection.execute(
                text(
                    "INSERT INTO incidents (incident_id, service, status, started_at) "
                    "VALUES (:incident_id, 'duplicate-service', 'active', '2026-12-11 00:00:00.000000')"
                ),
                {"incident_id": incident_id},
            )
    engine.dispose()

    with pytest.raises(RuntimeError, match="duplicate open incidents"):
        run_migration(database_url, "head")

    engine = create_engine(database_url)
    inspector = inspect(engine)
    assert "updated_at" not in {column["name"] for column in inspector.get_columns("incidents")}
    assert "incident_history" not in inspector.get_table_names()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM incidents")).scalar_one() == 2
        assert connection.execute(text("SELECT COUNT(*) FROM incidents WHERE status = 'active'")).scalar_one() == 2
    engine.dispose()


def test_session_context_rolls_back_uncommitted_work(tmp_path, monkeypatch):
    database_url = f"sqlite:///{(tmp_path / 'session.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_migration(database_url, "head")
    from app.models.records import IncidentRecord

    engine = create_engine(database_url)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with pytest.raises(RuntimeError, match="abort transaction"):
        with sessions() as session:
            session.add(IncidentRecord(
                incident_id="INC-ROLLBACK-001",
                service="payment-service",
                started_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
            ))
            session.flush()
            raise RuntimeError("abort transaction")

    with sessions() as session:
        assert session.scalar(
            select(IncidentRecord).where(IncidentRecord.incident_id == "INC-ROLLBACK-001")
        ) is None
    engine.dispose()
