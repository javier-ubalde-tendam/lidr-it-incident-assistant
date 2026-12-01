from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import Response
from sqlalchemy import Engine, create_engine, delete, select, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.api import app as api_app
from incident_assistant.api.app import health_status
from incident_assistant.db import Base
from incident_assistant.db.migrations import alembic_config, head_revision
from incident_assistant.db.models import (
    IndexChunk,
    IndexDocument,
    IngestionJob,
    IngestionJobIssue,
    TicketJournalEntry,
    TicketResolution,
    TicketResolutionVersion,
)
from tests.conftest import DatabaseFactory
from tests.support.builders import (
    seed_confirmed_resolution,
    seed_imported_resolution,
    seed_ticket,
)

HASH = "a" * 64
EMBEDDING = [0.0] * 1535 + [1.0]
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

MODEL_TABLES = {table.name for table in Base.metadata.sorted_tables}


def constraint_of(error: IntegrityError) -> str | None:
    diagnostics = getattr(error.orig, "diag", None)
    return getattr(diagnostics, "constraint_name", None)


def assert_violates(session: Session, constraint: str, action: Callable[[], Any]) -> None:
    """Ejecuta `action` en un SAVEPOINT y comprueba que la BD lo rechaza con esa restricción."""
    with pytest.raises(IntegrityError) as excinfo, session.begin_nested():
        action()
        session.flush()
    assert constraint_of(excinfo.value) == constraint


def schema_description(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    queries = {
        "tables": "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1",
        "columns": (
            "SELECT table_name, column_name, data_type, is_nullable, column_default, "
            "identity_generation FROM information_schema.columns "
            "WHERE table_schema = 'public' ORDER BY 1, ordinal_position"
        ),
        "constraints": (
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
        ),
        "indexes": (
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1"
        ),
    }
    with engine.connect() as connection:
        return {
            name: [tuple(row) for row in connection.execute(text(sql))]
            for name, sql in queries.items()
        }


def table_names(engine: Engine) -> set[str]:
    return {row[0] for row in schema_description(engine)["tables"]}


# --- Migraciones: aplicación, idempotencia, downgrade, extensión ---------------------------


@pytest.mark.req("MVP-03", "FR-006")
def test_upgrade_head_is_idempotent(database_factory: DatabaseFactory) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)

    command.upgrade(config, "head")
    first = schema_description(engine)
    command.upgrade(config, "head")
    second = schema_description(engine)

    assert MODEL_TABLES | {"alembic_version"} == table_names(engine)
    assert first == second
    with engine.connect() as connection:
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).all()
    assert [row[0] for row in versions] == [head_revision()]
    engine.dispose()


@pytest.mark.req("MVP-03")
def test_downgrade_removes_the_schema_and_upgrade_restores_it(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)

    command.upgrade(config, "head")
    expected = schema_description(engine)
    command.downgrade(config, "base")

    assert table_names(engine) == {"alembic_version"}
    with engine.connect() as connection:
        extensions = connection.execute(text("SELECT extname FROM pg_extension")).scalars().all()
    assert "vector" not in extensions

    command.upgrade(config, "head")
    assert schema_description(engine) == expected
    engine.dispose()


@pytest.mark.req("MVP-03", "MVP-04")
def test_pgvector_extension_is_available_and_stores_vectors(
    db_engine: Engine, db_session: Session
) -> None:
    with db_engine.connect() as connection:
        version = connection.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one()
    assert version

    ticket = seed_ticket(db_session)
    document = IndexDocument(
        ticket_id=ticket.id, unit_type="description", status="indexed", chunk_count=2
    )
    db_session.add(document)
    db_session.flush()
    near, far = [0.0] * 1535 + [1.0], [1.0] + [0.0] * 1535
    for number, vector in enumerate((far, near)):
        db_session.add(
            IndexChunk(
                document_id=document.id,
                ticket_id=ticket.id,
                unit_type="description",
                chunk_no=number,
                content=f"chunk {number}",
                content_hash=HASH,
                embedding=vector,
                embedding_model="test:model@1536",
            )
        )
    db_session.flush()

    nearest = db_session.scalars(
        select(IndexChunk).order_by(IndexChunk.embedding.cosine_distance(EMBEDDING)).limit(1)
    ).one()

    assert nearest.chunk_no == 1
    assert len(nearest.embedding) == 1536


@pytest.mark.req("MVP-04", "FR-025")
def test_embedding_dimension_is_enforced_by_the_database(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    document = IndexDocument(ticket_id=ticket.id, unit_type="summary", status="pending")
    db_session.add(document)
    db_session.flush()

    with pytest.raises(DataError), db_session.begin_nested():
        db_session.execute(
            text(
                "INSERT INTO index_chunks (document_id, ticket_id, unit_type, chunk_no, content, "
                "content_hash, embedding, embedding_model) VALUES (:doc, :ticket, 'summary', 0, "
                "'x', :hash, '[0.1,0.1,0.1]', 'test:model@3')"
            ),
            {"doc": document.id, "ticket": ticket.id, "hash": HASH},
        )


@pytest.mark.req("MVP-03")
def test_orm_models_match_the_migration(db_engine: Engine) -> None:
    with db_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)

    assert differences == []


# --- Restricciones de integridad -----------------------------------------------------------


@pytest.mark.req("FR-006")
def test_ticket_source_key_is_unique(db_session: Session) -> None:
    seed_ticket(db_session, "INC1", source_system="sn-a")
    seed_ticket(db_session, "INC1", source_system="sn-b")  # otro sistema: permitido

    assert_violates(
        db_session,
        "uq_tickets_source_system_external_id",
        lambda: seed_ticket(db_session, "INC1", source_system="sn-a"),
    )


@pytest.mark.req("FR-006", "FR-016")
@pytest.mark.parametrize("description", ["", "   "])
def test_ticket_description_cannot_be_blank(db_session: Session, description: str) -> None:
    assert_violates(
        db_session,
        "ck_tickets_description_not_blank",
        lambda: seed_ticket(db_session, description=description),
    )


@pytest.mark.req("FR-016")
def test_ticket_status_must_be_a_normalized_status(db_session: Session) -> None:
    assert_violates(
        db_session, "ck_tickets_status_valid", lambda: seed_ticket(db_session, status="reopened")
    )


@pytest.mark.req("FR-012")
def test_journal_identity_is_unique_per_ticket(db_session: Session) -> None:
    ticket = seed_ticket(db_session)

    def entry(
        external_id: str | None, content_hash: str = HASH, **fields: Any
    ) -> TicketJournalEntry:
        return TicketJournalEntry(
            ticket_id=ticket.id,
            external_id=external_id,
            entry_at=NOW,
            content="texto",
            content_hash=content_hash,
            **fields,
        )

    db_session.add_all([entry("J-1"), entry(None)])
    db_session.flush()

    assert_violates(
        db_session,
        "uq_ticket_journal_entries_external_id",
        lambda: db_session.add(entry("J-1", content_hash="b" * 64)),
    )
    assert_violates(
        db_session,
        "uq_ticket_journal_entries_entry_at_content_hash",
        lambda: db_session.add(entry(None)),
    )
    assert_violates(
        db_session,
        "ck_ticket_journal_entries_entry_type_valid",
        lambda: db_session.add(entry("J-2", entry_type="internal")),
    )


@pytest.mark.req("FR-014", "FR-023")
def test_imported_resolution_cannot_be_marked_as_technician_confirmed(
    db_session: Session,
) -> None:
    ticket = seed_ticket(db_session)
    constraint = "ck_ticket_resolutions_provenance_validation_consistent"

    def resolution(**fields: Any) -> TicketResolution:
        values: dict[str, Any] = {
            "ticket_id": ticket.id,
            "provenance": "imported",
            "validation_status": "not_validated_by_technician",
            "source_system": ticket.source_system,
            "external_id": "RES-1",
        }
        return TicketResolution(**(values | fields))

    assert_violates(
        db_session,
        constraint,
        lambda: db_session.add(resolution(validation_status="technician_confirmed")),
    )
    assert_violates(
        db_session,
        constraint,
        lambda: db_session.add(
            resolution(confirmed_by_user_id=7, confirmed_at=NOW),
        ),
    )
    assert_violates(db_session, constraint, lambda: db_session.add(resolution(source_system=None)))
    assert_violates(db_session, constraint, lambda: db_session.add(resolution(external_id=None)))
    assert_violates(
        db_session,
        constraint,
        lambda: db_session.add(
            resolution(
                provenance="technician_confirmed", validation_status="not_validated_by_technician"
            )
        ),
    )
    assert_violates(
        db_session,
        constraint,
        lambda: db_session.add(
            TicketResolution(
                ticket_id=ticket.id,
                provenance="technician_confirmed",
                validation_status="technician_confirmed",
            )
        ),
    )
    assert_violates(
        db_session,
        constraint,
        lambda: db_session.add(resolution(provenance="verified")),
    )


@pytest.mark.req("FR-014", "FR-023")
def test_valid_imported_and_confirmed_resolutions_coexist(db_session: Session) -> None:
    ticket = seed_ticket(db_session)

    imported = seed_imported_resolution(db_session, ticket)
    confirmed = seed_confirmed_resolution(db_session, ticket)

    assert imported.provenance == "imported"
    assert imported.validation_status == "not_validated_by_technician"
    assert confirmed.provenance == "technician_confirmed"
    assert confirmed.validation_status == "technician_confirmed"


@pytest.mark.req("FR-014a")
def test_imported_resolution_identity_is_unique_per_ticket_and_source(
    db_session: Session,
) -> None:
    ticket = seed_ticket(db_session)
    seed_imported_resolution(db_session, ticket, external_id="RES-1")
    seed_imported_resolution(db_session, ticket, external_id=None, source_ordinal=1)

    assert_violates(
        db_session,
        "uq_ticket_resolutions_imported_external_id",
        lambda: seed_imported_resolution(db_session, ticket, external_id="RES-1"),
    )
    assert_violates(
        db_session,
        "uq_ticket_resolutions_imported_source_ordinal",
        lambda: seed_imported_resolution(db_session, ticket, external_id=None, source_ordinal=1),
    )


@pytest.mark.req("FR-014b")
def test_only_one_current_version_per_resolution(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    resolution = seed_imported_resolution(db_session, ticket)

    def version(number: int, **fields: Any) -> TicketResolutionVersion:
        values: dict[str, Any] = {
            "resolution_id": resolution.id,
            "version_no": number,
            "solution_text": "otra solución",
            "content_hash": HASH,
            "is_current": True,
        }
        return TicketResolutionVersion(**(values | fields))

    assert_violates(
        db_session,
        "uq_ticket_resolution_versions_current",
        lambda: db_session.add(version(2)),
    )
    assert_violates(
        db_session,
        "uq_ticket_resolution_versions_version_no",
        lambda: db_session.add(version(1, is_current=False, superseded_at=NOW)),
    )
    assert_violates(
        db_session,
        "ck_ticket_resolution_versions_current_superseded_consistent",
        lambda: db_session.add(version(2, is_current=False)),
    )
    assert_violates(
        db_session,
        "ck_ticket_resolution_versions_current_superseded_consistent",
        lambda: db_session.add(version(2, is_current=True, superseded_at=NOW)),
    )

    db_session.add(version(2, is_current=False, superseded_at=NOW))
    db_session.flush()


@pytest.mark.req("MVP-04", "FR-025")
def test_only_description_and_summary_can_be_indexed(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    document = IndexDocument(ticket_id=ticket.id, unit_type="description", status="pending")
    db_session.add(document)
    db_session.add(IndexDocument(ticket_id=ticket.id, unit_type="summary", status="empty"))
    db_session.flush()

    for forbidden in ("solution", "diagnosis", "notes", "history", "title"):
        assert_violates(
            db_session,
            "ck_index_documents_unit_type_valid",
            lambda unit=forbidden: db_session.add(
                IndexDocument(ticket_id=ticket.id, unit_type=unit, status="pending")
            ),
        )
        assert_violates(
            db_session,
            "ck_index_chunks_unit_type_valid",
            lambda unit=forbidden: db_session.add(
                IndexChunk(
                    document_id=document.id,
                    ticket_id=ticket.id,
                    unit_type=unit,
                    chunk_no=0,
                    content="x",
                    content_hash=HASH,
                    embedding=EMBEDDING,
                    embedding_model="test:model@1536",
                )
            ),
        )


@pytest.mark.req("FR-025")
def test_index_document_is_unique_per_ticket_and_unit_and_status_is_closed(
    db_session: Session,
) -> None:
    ticket = seed_ticket(db_session)
    db_session.add(IndexDocument(ticket_id=ticket.id, unit_type="description", status="pending"))
    db_session.flush()

    assert_violates(
        db_session,
        "uq_index_documents_ticket_id_unit_type",
        lambda: db_session.add(
            IndexDocument(ticket_id=ticket.id, unit_type="description", status="indexed")
        ),
    )
    assert_violates(
        db_session,
        "ck_index_documents_status_valid",
        lambda: db_session.add(
            IndexDocument(ticket_id=ticket.id, unit_type="summary", status="stale")
        ),
    )


@pytest.mark.req("FR-010")
def test_original_data_uses_restrict_foreign_keys(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    db_session.add(
        TicketJournalEntry(
            ticket_id=ticket.id, entry_at=NOW, content="texto", content_hash=HASH, external_id="J-1"
        )
    )
    resolution = seed_imported_resolution(db_session, ticket)
    db_session.flush()

    assert_violates(
        db_session,
        "fk_ticket_journal_entries_ticket_id",
        lambda: db_session.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": ticket.id}),
    )
    db_session.execute(delete(TicketJournalEntry))
    assert_violates(
        db_session,
        "fk_ticket_resolutions_ticket_id",
        lambda: db_session.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": ticket.id}),
    )
    assert_violates(
        db_session,
        "fk_ticket_resolution_versions_resolution_id",
        lambda: db_session.execute(
            text("DELETE FROM ticket_resolutions WHERE id = :id"), {"id": resolution.id}
        ),
    )


@pytest.mark.req("FR-010", "FR-025")
def test_only_derived_index_data_is_deleted_with_its_ticket(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    document = IndexDocument(ticket_id=ticket.id, unit_type="description", status="indexed")
    db_session.add(document)
    db_session.flush()
    db_session.add(
        IndexChunk(
            document_id=document.id,
            ticket_id=ticket.id,
            unit_type="description",
            chunk_no=0,
            content="x",
            content_hash=HASH,
            embedding=EMBEDDING,
            embedding_model="test:model@1536",
        )
    )
    db_session.flush()

    db_session.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": ticket.id})

    assert db_session.scalar(text("SELECT count(*) FROM index_documents")) == 0
    assert db_session.scalar(text("SELECT count(*) FROM index_chunks")) == 0


@pytest.mark.req("FR-040")
def test_job_status_and_issue_catalogs_are_enforced(db_session: Session) -> None:
    assert_violates(
        db_session,
        "ck_ingestion_jobs_status_valid",
        lambda: db_session.add(IngestionJob(status="paused", app_version="0.1.0")),
    )
    job = IngestionJob(status="running", app_version="0.1.0")
    db_session.add(job)
    db_session.flush()

    def issue(**fields: Any) -> IngestionJobIssue:
        values: dict[str, Any] = {
            "job_id": job.id,
            "severity": "error",
            "code": "invalid_status",
            "entity": "ticket",
            "message": "Estado no reconocido",
        }
        return IngestionJobIssue(**(values | fields))

    assert_violates(
        db_session,
        "ck_ingestion_job_issues_severity_valid",
        lambda: db_session.add(issue(severity="info")),
    )
    assert_violates(
        db_session,
        "ck_ingestion_job_issues_entity_valid",
        lambda: db_session.add(issue(entity="x")),
    )
    assert_violates(
        db_session,
        "ck_ingestion_job_issues_file_role_valid",
        lambda: db_session.add(issue(file_role="other")),
    )

    db_session.add(issue(file_role="tickets", position=3))
    db_session.flush()
    db_session.execute(text("DELETE FROM ingestion_jobs WHERE id = :id"), {"id": job.id})

    assert db_session.scalar(text("SELECT count(*) FROM ingestion_job_issues")) == 0


@pytest.mark.req("FR-040", "FR-006")
def test_job_id_defaults_and_foreign_keys_to_jobs(db_session: Session) -> None:
    job = IngestionJob(status="completed", app_version="0.1.0")
    db_session.add(job)
    db_session.flush()
    ticket = seed_ticket(db_session, created_by_job_id=job.id, updated_by_job_id=job.id)

    assert ticket.created_by_job_id == job.id
    assert_violates(
        db_session,
        "fk_tickets_created_by_job_id",
        lambda: db_session.execute(
            text("DELETE FROM ingestion_jobs WHERE id = :id"), {"id": job.id}
        ),
    )


# --- health_status(engine) -------------------------------------------------------------------


@pytest.mark.req("FR-038", "MVP-03")
def test_health_status_with_migrated_database(db_engine: Engine, db_session: Session) -> None:
    seed_ticket(db_session, "INC-SECRET-ID")
    db_session.commit()

    report = health_status(db_engine)

    assert report.status == "ok"
    assert report.database == "ok"
    assert report.migration == "up_to_date"
    assert report.revision == report.head == head_revision()
    assert "INC-SECRET-ID" not in report.model_dump_json()


@pytest.mark.req("FR-038")
def test_health_status_with_database_without_migrations(database_factory: DatabaseFactory) -> None:
    engine = create_engine(database_factory())

    report = health_status(engine)

    assert (report.status, report.database, report.migration) == ("error", "ok", "not_migrated")
    assert report.revision is None
    engine.dispose()


@pytest.mark.req("FR-038")
def test_health_status_with_outdated_revision(database_factory: DatabaseFactory) -> None:
    engine = create_engine(database_factory())
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        )
        connection.execute(text("INSERT INTO alembic_version VALUES ('0000')"))

    report = health_status(engine)

    assert (report.status, report.migration, report.revision) == ("error", "outdated", "0000")
    engine.dispose()


@pytest.mark.req("FR-038")
def test_health_status_with_unreachable_database() -> None:
    engine = create_engine(
        "postgresql+psycopg://nobody:nopass@127.0.0.1:1/none", connect_args={"connect_timeout": 2}
    )

    report = health_status(engine)

    assert (report.status, report.database, report.migration) == ("error", "unavailable", "unknown")
    engine.dispose()


@pytest.mark.req("FR-038")
def test_health_endpoint_returns_503_unless_database_is_migrated(
    monkeypatch: pytest.MonkeyPatch, db_engine: Engine, database_factory: DatabaseFactory
) -> None:
    unmigrated = create_engine(database_factory())

    monkeypatch.setattr(api_app, "get_engine", lambda: db_engine)
    ok_response = Response()
    assert api_app.health(ok_response).status == "ok"
    assert ok_response.status_code == 200

    monkeypatch.setattr(api_app, "get_engine", lambda: unmigrated)
    error_response = Response()
    assert api_app.health(error_response).migration == "not_migrated"
    assert error_response.status_code == 503
    unmigrated.dispose()
