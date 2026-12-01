"""Aceptación de US4 (buscar antecedentes similares y recuperar sus soluciones por ID).

Un test por escenario US4-AS1…AS7, más SC-009b y SC-010, vía `main(argv)` de `kb_query`, sobre
PostgreSQL + pgvector reales, el dataset de referencia `data/samples/` y un proveedor determinista
(sin llamadas a OpenAI). Los tests con proveedor falso validan la lógica; la evidencia de RAG real
(SC-009a) es `tests/provider/test_provider_search.py` (T116, T141).
"""

from pathlib import Path
from typing import Any

import pytest

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from tests.support.indexing import confirm_resolution
from tests.support.retrieval import run_json

ELIGIBLE = {
    "INC0000917",
    "INC0000920",
    "INC0000931",
    "INC0001042",
    "INC0001043",
    "INC0001044",
    "INC0001055",
}
NOT_ELIGIBLE = {"INC0001050", "INC0001051", "INC0001052", "INC0001053", "INC0001054"}
OUTLOOK_QUERY = "Outlook se cierra al abrir tras actualizar Office"
IMPORTED_STATE = "not_validated_by_technician"


@pytest.fixture
def reference(
    indexing_deps: AppDependencies, samples_dir: Path
) -> tuple[AppDependencies, ImportReport]:
    report = indexing_deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    )
    assert report.counts.indexing.tickets_indexed == len(ELIGIBLE)
    return indexing_deps, report


def external_id(source_key: str) -> str:
    return source_key.partition(":")[2]


def search(
    deps: AppDependencies, capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, dict[str, Any]]:
    return run_json(deps, capsys, "search", *argv)


# --- US4-AS1 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-033", "FR-034", "US4-AS1")
def test_us4_as1_search_returns_ordered_unique_results_with_evidence(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference

    default_code, default = search(deps, capsys, "--text", OUTLOOK_QUERY)
    limited_code, limited = search(deps, capsys, "--text", OUTLOOK_QUERY, "--top-k", "2")
    all_code, everything = search(deps, capsys, "--text", OUTLOOK_QUERY, "--top-k", "50")

    assert default_code == limited_code == all_code == 0
    assert (len(default["results"]), len(limited["results"])) == (5, 2)
    results = everything["results"]
    assert {external_id(r["source_key"]) for r in results} == ELIGIBLE
    assert external_id(results[0]["source_key"]) == "INC0001042"
    assert [r["rank"] for r in results] == list(range(1, len(results) + 1))
    similarities = [r["similarity"] for r in results]
    assert similarities == sorted(similarities, reverse=True)
    assert len({r["ticket_id"] for r in results}) == len(results)
    for result in results:
        assert result["matched_unit_type"] in {"description", "summary"}
        assert isinstance(result["chunk_no"], int) and result["excerpt"]
        assert len(result["excerpt"]) <= deps.settings.search_excerpt_chars
        assert result["similarity"] == round(result["similarity"], 4)
    assert default["results"] == results[:5]
    assert default["status"] == "results" and default["embedding_model"].startswith("fake:")


# --- US4-AS2 y SC-009b -------------------------------------------------------------------------


@pytest.mark.req("FR-035", "SC-009b", "US4-AS2")
def test_us4_as2_a_ticket_never_appears_in_its_own_results(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference

    for key in sorted(ELIGIBLE | NOT_ELIGIBLE):
        code, document = search(deps, capsys, "--ticket-key", f"demo:{key}", "--top-k", "50")

        assert code == 0
        assert document["query"]["source_key"] == f"demo:{key}"
        returned = {external_id(r["source_key"]) for r in document["results"]}
        assert key not in returned
        assert returned == ELIGIBLE - {key}


@pytest.mark.req("FR-033", "US4-AS2")
def test_us4_as2_search_by_ticket_id_and_by_key_agree(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference
    _, by_key = search(deps, capsys, "--ticket-key", "demo:INC0001042")
    ticket_id = by_key["query"]["ticket_id"]

    code, by_id = search(deps, capsys, "--ticket-id", str(ticket_id))

    assert code == 0 and by_id == by_key


# --- US4-AS3 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-035", "SC-005", "US4-AS3")
def test_us4_as3_search_never_returns_ineligible_tickets(
    reference: tuple[AppDependencies, ImportReport],
    capsys: pytest.CaptureFixture[str],
    samples_dir: Path,
) -> None:
    deps, _ = reference
    incremental = samples_dir / "incremental"
    deps.ingestion_service.run(
        ImportRequest(
            tickets_file=incremental / "tickets.csv",
            history_file=incremental / "history.csv",
            resolutions_file=incremental / "resolutions.csv",
        )
    )

    _, document = search(deps, capsys, "--text", OUTLOOK_QUERY, "--top-k", "50")

    returned = {external_id(r["source_key"]) for r in document["results"]}
    assert "INC0001042" not in returned  # reabierto: sus chunks se conservan pero no se recuperan
    assert returned.isdisjoint(NOT_ELIGIBLE - {"INC0001050"})  # INC0001050 pasó a resuelto
    assert {"INC0001050", "INC0001060", "INC0001062"} <= returned


@pytest.mark.req("FR-024", "US4-AS3")
def test_us4_as3_reopened_ticket_with_confirmed_resolution_is_retrievable_again(
    reference: tuple[AppDependencies, ImportReport],
    capsys: pytest.CaptureFixture[str],
    samples_dir: Path,
) -> None:
    deps, _ = reference
    incremental = samples_dir / "incremental"
    deps.ingestion_service.run(
        ImportRequest(
            tickets_file=incremental / "tickets.csv",
            history_file=incremental / "history.csv",
            resolutions_file=incremental / "resolutions.csv",
        )
    )
    deps.ingestion_service.refresh_ticket(confirm_resolution(deps, "INC0001042"))

    _, document = search(deps, capsys, "--text", OUTLOOK_QUERY, "--top-k", "50")

    assert external_id(document["results"][0]["source_key"]) == "INC0001042"


# --- US4-AS4 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-036", "SC-010", "MVP-05", "US4-AS4")
def test_us4_as4_imported_resolutions_carry_content_provenance_version_and_batch(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, report = reference

    code, document = run_json(
        deps, capsys, "resolutions", "--ticket-key", "demo:INC0001042", "--with-history"
    )

    assert code == 0 and document["status"] == "found"
    assert document["ticket"]["source_key"] == "demo:INC0001042"
    (resolution,) = document["resolutions"]
    assert resolution["provenance"] == "imported"
    assert resolution["validation_status"] == IMPORTED_STATE
    assert resolution["solution_text"] and "diagnosis" in resolution
    assert (resolution["version_no"], resolution["external_id"]) == (1, "RES-77")
    assert resolution["source_system"] == "demo"
    assert resolution["ingestion_job_id"] == str(report.job_id)
    assert resolution["history"] == []
    assert "confirmed_by_user_id" not in resolution


@pytest.mark.req("FR-036", "FR-014b", "US4-AS4")
def test_us4_as4_version_history_is_auditable_after_an_incremental_import(
    reference: tuple[AppDependencies, ImportReport],
    capsys: pytest.CaptureFixture[str],
    samples_dir: Path,
) -> None:
    deps, first = reference
    incremental = samples_dir / "incremental"
    second = deps.ingestion_service.run(
        ImportRequest(
            tickets_file=incremental / "tickets.csv",
            history_file=incremental / "history.csv",
            resolutions_file=incremental / "resolutions.csv",
        )
    )

    plain_code, plain = run_json(deps, capsys, "resolutions", "--ticket-key", "demo:INC0000917")
    code, audited = run_json(
        deps, capsys, "resolutions", "--ticket-key", "demo:INC0000917", "--with-history"
    )

    assert plain_code == code == 0
    assert all("history" not in r for r in plain["resolutions"])
    (resolution,) = audited["resolutions"]
    assert resolution["version_no"] == 2
    assert resolution["ingestion_job_id"] == str(second.job_id) != str(first.job_id)
    (previous,) = resolution["history"]
    assert previous["version_no"] == 1
    assert previous["superseded_by_job_id"] == str(second.job_id)
    assert previous["superseded_at"].endswith("Z")


# --- US4-AS5 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-036", "FR-023", "SC-010", "US4-AS5")
def test_us4_as5_confirmed_resolution_is_distinct_and_listed_first(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference
    ticket_id = confirm_resolution(deps, "INC0000917")

    code, document = run_json(deps, capsys, "resolutions", "--ticket-id", str(ticket_id))

    assert code == 0
    confirmed, imported = document["resolutions"]
    assert confirmed["provenance"] == confirmed["validation_status"] == "technician_confirmed"
    assert confirmed["confirmed_by_user_id"] == 1 and confirmed["confirmed_at"].endswith("Z")
    assert "ingestion_job_id" not in confirmed and "external_id" not in confirmed
    assert (imported["provenance"], imported["validation_status"]) == ("imported", IMPORTED_STATE)
    assert "confirmed_by_user_id" not in imported


# --- US4-AS6 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-037", "US4-AS6")
def test_us4_as6_absence_of_resolutions_and_unknown_tickets_are_explicit(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference

    none_code, none = run_json(deps, capsys, "resolutions", "--ticket-key", "demo:INC0001055")
    id_code, by_id = run_json(deps, capsys, "resolutions", "--ticket-id", "999999")
    key_code, by_key = run_json(deps, capsys, "resolutions", "--ticket-key", "demo:NOPE")

    assert (none_code, none["status"], none["resolutions"]) == (0, "no_resolutions", [])
    assert (id_code, by_id["status"], by_id["resolutions"]) == (3, "ticket_not_found", [])
    assert (key_code, by_key["status"], by_key["resolutions"]) == (3, "ticket_not_found", [])


@pytest.mark.req("FR-037", "US4-AS6")
def test_us4_as6_search_by_unknown_ticket_exits_3(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference

    assert search(deps, capsys, "--ticket-id", "999999")[0] == 3
    assert search(deps, capsys, "--ticket-key", "demo:NOPE")[0] == 3


# --- US4-AS7 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-037", "US4-AS7")
def test_us4_as7_empty_index_reports_explicit_absence(
    indexing_deps: AppDependencies, capsys: pytest.CaptureFixture[str]
) -> None:
    code, document = search(indexing_deps, capsys, "--text", OUTLOOK_QUERY)

    assert code == 0
    assert (document["status"], document["results"]) == ("no_results", [])


@pytest.mark.req("FR-037", "US4-AS7")
def test_us4_as7_nothing_above_the_threshold_reports_explicit_absence(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference

    code, document = search(deps, capsys, "--text", "Zzz qqq xxx", "--min-similarity", "0.99")

    assert code == 0
    assert (document["status"], document["results"]) == ("no_results", [])
    assert document["query"]["min_similarity"] == 0.99


# --- SC-010 ------------------------------------------------------------------------------------


@pytest.mark.req("SC-010", "FR-036", "FR-023")
def test_sc010_every_returned_ticket_resolves_with_provenance_and_no_imported_as_confirmed(
    reference: tuple[AppDependencies, ImportReport], capsys: pytest.CaptureFixture[str]
) -> None:
    deps, _ = reference
    _, found = search(deps, capsys, "--text", OUTLOOK_QUERY, "--top-k", "50")

    for result in found["results"]:
        code, document = run_json(
            deps, capsys, "resolutions", "--ticket-id", str(result["ticket_id"])
        )
        assert code == 0
        assert document["ticket"]["source_key"] == result["source_key"]
        for resolution in document["resolutions"]:
            assert (resolution["provenance"], resolution["validation_status"]) == (
                "imported",
                IMPORTED_STATE,
            )
            assert resolution["source_system"] == "demo"
