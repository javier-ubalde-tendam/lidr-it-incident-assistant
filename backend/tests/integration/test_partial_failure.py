from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import (
    AppDependencies,
    build_dependencies,
    build_ingestion_service,
)
from incident_assistant.config import Settings
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.ingestion.validation import ValidatedHistoryEntry
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.importing import counts_of, issue_signature, rows, scalar, write_json_batch

POISON = "CONTENIDO-QUE-FALLA-AL-PERSISTIR"


class FailingJournal(JournalRepository):
    """Falla al insertar la entrada «venenosa» con el ticket ya escrito en su transacción."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def insert(
        self, session: Session, ticket_id: int, entry: ValidatedHistoryEntry, job_id: UUID
    ) -> None:
        if entry.content == POISON:
            raise self._error
        super().insert(session, ticket_id, entry, job_id)


def failing_service(deps: AppDependencies, error: Exception) -> Any:
    return build_ingestion_service(
        deps.settings, deps.session_factory, journal=FailingJournal(error)
    )


def batch(tmp_path: Path, tickets: list[dict[str, Any]]) -> ImportRequest:
    return ImportRequest(tickets_file=write_json_batch(tmp_path, tickets))


def poisoned(external_id: str) -> dict[str, Any]:
    return build_ticket(
        external_id,
        history=[build_history_entry("J-OK"), build_history_entry("J-POISON", content=POISON)],
        resolutions=[build_resolution("R-1")],
    )


def table_count(engine: Engine, table: str) -> int:
    return int(scalar(engine, f"SELECT count(*) FROM {table}"))


@pytest.mark.req("FR-017", "FR-018", "002:US6-AS3")
def test_a_failing_ticket_is_rejected_without_partial_writes_and_the_rest_continues(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    service = failing_service(deps, DataError("INSERT ...", {}, Exception("fallo inyectado")))
    tickets = [
        build_ticket(
            "A", history=[build_history_entry("J-A")], resolutions=[build_resolution("R-A")]
        ),
        poisoned("B"),
        build_ticket("C", history=[build_history_entry("J-C")]),
    ]

    report = service.run(batch(tmp_path, tickets))

    assert report.status == "completed_with_errors"
    assert report.exit_code == 3
    assert counts_of(report) == {
        "tickets": (2, 0, 0, 1),
        "history": (2, 0, 0, 2),
        "resolutions": (1, 0, 0, 1),
    }
    assert issue_signature(report) == [("persistence_error", "ticket", 2, "demo:B", None)]
    stored = rows(db_engine, "SELECT external_id FROM tickets ORDER BY id")
    assert [t["external_id"] for t in stored] == ["A", "C"]
    # El ticket B se escribió dentro de su transacción antes del fallo: no debe quedar nada.
    assert table_count(db_engine, "ticket_journal_entries") == 2
    assert table_count(db_engine, "ticket_resolutions") == 1
    [job] = rows(db_engine, "SELECT * FROM ingestion_jobs")
    assert (job["id"], job["status"]) == (report.job_id, "completed_with_errors")
    [issue] = rows(db_engine, "SELECT * FROM ingestion_job_issues")
    assert (issue["code"], issue["position"], issue["source_key"]) == (
        "persistence_error",
        2,
        "demo:B",
    )


@pytest.mark.req("FR-018")
def test_a_failing_update_leaves_the_stored_ticket_exactly_as_it_was(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    deps.ingestion_service.run(batch(tmp_path, [build_ticket("B", description="Original")]))
    before = rows(db_engine, "SELECT * FROM tickets")
    service = failing_service(deps, DataError("INSERT ...", {}, Exception("fallo inyectado")))
    changed = poisoned("B") | {"description": "Cambiada pero no debe persistir"}

    report = service.run(batch(tmp_path, [changed, build_ticket("D")]))

    assert counts_of(report)["tickets"] == (1, 0, 0, 1)
    [stored] = rows(db_engine, "SELECT * FROM tickets WHERE external_id = 'B'")
    assert stored == before[0]
    assert table_count(db_engine, "ticket_journal_entries") == 0
    assert table_count(db_engine, "ticket_resolutions") == 0


@pytest.mark.req("FR-017b", "FR-041")
def test_a_database_without_schema_fails_in_a_controlled_way_without_exceptions(
    database_factory: Any, tmp_path: Path
) -> None:
    settings = Settings(database_url=database_factory(), embedding_provider="none")  # type: ignore[call-arg]
    unmigrated = build_dependencies(settings)
    try:
        report = unmigrated.ingestion_service.run(batch(tmp_path, [build_ticket("A")]))
    finally:
        unmigrated.close()

    assert (report.status, report.exit_code, report.job_id) == ("failed", 1, None)
    assert report.fatal_error is not None
    assert report.fatal_error.code == "database_error"


@pytest.mark.req("FR-017", "FR-018")
def test_a_database_connection_failure_is_fatal_and_keeps_the_committed_tickets(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    service = failing_service(
        deps, OperationalError("INSERT ...", {}, Exception("conexión perdida"))
    )
    tickets = [build_ticket("A"), poisoned("B"), build_ticket("C")]

    report = service.run(batch(tmp_path, tickets))

    assert (report.status, report.exit_code) == ("failed", 1)
    assert report.fatal_error is not None
    assert report.fatal_error.code == "database_error"
    assert [t["external_id"] for t in rows(db_engine, "SELECT external_id FROM tickets")] == ["A"]
    [job] = rows(db_engine, "SELECT status, fatal_error_code FROM ingestion_jobs")
    assert (job["status"], job["fatal_error_code"]) == ("failed", "database_error")
