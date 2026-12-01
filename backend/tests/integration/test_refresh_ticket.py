"""`IngestionService.refresh_ticket`: recalcula la elegibilidad y sincroniza el índice (KB-04).

Contrato para MVP-13 (Flujo D): no registra resoluciones ni crea jobs.
"""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.domain.errors import TicketNotFound
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json, scalar
from tests.support.indexing import (
    UNAVAILABLE,
    chunk_ids,
    confirm_resolution,
    document_status,
    indexed_external_ids,
    ticket_row,
)

pytestmark = pytest.mark.req("FR-024", "FR-029", "KB-04")

DESCRIPTION = "El usuario no puede abrir Outlook tras actualizar Office."


def ticket(status: str, external_id: str, **fields: Any) -> dict[str, Any]:
    return build_ticket(external_id, status=status, description=DESCRIPTION, **fields)


def seed(deps: AppDependencies, directory: Path) -> None:
    import_json(
        deps,
        directory,
        [
            ticket("In Progress", "OPEN"),
            ticket("Canceled", "CANCELED"),
            ticket("In Progress", "PLAIN"),
            ticket("Resolved", "REOPENED"),
        ],
    )
    import_json(deps, directory, [ticket("In Progress", "REOPENED")])


def test_confirmed_resolution_makes_open_and_canceled_tickets_eligible_and_indexed(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    seed(indexing_deps, tmp_path)
    ids = {key: confirm_resolution(indexing_deps, key) for key in ("OPEN", "CANCELED")}

    outcomes = {
        key: indexing_deps.ingestion_service.refresh_ticket(value) for key, value in ids.items()
    }

    assert all(outcome.tickets_indexed == 1 for outcome in outcomes.values())
    assert indexed_external_ids(db_engine) == {"REOPENED", "OPEN", "CANCELED"}
    for key in ids:
        row = ticket_row(db_engine, key)
        assert row["is_search_eligible"] is True
        assert row["eligibility_changed_at"] is not None


def test_reopened_ticket_with_indexed_text_becomes_eligible_again_without_calls(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    seed(indexing_deps, tmp_path)
    reopened_chunks = chunk_ids(db_engine, "REOPENED")
    calls = len(fake_provider.calls)
    ticket_id = confirm_resolution(indexing_deps, "REOPENED")

    outcome = indexing_deps.ingestion_service.refresh_ticket(ticket_id)

    assert outcome.tickets_indexed == 0 and outcome.units_indexed == 0
    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "REOPENED") == reopened_chunks
    assert ticket_row(db_engine, "REOPENED")["is_search_eligible"] is True


def test_ticket_without_a_confirmed_resolution_stays_not_eligible(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    seed(indexing_deps, tmp_path)
    calls = len(fake_provider.calls)
    ticket_id = ticket_row(db_engine, "PLAIN")["id"]

    outcome = indexing_deps.ingestion_service.refresh_ticket(ticket_id)

    assert outcome.tickets_indexed == 0
    assert len(fake_provider.calls) == calls
    assert ticket_row(db_engine, "PLAIN")["is_search_eligible"] is False
    assert document_status(db_engine, "PLAIN") is None


def test_refreshing_again_without_changes_makes_zero_calls(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    tmp_path: Path,
) -> None:
    seed(indexing_deps, tmp_path)
    ticket_id = confirm_resolution(indexing_deps, "OPEN")
    indexing_deps.ingestion_service.refresh_ticket(ticket_id)
    calls = len(fake_provider.calls)

    outcome = indexing_deps.ingestion_service.refresh_ticket(ticket_id)

    assert (outcome.tickets_indexed, outcome.units_indexed) == (0, 0)
    assert len(fake_provider.calls) == calls


def test_refresh_registers_no_resolutions_and_creates_no_job(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    seed(indexing_deps, tmp_path)
    ticket_id = confirm_resolution(indexing_deps, "OPEN")
    resolutions = scalar(db_engine, "SELECT count(*) FROM ticket_resolutions")
    jobs = scalar(db_engine, "SELECT count(*) FROM ingestion_jobs")

    indexing_deps.ingestion_service.refresh_ticket(ticket_id)

    assert scalar(db_engine, "SELECT count(*) FROM ticket_resolutions") == resolutions
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == jobs


def test_provider_failure_during_refresh_is_reported_not_raised(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    seed(indexing_deps, tmp_path)
    ticket_id = confirm_resolution(indexing_deps, "OPEN")
    fake_provider.fail_with(UNAVAILABLE)

    outcome = indexing_deps.ingestion_service.refresh_ticket(ticket_id)

    assert outcome.halted_code == "embedding_provider_unavailable"
    assert [failure.source_key for failure in outcome.failures] == ["demo:OPEN"]
    assert ticket_row(db_engine, "OPEN")["is_search_eligible"] is True
    assert document_status(db_engine, "OPEN") == "failed"


def test_unknown_ticket_is_reported(indexing_deps: AppDependencies) -> None:
    with pytest.raises(TicketNotFound):
        indexing_deps.ingestion_service.refresh_ticket(999_999)
