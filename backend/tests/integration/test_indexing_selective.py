"""Solo se indexan `description` y `summary` de tickets elegibles (FR-024–FR-027; SC-005)."""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json
from tests.support.indexing import chunks, documents, indexed_external_ids

pytestmark = pytest.mark.req("FR-024", "FR-025", "FR-026", "FR-027", "SC-005", "MVP-04")

SHORT = "TITULO-UNICO-NO-INDEXABLE"
HISTORY = "HISTORIAL-UNICO-NO-INDEXABLE"
SOLUTION = "SOLUCION-UNICA-NO-INDEXABLE"
DIAGNOSIS = "DIAGNOSTICO-UNICO-NO-INDEXABLE"
NOTES = "NOTAS-UNICAS-NO-INDEXABLES"
FORBIDDEN = (SHORT, HISTORY, SOLUTION, DIAGNOSIS, NOTES)


def ticket(external_id: str, status: str, **fields: Any) -> dict[str, Any]:
    return build_ticket(
        external_id,
        status=status,
        short_description=f"{SHORT} {external_id}",
        description=f"Descripcion indexable de {external_id}.",
        history=[build_history_entry("J-1", content=f"{HISTORY} {external_id}")],
        resolutions=[
            build_resolution("R-1", solution=SOLUTION, diagnosis=DIAGNOSIS, notes=NOTES),
        ],
        **fields,
    )


def mixed_batch() -> list[dict[str, Any]]:
    return [
        ticket("ELIG-RES", "Resolved", summary="Resumen de origen del resuelto."),
        ticket("ELIG-CLO", "Closed"),
        ticket("OPEN-NEW", "New", summary="Resumen del abierto nuevo."),
        ticket("OPEN-PRG", "In Progress"),
        ticket("OPEN-HLD", "On Hold"),
        ticket("CANCELED", "Canceled", summary="Resumen del cancelado."),
    ]


def test_only_eligible_tickets_are_indexed(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    report = import_json(indexing_deps, tmp_path, mixed_batch())

    assert (report.status, report.exit_code) == ("completed", 0)
    assert indexed_external_ids(db_engine) == {"ELIG-RES", "ELIG-CLO"}
    assert {row["external_id"] for row in documents(db_engine)} == {"ELIG-RES", "ELIG-CLO"}
    assert report.counts.indexing.tickets_indexed == 2


def test_open_and_canceled_tickets_are_stored_without_units(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    report = import_json(indexing_deps, tmp_path, mixed_batch())

    assert report.counts.tickets.created == 6
    assert report.counts.eligibility.became_eligible == 2
    assert all(row["external_id"].startswith("ELIG") for row in documents(db_engine))


def test_units_are_only_description_and_summary(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, mixed_batch())

    assert {row["unit_type"] for row in chunks(db_engine)} == {"description", "summary"}
    by_ticket = {(row["external_id"], row["unit_type"]) for row in documents(db_engine)}
    assert by_ticket == {
        ("ELIG-RES", "description"),
        ("ELIG-RES", "summary"),
        ("ELIG-CLO", "description"),
    }


def test_no_unit_or_provider_text_comes_from_other_fields(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, mixed_batch())

    stored = "\n".join(row["content"] for row in chunks(db_engine))
    sent = "\n".join(fake_provider.texts_received)
    for marker in FORBIDDEN:
        assert marker not in stored
        assert marker not in sent


def test_open_ticket_text_never_reaches_the_provider(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, mixed_batch())

    sent = "\n".join(fake_provider.texts_received)
    for external_id in ("OPEN-NEW", "OPEN-PRG", "OPEN-HLD", "CANCELED"):
        assert external_id not in sent
    assert "ELIG-RES" in sent and "ELIG-CLO" in sent


def test_short_text_is_a_single_unit_linked_to_ticket_and_type(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, mixed_batch())

    rows_for_ticket = [row for row in chunks(db_engine) if row["external_id"] == "ELIG-RES"]
    assert sorted((row["unit_type"], row["chunk_no"]) for row in rows_for_ticket) == [
        ("description", 0),
        ("summary", 0),
    ]
    assert all(row["embedding_model"] == "fake:deterministic@1536" for row in rows_for_ticket)
