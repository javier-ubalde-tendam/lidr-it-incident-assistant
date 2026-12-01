"""Cambios no indexables no regeneran nada; reimportar no llama al proveedor (FR-029; SC-006)."""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import counts_of, import_json
from tests.support.indexing import chunks, documents

pytestmark = pytest.mark.req("FR-029", "SC-001", "SC-006", "US3-AS3")


def eligible(**fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "status": "Resolved",
        "summary": "Resumen de origen.",
        "history": [build_history_entry("J-1")],
        "resolutions": [build_resolution("R-1")],
    }
    return build_ticket("INC-IDX", **(values | fields))


def test_reimporting_an_unchanged_batch_makes_zero_provider_calls(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    first = import_json(indexing_deps, tmp_path, [eligible(), build_ticket("INC-2")])
    calls = len(fake_provider.calls)
    assert calls > 0 and first.counts.indexing.tickets_indexed == 2

    second = import_json(indexing_deps, tmp_path, [eligible(), build_ticket("INC-2")])

    assert counts_of(second)["tickets"] == (0, 0, 2, 0)
    assert len(fake_provider.calls) == calls
    assert second.counts.indexing.tickets_indexed == 0
    assert second.counts.embedding_usage.requests == 0
    assert second.exit_code == 0


def test_changes_in_non_indexable_fields_regenerate_no_unit(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [eligible()])
    calls = len(fake_provider.calls)
    chunks_before = chunks(db_engine)
    documents_before = documents(db_engine)

    changed = eligible(
        priority="1 - Critical",
        category="Hardware",
        assignment_group="Otro equipo",
        short_description="Titulo distinto",
        status="Closed",
        history=[
            build_history_entry("J-1", content="Entrada editada"),
            build_history_entry("J-2", content="Entrada nueva"),
        ],
        resolutions=[build_resolution("R-1", solution="Solucion distinta")],
    )
    report = import_json(indexing_deps, tmp_path, [changed])

    assert report.counts.tickets.updated == 1
    assert len(fake_provider.calls) == calls
    assert report.counts.indexing.tickets_indexed == 0
    assert report.counts.indexing.units_indexed == 0
    assert chunks(db_engine) == chunks_before
    assert documents(db_engine) == documents_before


def test_resolved_and_closed_keep_eligibility_without_reindexing(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [eligible()])
    calls = len(fake_provider.calls)
    ids = [row["id"] for row in chunks(db_engine)]

    to_closed = import_json(indexing_deps, tmp_path, [eligible(status="Closed")])
    back = import_json(indexing_deps, tmp_path, [eligible(status="Resolved")])

    assert to_closed.counts.eligibility.became_ineligible == 0
    assert back.counts.eligibility.became_eligible == 0
    assert len(fake_provider.calls) == calls
    assert [row["id"] for row in chunks(db_engine)] == ids
