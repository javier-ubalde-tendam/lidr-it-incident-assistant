"""Aceptación de US3 (indexar selectivamente los antecedentes elegibles) vía `main(argv)`.

Un test por escenario US3-AS1…AS10, SC-005 y SC-006 sobre PostgreSQL real, los datasets de
`data/samples/` y un proveedor de embeddings determinista (sin llamadas a OpenAI). SC-008
(US5-AS4, parte de índice y proveedor) se ejecuta aquí con el lote mixto y se verifica a fondo en
`tests/integration/test_index_text_protection.py`.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main
from tests.support.builders import (
    FICTITIOUS_SECRET_VALUES,
    build_history_entry,
    build_resolution,
    build_ticket,
)
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import found_in, rows, write_json_batch
from tests.support.indexing import (
    UNAVAILABLE,
    chunk_ids,
    chunks,
    document_status,
    documents,
    indexed_external_ids,
    long_text,
    stats_json,
    ticket_row,
)

ELIGIBLE_INITIAL = {
    "INC0000917",
    "INC0000920",
    "INC0000931",
    "INC0001042",
    "INC0001043",
    "INC0001044",
    "INC0001055",
}
NOT_ELIGIBLE_INITIAL = {"INC0001050", "INC0001051", "INC0001052", "INC0001053", "INC0001054"}
PII_PIECES = ["ana.prueba@example.invalid", "600 000 000"]


class Cli:
    def __init__(self, deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> None:
        self._deps = deps
        self._capsys = capsys

    def run(self, *argv: str) -> tuple[int, dict[str, Any]]:
        code = main(["--output", "json", *argv], self._deps)
        return code, json.loads(self._capsys.readouterr().out)


@pytest.fixture
def cli(indexing_deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(indexing_deps, capsys)


def initial(samples_dir: Path) -> list[str]:
    return ["--file", str(samples_dir / "tickets-initial.json")]


def incremental(samples_dir: Path) -> list[str]:
    directory = samples_dir / "incremental"
    return [
        "--file",
        str(directory / "tickets.csv"),
        "--history-file",
        str(directory / "history.csv"),
        "--resolutions-file",
        str(directory / "resolutions.csv"),
    ]


def batch_args(directory: Path, tickets: list[dict[str, Any]]) -> list[str]:
    return ["--file", str(write_json_batch(directory, tickets))]


def description_of(engine: Engine, external_id: str) -> str:
    return str(ticket_row(engine, external_id)["description"])


def eligible_chunk_count(engine: Engine) -> int:
    return len(
        rows(
            engine,
            "SELECT 1 FROM index_chunks c JOIN tickets t ON t.id = c.ticket_id "
            "WHERE t.is_search_eligible",
        )
    )


# --- US3-AS1, AS2 -----------------------------------------------------------------------------


@pytest.mark.req("FR-024", "FR-025", "SC-005", "US3-AS1")
def test_us3_as1_only_eligible_tickets_have_indexed_units(
    cli: Cli, db_engine: Engine, samples_dir: Path
) -> None:
    code, report = cli.run(*initial(samples_dir))

    assert code == 0
    assert report["counts"]["tickets"]["created"] == 12
    assert report["counts"]["indexing"]["tickets_indexed"] == len(ELIGIBLE_INITIAL)
    assert indexed_external_ids(db_engine) == ELIGIBLE_INITIAL
    assert {row["external_id"] for row in documents(db_engine)} == ELIGIBLE_INITIAL
    for external_id in NOT_ELIGIBLE_INITIAL:
        assert document_status(db_engine, external_id) is None


@pytest.mark.req("FR-026", "FR-027", "SC-005", "MVP-04", "US3-AS2")
def test_us3_as2_units_never_contain_resolutions_diagnoses_notes_or_history(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))

    assert {row["unit_type"] for row in chunks(db_engine)} <= {"description", "summary"}
    other_fields = [
        row["text"]
        for row in rows(
            db_engine,
            "SELECT solution_text AS text FROM ticket_resolution_versions "
            "UNION ALL SELECT diagnosis FROM ticket_resolution_versions "
            "UNION ALL SELECT notes FROM ticket_resolution_versions "
            "UNION ALL SELECT content FROM ticket_journal_entries "
            "UNION ALL SELECT short_description FROM tickets",
        )
        if row["text"] and len(row["text"]) >= 20
    ]
    assert other_fields
    indexed = [row["content"] for row in chunks(db_engine)] + fake_provider.texts_received
    assert found_in(indexed, other_fields) == []


# --- US3-AS3, AS4, AS5 ------------------------------------------------------------------------


@pytest.mark.req("FR-029", "SC-006", "US3-AS3")
def test_us3_as3_changes_in_non_indexable_fields_regenerate_nothing(
    cli: Cli, db_engine: Engine, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))
    untouched = {
        key: chunk_ids(db_engine, key) for key in ("INC0000931", "INC0000920", "INC0000917")
    }

    code, report = cli.run(*incremental(samples_dir))

    assert code == 0
    assert all(untouched.values())
    for external_id, ids in untouched.items():
        assert chunk_ids(db_engine, external_id) == ids
    assert report["counts"]["indexing"]["tickets_indexed"] == 4


@pytest.mark.req("FR-028", "FR-030", "SC-006", "US3-AS4")
def test_us3_as4_changed_description_replaces_only_that_units_chunks(
    cli: Cli, db_engine: Engine, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))
    before_description = chunk_ids(db_engine, "INC0001043", "description")
    before_summary = chunk_ids(db_engine, "INC0001043", "summary")

    cli.run(*incremental(samples_dir))

    after_description = chunk_ids(db_engine, "INC0001043", "description")
    assert after_description and not set(after_description) & set(before_description)
    assert chunk_ids(db_engine, "INC0001043", "summary") == before_summary
    stored = [
        row["content"]
        for row in chunks(db_engine)
        if row["external_id"] == "INC0001043" and row["unit_type"] == "description"
    ]
    assert stored == [description_of(db_engine, "INC0001043")]


@pytest.mark.req("FR-028", "US3-AS5")
def test_us3_as5_long_text_is_split_and_short_text_is_a_single_unit(
    cli: Cli, db_engine: Engine, tmp_path: Path
) -> None:
    long_ticket = build_ticket("INC-LONG", status="Resolved", description=long_text(30))
    short_ticket = build_ticket("INC-SHORT", status="Resolved")

    cli.run(*batch_args(tmp_path, [long_ticket, short_ticket]))

    by_ticket: dict[str, list[dict[str, Any]]] = {}
    for row in chunks(db_engine):
        by_ticket.setdefault(row["external_id"], []).append(row)
    assert len(by_ticket["INC-SHORT"]) == 1
    long_rows = by_ticket["INC-LONG"]
    assert len(long_rows) > 1
    assert {row["unit_type"] for row in long_rows} == {"description"}
    assert [row["chunk_no"] for row in long_rows] == list(range(len(long_rows)))
    assert all(len(row["content"]) <= 2000 for row in long_rows)


# --- US3-AS6, AS7, AS8, AS9 -------------------------------------------------------------------


@pytest.mark.req("FR-024a", "US3-AS6")
def test_us3_as6_a_ticket_that_becomes_eligible_is_indexed_in_that_import(
    cli: Cli, db_engine: Engine, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))
    assert document_status(db_engine, "INC0001050") is None

    code, report = cli.run(*incremental(samples_dir))

    assert code == 0
    assert document_status(db_engine, "INC0001050") == "indexed"
    assert ticket_row(db_engine, "INC0001050")["is_search_eligible"] is True
    assert report["counts"]["eligibility"]["became_eligible"] == 3


@pytest.mark.req("FR-024a", "US3-AS7", "SC-005")
def test_us3_as7_reopened_ticket_keeps_its_units_but_is_excluded_without_provider_calls(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))
    ids = chunk_ids(db_engine, "INC0001042")
    reopened_text = description_of(db_engine, "INC0001042")
    sent_before = len(fake_provider.texts_received)
    assert ids

    _, report = cli.run(*incremental(samples_dir))

    assert report["counts"]["eligibility"]["became_ineligible"] == 1
    assert chunk_ids(db_engine, "INC0001042") == ids
    assert ticket_row(db_engine, "INC0001042")["is_search_eligible"] is False
    assert reopened_text not in fake_provider.texts_received[sent_before:]


@pytest.mark.req("FR-024a", "FR-029", "US3-AS8")
def test_us3_as8_resolving_again_reactivates_units_and_regenerates_only_changed_text(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    original = "Descripcion original del fallo."
    changed = "Descripcion nueva tras reabrir."

    def ticket(status: str, description: str) -> list[str]:
        return batch_args(
            tmp_path,
            [build_ticket("INC-RE", status=status, description=description, summary="Resumen.")],
        )

    cli.run(*ticket("Resolved", original))
    ids = chunk_ids(db_engine, "INC-RE")
    summary_ids = chunk_ids(db_engine, "INC-RE", "summary")
    cli.run(*ticket("In Progress", original))
    assert eligible_chunk_count(db_engine) == 0
    calls = len(fake_provider.calls)

    cli.run(*ticket("Resolved", original))

    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "INC-RE") == ids
    assert eligible_chunk_count(db_engine) == len(ids)

    cli.run(*ticket("In Progress", changed))
    cli.run(*ticket("Resolved", changed))

    assert fake_provider.calls[-1].texts == (changed,)
    assert chunk_ids(db_engine, "INC-RE", "summary") == summary_ids
    assert eligible_chunk_count(db_engine) == len(ids)


@pytest.mark.req("FR-024", "SC-005", "US3-AS9")
def test_us3_as9_canceled_ticket_is_stored_without_indexing(
    cli: Cli, db_engine: Engine, samples_dir: Path
) -> None:
    cli.run(*initial(samples_dir))

    assert ticket_row(db_engine, "INC0001053")["is_search_eligible"] is False
    assert document_status(db_engine, "INC0001053") is None
    assert "INC0001053" not in indexed_external_ids(db_engine)


# --- US3-AS10 ---------------------------------------------------------------------------------


@pytest.mark.req("FR-031", "US3-AS10")
def test_us3_as10_provider_outage_keeps_the_ticket_and_a_later_import_completes_it(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    args = batch_args(tmp_path, [build_ticket("INC-OUT", status="Resolved")])
    fake_provider.fail_with(UNAVAILABLE)

    code, report = cli.run(*args)

    assert code == 3
    assert report["status"] == "completed_with_errors"
    assert report["counts"]["tickets"]["created"] == 1
    assert report["counts"]["indexing"]["failures"] == 1
    assert report["counts"]["indexing"]["pending_remaining"] == 1
    assert document_status(db_engine, "INC-OUT") == "failed"
    assert [issue["code"] for issue in report["issues"]] == ["embedding_provider_unavailable"]

    fake_provider.clear_failure()
    code, report = cli.run(*args)

    assert code == 0
    assert report["counts"]["tickets"]["unchanged"] == 1
    assert report["counts"]["indexing"]["tickets_indexed"] == 1
    assert document_status(db_engine, "INC-OUT") == "indexed"


# --- SC-005, SC-006, SC-008 ---------------------------------------------------------------------


@pytest.mark.req("SC-005", "FR-024a")
def test_sc005_index_inspection_shows_only_valid_units_of_ever_eligible_tickets(
    cli: Cli, indexing_deps: AppDependencies, samples_dir: Path, capsys: Any
) -> None:
    cli.run(*initial(samples_dir))
    cli.run(*incremental(samples_dir))

    stats = stats_json(indexing_deps, capsys)

    assert set(stats["chunks_by_unit_type"]) == {"description", "summary"}
    assert stats["never_eligible_tickets_with_chunks"] == 0
    assert stats["chunks_by_eligibility"]["not_eligible"] > 0  # reabierto: conservado y excluido


@pytest.mark.req("SC-006", "FR-029", "FR-030")
def test_sc006_non_indexable_changes_regenerate_nothing_and_text_changes_leave_nothing_stale(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    base = build_ticket(
        "INC-SC6",
        status="Resolved",
        summary="Resumen fijo.",
        history=[build_history_entry("J-1")],
        resolutions=[build_resolution("R-1")],
    )
    cli.run(*batch_args(tmp_path, [base]))
    calls = len(fake_provider.calls)
    ids = chunk_ids(db_engine, "INC-SC6")

    _, report = cli.run(
        *batch_args(tmp_path, [base | {"priority": "1 - Critical", "category": "Otra"}])
    )

    assert report["counts"]["tickets"]["updated"] == 1
    assert report["counts"]["indexing"]["units_indexed"] == 0
    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "INC-SC6") == ids

    cli.run(*batch_args(tmp_path, [base | {"description": "Descripcion distinta."}]))

    contents = {
        row["unit_type"]: row["content"]
        for row in chunks(db_engine)
        if row["external_id"] == "INC-SC6"
    }
    assert contents == {"description": "Descripcion distinta.", "summary": "Resumen fijo."}


@pytest.mark.req("FR-019a", "FR-020", "SC-008", "US5-AS4")
def test_sc008_mixed_batch_indexes_protected_text_only(
    cli: Cli, db_engine: Engine, fake_provider: FakeEmbeddingProvider, samples_dir: Path
) -> None:
    code, _ = cli.run(
        "--file", str(samples_dir / "tickets-mixed-invalid.csv"), "--source-system", "demo"
    )

    assert code == 3
    stored = [row["content"] for row in chunks(db_engine)]
    assert stored
    for texts in (stored, fake_provider.texts_received):
        assert found_in(texts, FICTITIOUS_SECRET_VALUES) == []
        assert found_in(texts, PII_PIECES) == []
