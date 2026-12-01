"""Transiciones de elegibilidad y su efecto en el índice (FR-024, FR-024a, FR-025; SC-005).

Fuente única de las transiciones: no elegible → elegible, reapertura (conserva y excluye),
nueva resolución con y sin cambio de texto, cancelados y tickets con resolución confirmada.
"""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json, scalar
from tests.support.indexing import (
    chunk_ids,
    confirm_resolution,
    document_status,
    indexed_external_ids,
    ticket_row,
)

pytestmark = pytest.mark.req("FR-024", "FR-024a", "FR-025", "SC-005")

DESCRIPTION = "El usuario no puede abrir Outlook tras actualizar Office."
SUMMARY = "Outlook no abre tras la actualizacion."
NEW_DESCRIPTION = "Tras reabrir, la descripcion del fallo cambia por completo."


def ticket(status: str, external_id: str = "INC-T", **fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {"description": DESCRIPTION, "summary": SUMMARY}
    return build_ticket(external_id, status=status, **(values | fields))


def eligible_chunks(engine: Engine) -> int:
    return int(
        scalar(
            engine,
            "SELECT count(*) FROM index_chunks c JOIN tickets t ON t.id = c.ticket_id "
            "WHERE t.is_search_eligible",
        )
    )


def test_ticket_that_becomes_resolved_is_indexed_in_that_import(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    first = import_json(indexing_deps, tmp_path, [ticket("In Progress")])
    assert first.counts.indexing.tickets_indexed == 0 and fake_provider.calls == []
    assert indexed_external_ids(db_engine) == set()

    second = import_json(indexing_deps, tmp_path, [ticket("Resolved")])

    assert second.counts.eligibility.became_eligible == 1
    assert (second.counts.indexing.tickets_indexed, second.counts.indexing.units_indexed) == (1, 2)
    assert indexed_external_ids(db_engine) == {"INC-T"}


def test_reopened_ticket_keeps_its_chunks_but_stops_being_retrievable(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [ticket("Resolved")])
    ids = chunk_ids(db_engine, "INC-T")
    calls = len(fake_provider.calls)

    report = import_json(indexing_deps, tmp_path, [ticket("In Progress")])

    assert report.counts.eligibility.became_ineligible == 1
    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "INC-T") == ids
    assert ticket_row(db_engine, "INC-T")["is_search_eligible"] is False
    assert eligible_chunks(db_engine) == 0


def test_reopened_ticket_with_changed_text_loses_only_the_obsolete_chunks(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [ticket("Resolved")])
    summary_ids = chunk_ids(db_engine, "INC-T", "summary")
    calls = len(fake_provider.calls)

    report = import_json(
        indexing_deps, tmp_path, [ticket("In Progress", description=NEW_DESCRIPTION)]
    )

    assert len(fake_provider.calls) == calls
    assert report.counts.indexing.tickets_indexed == 0
    assert chunk_ids(db_engine, "INC-T", "description") == []
    assert document_status(db_engine, "INC-T", "description") == "pending"
    assert chunk_ids(db_engine, "INC-T", "summary") == summary_ids


def test_resolving_again_without_text_changes_reactivates_without_recomputing(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [ticket("Resolved")])
    ids = chunk_ids(db_engine, "INC-T")
    import_json(indexing_deps, tmp_path, [ticket("In Progress")])
    calls = len(fake_provider.calls)

    report = import_json(indexing_deps, tmp_path, [ticket("Resolved")])

    assert report.counts.eligibility.became_eligible == 1
    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "INC-T") == ids
    assert eligible_chunks(db_engine) == len(ids)


def test_resolving_again_with_changed_text_regenerates_only_that_text(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [ticket("Resolved")])
    summary_ids = chunk_ids(db_engine, "INC-T", "summary")
    import_json(indexing_deps, tmp_path, [ticket("In Progress", description=NEW_DESCRIPTION)])
    calls = len(fake_provider.calls)

    report = import_json(indexing_deps, tmp_path, [ticket("Resolved", description=NEW_DESCRIPTION)])

    assert len(fake_provider.calls) == calls + 1
    assert fake_provider.calls[-1].texts == (NEW_DESCRIPTION,)
    assert report.counts.indexing.units_indexed == 1
    assert chunk_ids(db_engine, "INC-T", "summary") == summary_ids
    assert document_status(db_engine, "INC-T", "description") == "indexed"


def test_canceled_ticket_is_never_indexed(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [ticket("Canceled")])
    import_json(indexing_deps, tmp_path, [ticket("Canceled", priority="1 - Critical")])

    assert fake_provider.calls == []
    assert indexed_external_ids(db_engine) == set()
    assert document_status(db_engine, "INC-T") is None
    assert ticket_row(db_engine, "INC-T")["is_search_eligible"] is False


def test_open_reopened_and_canceled_tickets_with_a_confirmed_resolution_are_eligible(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    initial = [
        ticket("In Progress", "OPEN"),
        ticket("Canceled", "CANCELED"),
        ticket("Resolved", "RE"),
    ]
    import_json(indexing_deps, tmp_path, initial)
    reopened_ids = chunk_ids(db_engine, "RE")
    for external_id in ("OPEN", "CANCELED", "RE"):
        confirm_resolution(indexing_deps, external_id)

    report = import_json(
        indexing_deps,
        tmp_path,
        [
            ticket("In Progress", "OPEN"),
            ticket("Canceled", "CANCELED"),
            ticket("In Progress", "RE"),
        ],
    )

    assert report.counts.eligibility.became_eligible == 2
    assert report.counts.eligibility.became_ineligible == 0
    assert indexed_external_ids(db_engine) == {"OPEN", "CANCELED", "RE"}
    assert chunk_ids(db_engine, "RE") == reopened_ids
    assert all(
        ticket_row(db_engine, key)["is_search_eligible"] for key in ("OPEN", "CANCELED", "RE")
    )

    later = import_json(
        indexing_deps,
        tmp_path,
        [ticket("On Hold", "OPEN"), ticket("New", "CANCELED"), ticket("Canceled", "RE")],
    )

    assert later.counts.eligibility.became_ineligible == 0
    assert indexed_external_ids(db_engine) == {"OPEN", "CANCELED", "RE"}
    assert all(
        ticket_row(db_engine, key)["is_search_eligible"] for key in ("OPEN", "CANCELED", "RE")
    )
    assert eligible_chunks(db_engine) == 6
