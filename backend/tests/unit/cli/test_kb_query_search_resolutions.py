"""CLI `kb_query search` y `kb_query resolutions`: opciones, forma del JSON y códigos de salida.

Pruebas unitarias con servicios simulados (sin base de datos ni proveedor). Contrato:
contracts/cli-kb-query.md (FR-038, FR-033–FR-037).
"""

import json
import re
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from incident_assistant.cli.kb_query import main
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.resolutions.views import (
    ResolutionLookup,
    ResolutionVersionView,
    ResolutionView,
)
from incident_assistant.retrieval.models import (
    InvalidSearchRequest,
    SearchRequest,
    SearchResponse,
    SimilarTicket,
)
from incident_assistant.ticket_lookup import TicketRef

pytestmark = pytest.mark.req("FR-038", "FR-033", "FR-036", "FR-037")

MODEL = "fake:deterministic@1536"
JOB = uuid.UUID("0193f6c2-0000-7000-8000-000000000001")
LATER_JOB = uuid.UUID("0193f6c2-0000-7000-8000-000000000002")
INSTANT = datetime(2026, 11, 30, 10, 12, tzinfo=UTC)
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")


class Lookup:
    def __init__(self) -> None:
        self.tickets = {("demo", "INC1"): TicketRef(42, "demo:INC1")}
        self.tickets[("demo", "A:B")] = TicketRef(43, "demo:A:B")

    def by_id(self, ticket_id: int) -> TicketRef | None:
        return next((t for t in self.tickets.values() if t.ticket_id == ticket_id), None)

    def by_source_key(self, system: str, external_id: str) -> TicketRef | None:
        return self.tickets.get((system, external_id))


class Retrieval:
    def __init__(self, response: SearchResponse | Exception | None = None) -> None:
        self.requests: list[SearchRequest] = []
        self.response = response

    def search(self, request: SearchRequest) -> SearchResponse:
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        if self.response is not None:
            return self.response
        return search_response(request)


class Resolutions:
    def __init__(self, lookup: ResolutionLookup, history: list[ResolutionVersionView]) -> None:
        self.lookup = lookup
        self.history = history
        self.asked: list[int] = []
        self.history_asked: list[int] = []

    def get_ticket_resolutions(self, ticket_id: int) -> ResolutionLookup:
        self.asked.append(ticket_id)
        return self.lookup

    def get_resolution_history(self, resolution_id: int) -> list[ResolutionVersionView]:
        self.history_asked.append(resolution_id)
        return self.history


def similar(ticket_id: int, similarity: float, excerpt: str = "Outlook se cierra") -> SimilarTicket:
    return SimilarTicket(ticket_id, f"demo:INC{ticket_id}", similarity, "description", 0, excerpt)


def search_response(request: SearchRequest, results: list[SimilarTicket] | None = None) -> Any:
    found = [similar(17, 0.8731), similar(9, 0.5)] if results is None else results
    return SearchResponse(
        status="results" if found else "no_results",
        results=found,
        embedding_model=MODEL,
        query_ticket_id=request.ticket_id,
        top_k=request.top_k or 5,
        min_similarity=request.min_similarity,
    )


def imported_view() -> ResolutionView:
    return ResolutionView(
        resolution_id=9,
        provenance="imported",
        validation_status="not_validated_by_technician",
        solution_text="Reiniciar el servicio.",
        diagnosis=None,
        notes=None,
        version_no=2,
        source_system="demo",
        external_id="RES-77",
        source_ordinal=None,
        source_validation_status="approved",
        resolved_at_source=INSTANT,
        resolved_by_source="Service Desk L2",
        ingestion_job_id=JOB,
        confirmed_by_user_id=None,
        confirmed_at=None,
    )


def confirmed_view() -> ResolutionView:
    return ResolutionView(
        resolution_id=5,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        solution_text="Solución confirmada.",
        diagnosis="Diagnóstico confirmado",
        notes=None,
        version_no=1,
        source_system=None,
        external_id=None,
        source_ordinal=None,
        source_validation_status=None,
        resolved_at_source=None,
        resolved_by_source=None,
        ingestion_job_id=None,
        confirmed_by_user_id=3,
        confirmed_at=INSTANT,
    )


def version(number: int, current: bool) -> ResolutionVersionView:
    return ResolutionVersionView(
        resolution_id=9,
        version_no=number,
        is_current=current,
        solution_text=f"v{number}",
        diagnosis=None,
        notes=None,
        source_validation_status="approved",
        resolved_at_source=None,
        resolved_by_source=None,
        created_at=INSTANT,
        created_by_job_id=JOB,
        superseded_at=None if current else INSTANT,
        superseded_by_job_id=None if current else LATER_JOB,
    )


def found_lookup() -> ResolutionLookup:
    return ResolutionLookup("found", 42, "demo:INC1", [confirmed_view(), imported_view()])


def make_deps(retrieval: Retrieval | None = None, resolutions: Resolutions | None = None) -> Any:
    return SimpleNamespace(
        ticket_lookup=Lookup(),
        retrieval_service=retrieval or Retrieval(),
        resolution_service=resolutions
        or Resolutions(found_lookup(), [version(1, False), version(2, True)]),
        close=lambda: None,
    )


def run(capsys: pytest.CaptureFixture[str], deps: Any, *argv: str) -> tuple[int, Any, str]:
    capsys.readouterr()
    code = main(list(argv), deps)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# --- search: opciones de consulta --------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["search"],
        ["search", "--text", "a", "--ticket-id", "1"],
        ["search", "--text", "a", "--text-file", "x.txt"],
        ["search", "--ticket-id", "1", "--ticket-key", "demo:INC1"],
        ["search", "--text", "a", "--ticket-id", "1", "--ticket-key", "demo:INC1"],
        ["resolutions"],
        ["resolutions", "--ticket-id", "1", "--ticket-key", "demo:INC1"],
        ["search", "--text", "a", "--top-k", "muchos"],
        ["search", "--text", "a", "--min-similarity", "alto"],
        ["search", "--text", "a", "--output", "xml"],
        ["search", "--ticket-id", "uno"],
    ],
)
def test_usage_errors_exit_with_code_2_without_calling_services(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    retrieval = Retrieval()
    deps = make_deps(retrieval)

    code, out, _ = run(capsys, deps, *argv)

    assert code == 2 and out == ""
    assert retrieval.requests == [] and deps.resolution_service.asked == []


def test_search_by_text_passes_text_top_k_and_threshold(
    capsys: pytest.CaptureFixture[str],
) -> None:
    retrieval = Retrieval()

    code, _, _ = run(
        capsys,
        make_deps(retrieval),
        "search",
        "--text",
        "No arranca Outlook",
        "--top-k",
        "3",
        "--min-similarity",
        "0.4",
    )

    assert code == 0
    assert retrieval.requests == [
        SearchRequest(text="No arranca Outlook", top_k=3, min_similarity=0.4)
    ]


def test_search_defaults_leave_top_k_and_threshold_to_the_service(
    capsys: pytest.CaptureFixture[str],
) -> None:
    retrieval = Retrieval()

    run(capsys, make_deps(retrieval), "search", "--text", "x")

    assert retrieval.requests == [SearchRequest(text="x")]


def test_search_reads_the_query_from_a_text_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    path = tmp_path / "consulta.txt"
    path.write_text("Outlook no abre\ntras actualizar", encoding="utf-8")
    retrieval = Retrieval()

    code, _, _ = run(capsys, make_deps(retrieval), "search", "--text-file", str(path))

    assert code == 0
    assert retrieval.requests[0].text == "Outlook no abre\ntras actualizar"


def test_search_with_an_unreadable_text_file_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    binary = tmp_path / "binario.txt"
    binary.write_bytes(b"\xff\xfe\x00\x80")
    retrieval = Retrieval()

    for path in (tmp_path / "no-existe.txt", binary):
        code, out, err = run(capsys, make_deps(retrieval), "search", "--text-file", str(path))
        assert (code, out) == (2, "") and err

    assert retrieval.requests == []


def test_search_by_ticket_id_and_by_key_resolve_the_same_ticket(
    capsys: pytest.CaptureFixture[str],
) -> None:
    retrieval = Retrieval()
    deps = make_deps(retrieval)

    by_id = run(capsys, deps, "search", "--ticket-id", "42", "--output", "json")
    by_key = run(capsys, deps, "search", "--ticket-key", "demo:INC1", "--output", "json")

    assert by_id[0] == by_key[0] == 0
    assert retrieval.requests == [SearchRequest(ticket_id=42)] * 2
    assert json.loads(by_id[1]) == json.loads(by_key[1])


def test_ticket_key_splits_on_the_first_colon(capsys: pytest.CaptureFixture[str]) -> None:
    retrieval = Retrieval()

    code, _, _ = run(capsys, make_deps(retrieval), "search", "--ticket-key", "demo:A:B")

    assert code == 0 and retrieval.requests == [SearchRequest(ticket_id=43)]


@pytest.mark.parametrize("key", ["sin-separador", ":INC1", "demo:", " : "])
def test_malformed_ticket_key_is_a_usage_error(
    key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in ("search", "resolutions"):
        code, out, _ = run(capsys, make_deps(), command, "--ticket-key", key)
        assert (code, out) == (2, "")


def test_search_for_an_unknown_ticket_exits_3(capsys: pytest.CaptureFixture[str]) -> None:
    retrieval = Retrieval()
    deps = make_deps(retrieval)

    results = [
        run(capsys, deps, "search", "--ticket-id", "999", "--output", "json"),
        run(capsys, deps, "search", "--ticket-key", "demo:NOPE"),
    ]

    assert [code for code, _, _ in results] == [3, 3]
    assert [out for _, out, _ in results] == ["", ""]
    assert retrieval.requests == []


def test_ticket_not_found_raised_by_the_service_also_exits_3(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, _ = run(
        capsys, make_deps(Retrieval(TicketNotFound(42))), "search", "--ticket-id", "42"
    )

    assert (code, out) == (3, "")


# --- search: JSON y texto ------------------------------------------------------------------------


def test_search_json_follows_the_contract_shape(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(
        capsys,
        make_deps(),
        "search",
        "--ticket-key",
        "demo:INC1",
        "--top-k",
        "5",
        "--output",
        "json",
    )

    document = json.loads(out)
    assert code == 0
    assert document == {
        "query": {
            "kind": "ticket",
            "ticket_id": 42,
            "source_key": "demo:INC1",
            "top_k": 5,
            "min_similarity": None,
        },
        "embedding_model": MODEL,
        "status": "results",
        "results": [
            {
                "rank": 1,
                "ticket_id": 17,
                "source_key": "demo:INC17",
                "similarity": 0.8731,
                "matched_unit_type": "description",
                "chunk_no": 0,
                "excerpt": "Outlook se cierra",
            },
            {
                "rank": 2,
                "ticket_id": 9,
                "source_key": "demo:INC9",
                "similarity": 0.5,
                "matched_unit_type": "description",
                "chunk_no": 0,
                "excerpt": "Outlook se cierra",
            },
        ],
    }


def test_text_search_json_does_not_echo_the_query(capsys: pytest.CaptureFixture[str]) -> None:
    secret_query = "contraseña: Hunter2-ficticia-0001"

    _, out, _ = run(capsys, make_deps(), "search", "--text", secret_query, "--output", "json")

    assert "Hunter2" not in out
    assert json.loads(out)["query"] == {
        "kind": "text",
        "ticket_id": None,
        "source_key": None,
        "top_k": 5,
        "min_similarity": None,
    }


def test_no_results_is_explicit_and_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    empty = SearchResponse("no_results", [], MODEL, None, 5, 0.9)
    deps = make_deps(Retrieval(empty))

    json_code, json_out, _ = run(capsys, deps, "search", "--text", "x", "--output", "json")
    text_code, text_out, _ = run(capsys, deps, "search", "--text", "x")

    assert json_code == text_code == 0
    assert json.loads(json_out)["status"] == "no_results"
    assert json.loads(json_out)["results"] == []
    assert "no_results" in text_out


def test_search_text_output_lists_rank_similarity_and_escapes_control_characters(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hostile = similar(17, 0.8731, excerpt="Outlook\x1b[2J\nERROR falso\tfin")
    response = SearchResponse("results", [hostile], MODEL, None, 5, None)

    code, out, _ = run(capsys, make_deps(Retrieval(response)), "search", "--text", "x")

    assert code == 0
    assert "0.8731" in out and "demo:INC17" in out and "description#0" in out
    assert not CONTROL.search(out)
    assert "\x1b" not in out


# --- search: errores -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (InvalidSearchRequest("top_k debe estar entre 1 y 50."), 2),
        (EmbeddingProviderUnavailable("red caída"), 1),
        (EmbeddingProviderNotConfigured("sin clave"), 1),
        (OperationalError("SELECT 1", {}, Exception("conexión perdida")), 1),
    ],
    ids=["invalid_request", "provider_unavailable", "provider_not_configured", "database"],
)
def test_service_errors_map_to_exit_codes(
    error: Exception, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    result, out, err = run(capsys, make_deps(Retrieval(error)), "search", "--text", "x")

    assert (result, out) == (code, "")
    assert err
    assert "red caída" not in err and "conexión perdida" not in err


# --- resolutions -------------------------------------------------------------------------------


def test_resolutions_json_follows_the_contract_shape(capsys: pytest.CaptureFixture[str]) -> None:
    resolutions = Resolutions(found_lookup(), [])
    deps = make_deps(resolutions=resolutions)

    code, out, _ = run(capsys, deps, "resolutions", "--ticket-id", "42", "--output", "json")

    assert code == 0 and resolutions.asked == [42]
    assert json.loads(out) == {
        "ticket": {"ticket_id": 42, "source_key": "demo:INC1"},
        "status": "found",
        "resolutions": [
            {
                "resolution_id": 5,
                "provenance": "technician_confirmed",
                "validation_status": "technician_confirmed",
                "solution_text": "Solución confirmada.",
                "diagnosis": "Diagnóstico confirmado",
                "notes": None,
                "version_no": 1,
                "confirmed_by_user_id": 3,
                "confirmed_at": "2026-11-30T10:12:00Z",
            },
            {
                "resolution_id": 9,
                "provenance": "imported",
                "validation_status": "not_validated_by_technician",
                "solution_text": "Reiniciar el servicio.",
                "diagnosis": None,
                "notes": None,
                "version_no": 2,
                "source_system": "demo",
                "external_id": "RES-77",
                "source_ordinal": None,
                "source_validation_status": "approved",
                "resolved_at_source": "2026-11-30T10:12:00Z",
                "resolved_by_source": "Service Desk L2",
                "ingestion_job_id": str(JOB),
            },
        ],
    }
    assert resolutions.history_asked == []


def test_resolutions_with_history_adds_superseded_versions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    resolutions = Resolutions(found_lookup(), [version(1, False), version(2, True)])

    code, out, _ = run(
        capsys,
        make_deps(resolutions=resolutions),
        "resolutions",
        "--ticket-key",
        "demo:INC1",
        "--with-history",
        "--output",
        "json",
    )

    imported = next(r for r in json.loads(out)["resolutions"] if r["resolution_id"] == 9)
    assert code == 0 and resolutions.asked == [42]
    assert imported["history"] == [
        {
            "version_no": 1,
            "superseded_at": "2026-11-30T10:12:00Z",
            "superseded_by_job_id": str(LATER_JOB),
        }
    ]


def test_resolutions_ticket_not_found_exits_3_with_explicit_status(
    capsys: pytest.CaptureFixture[str],
) -> None:
    absent = Resolutions(ResolutionLookup("ticket_not_found", None, None, []), [])
    deps = make_deps(resolutions=absent)

    by_id = run(capsys, deps, "resolutions", "--ticket-id", "999999", "--output", "json")
    by_key = run(capsys, deps, "resolutions", "--ticket-key", "demo:NOPE", "--output", "json")

    assert by_id[0] == by_key[0] == 3
    assert json.loads(by_id[1]) == {
        "ticket": {"ticket_id": 999999, "source_key": None},
        "status": "ticket_not_found",
        "resolutions": [],
    }
    assert json.loads(by_key[1])["ticket"] == {"ticket_id": None, "source_key": "demo:NOPE"}
    assert absent.asked == [999999]


def test_resolutions_without_resolutions_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    empty = Resolutions(ResolutionLookup("no_resolutions", 42, "demo:INC1", []), [])

    json_code, json_out, _ = run(
        capsys, make_deps(resolutions=empty), "resolutions", "--ticket-id", "42", "--output", "json"
    )
    text_code, text_out, _ = run(
        capsys, make_deps(resolutions=empty), "resolutions", "--ticket-id", "42"
    )

    assert json_code == text_code == 0
    assert json.loads(json_out)["status"] == "no_resolutions"
    assert "no_resolutions" in text_out


def test_resolutions_text_distinguishes_provenance_and_escapes_control_characters(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hostile = ResolutionLookup(
        "found",
        42,
        "demo:INC1",
        [
            replace(imported_view(), solution_text="Paso 1\x1b[31m\nPaso 2"),
            confirmed_view(),
        ],
    )
    resolutions = Resolutions(hostile, [version(1, False), version(2, True)])

    code, out, _ = run(
        capsys,
        make_deps(resolutions=resolutions),
        "resolutions",
        "--ticket-id",
        "42",
        "--with-history",
    )

    assert code == 0
    assert "technician_confirmed" in out and "not_validated_by_technician" in out
    assert "confirmada por el usuario 3" in out and f"lote {JOB}" in out
    assert "sustituida" in out
    assert not CONTROL.search(out)
