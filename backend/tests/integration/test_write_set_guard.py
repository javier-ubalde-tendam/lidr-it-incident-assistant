"""La importación solo escribe en las tablas autorizadas (data-model.md §5; FR-022; ✅ P-07)."""

from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies, build_ingestion_service
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.ingestion.validation import ValidatedHistoryEntry
from tests.support.builders import (
    build_history_entry,
    build_resolution,
    build_ticket,
    insert_decision,
    seed_confirmed_resolution,
    synthetic_decisions_table,
)
from tests.support.importing import import_json, scalar, write_json_batch
from tests.support.write_guard import (
    ALLOWED_WRITE_TABLES,
    WriteSetGuard,
    WriteSetViolation,
    write_set_guard,
)

IMPORT_TABLES = {
    "tickets",
    "ticket_journal_entries",
    "ticket_resolutions",
    "ticket_resolution_versions",
    "ingestion_jobs",
    "ingestion_job_issues",
}
FORBIDDEN_STATEMENTS = (
    "UPDATE synthetic_decisions SET decision = 'x'",
    "INSERT INTO users (name) VALUES ('x')",
    "DELETE FROM tickets WHERE id = 1",
    'DELETE FROM "ticket_resolutions"',
    "TRUNCATE ticket_resolution_versions",
    "DROP TABLE tickets",
    "INSERT INTO ticket_resolutions (provenance) VALUES ('technician_confirmed')",
)


class FailingJournal(JournalRepository):
    def insert(
        self, session: Session, ticket_id: int, entry: ValidatedHistoryEntry, job_id: UUID
    ) -> None:
        raise DataError("INSERT ...", {}, Exception("fallo inyectado"))


def csv_request(directory: Path) -> ImportRequest:
    return ImportRequest(
        tickets_file=directory / "tickets.csv",
        history_file=directory / "history.csv",
        resolutions_file=directory / "resolutions.csv",
    )


@pytest.mark.req("FR-022", "IMP-06")
def test_the_guard_flags_every_write_outside_the_authorized_set() -> None:
    guard = WriteSetGuard(strict=False)

    for statement in FORBIDDEN_STATEMENTS:
        guard.inspect(statement, {})

    assert len(guard.violations) == len(FORBIDDEN_STATEMENTS)


@pytest.mark.req("FR-022", "IMP-06")
def test_the_guard_listens_to_the_real_engine_and_blocks_a_forbidden_write(
    deps: AppDependencies, db_engine: Engine
) -> None:
    with (
        synthetic_decisions_table(db_engine),
        write_set_guard(deps.engine),
        pytest.raises(WriteSetViolation),
        deps.engine.begin() as connection,
    ):
        connection.execute(text("UPDATE synthetic_decisions SET decision = 'x'"))


@pytest.mark.req("FR-022", "IMP-06", "SC-007")
def test_importing_batches_only_writes_to_the_authorized_tables(
    deps: AppDependencies, samples_dir: Path
) -> None:
    initial = ImportRequest(
        tickets_file=samples_dir / "tickets-initial.csv",
        history_file=samples_dir / "history-initial.csv",
        resolutions_file=samples_dir / "resolutions-initial.csv",
    )
    mixed = ImportRequest(
        tickets_file=samples_dir / "tickets-mixed-invalid.csv", source_system="demo"
    )

    with write_set_guard(deps.engine) as guard:
        assert deps.ingestion_service.run(initial).exit_code == 0
        assert deps.ingestion_service.run(csv_request(samples_dir / "incremental")).exit_code == 0
        assert deps.ingestion_service.run(mixed).exit_code == 3
        assert deps.ingestion_service.run(initial).exit_code == 0

    assert guard.violations == []
    assert IMPORT_TABLES <= guard.written_tables <= ALLOWED_WRITE_TABLES


@pytest.mark.req("FR-022", "FR-014b", "IMP-06", "KB-03")
def test_reimporting_over_confirmed_resolutions_and_human_decisions_writes_nowhere_else(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    ticket = build_ticket(
        "INC1",
        history=[build_history_entry("J-1")],
        resolutions=[build_resolution("RES-1", solution="v1")],
    )
    import_json(deps, tmp_path, [ticket])
    changed = ticket | {
        "description": "Cambiada",
        "status": "Closed",
        "history": [build_history_entry("J-1", content="Editada"), build_history_entry("J-2")],
        "resolutions": [build_resolution("RES-1", solution="v2")],
    }

    with synthetic_decisions_table(db_engine):
        with Session(db_engine) as session:
            stored = session.query(Ticket).filter_by(external_id="INC1").one()
            seed_confirmed_resolution(session, stored)
            insert_decision(session, stored.id)
            session.commit()

        with write_set_guard(deps.engine) as guard:
            report = import_json(deps, tmp_path, [changed])

        assert report.exit_code == 0
        assert report.counts.resolutions.new_versions == 1
        assert guard.violations == []
        assert "synthetic_decisions" not in guard.written_tables
        assert scalar(db_engine, "SELECT count(*) FROM synthetic_decisions") == 1


@pytest.mark.req("FR-022", "FR-018")
def test_a_failing_ticket_does_not_widen_the_write_set(
    deps: AppDependencies, tmp_path: Path
) -> None:
    service = build_ingestion_service(deps.settings, deps.session_factory, journal=FailingJournal())
    batch = [build_ticket("A", history=[build_history_entry("J-A")]), build_ticket("B")]
    request = ImportRequest(tickets_file=write_json_batch(tmp_path, batch))

    with write_set_guard(deps.engine) as guard:
        report = service.run(request)

    assert (report.exit_code, report.counts.tickets.rejected) == (3, 1)
    assert guard.violations == []
