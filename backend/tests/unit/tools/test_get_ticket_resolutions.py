"""Herramienta `get_ticket_resolutions` (T024; agents-and-tools.md §3, R-04, FR-014, FR-020–FR-023).

Con el `ToolExecutor` real y servicios de lectura sustituidos (solo unitarias). Comprueba el alcance
(solo antecedentes entregados al Investigador), la procedencia de cada resolución sin pérdidas
(importada auténtica, sintética sin revisar y confirmada por técnico), la protección y el truncado
de lo entregado y la distinción entre ausencia de resoluciones y fallo de recuperación.
"""

import json

import pytest

from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.tools.contracts import GetTicketResolutionsResult
from tests.support.fake_tool_services import (
    confirmed_resolution,
    resolution_view,
    similar,
    synthetic_resolution,
)
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req(
    "002:FR-014", "002:FR-020", "002:FR-021", "002:FR-023", "002:MVP-05", "002:R-04"
)


@pytest.fixture
def harness() -> Harness:
    harness = Harness()
    harness.retrieval.results = [similar(11), similar(12)]
    return harness


def delivered(harness: Harness) -> Harness:
    """El Investigador ya recibió los antecedentes 11 y 12 de una búsqueda."""
    assert harness.search(agent="investigator").outcome == "executed"
    return harness


def body(harness: Harness, ticket_id: int) -> dict[str, object]:
    envelope = harness.resolutions_of(ticket_id)
    assert envelope.outcome == "executed", envelope.error_code
    return json.loads(envelope.payload_json)  # type: ignore[no-any-return]


# --- Alcance -----------------------------------------------------------------------------------


def test_the_triage_is_not_authorized_to_read_resolutions(harness: Harness) -> None:
    delivered(harness)

    envelope = harness.resolutions_of(11, agent="triage")

    assert (envelope.outcome, envelope.error_code) == ("rejected_unauthorized", "unauthorized_tool")
    assert harness.resolutions.calls == []


def test_the_analyzed_ticket_resolutions_are_out_of_scope(harness: Harness) -> None:
    delivered(harness)

    envelope = harness.resolutions_of(ANALYZED)

    assert (envelope.outcome, envelope.error_code) == ("rejected_out_of_scope", "out_of_scope")
    assert harness.resolutions.calls == []


def test_a_ticket_that_was_never_delivered_to_the_investigator_is_out_of_scope(
    harness: Harness,
) -> None:
    delivered(harness)

    envelope = harness.resolutions_of(999)

    assert envelope.outcome == "rejected_out_of_scope"
    assert harness.resolutions.calls == []
    assert harness.audit.traces[-1].arguments == {"ticket_id": 999}


def test_a_precedent_delivered_only_to_the_triage_is_out_of_scope_for_the_investigator(
    harness: Harness,
) -> None:
    harness.search(agent="triage")

    envelope = harness.resolutions_of(11)

    assert envelope.outcome == "rejected_out_of_scope"
    assert harness.resolutions.calls == []


def test_a_precedent_recovered_but_omitted_by_truncation_is_out_of_scope(
    harness: Harness,
) -> None:
    harness.retrieval.results = [similar(n, excerpt="x" * 4000) for n in (11, 12, 13)]
    harness.search(agent="investigator")
    omitted = harness.registry.omitted_ticket_ids("investigator")
    assert omitted

    envelope = harness.resolutions_of(next(iter(omitted)))

    assert envelope.outcome == "rejected_out_of_scope"


def test_invalid_arguments_are_rejected_without_a_query(harness: Harness) -> None:
    delivered(harness)

    envelope = harness.call("get_ticket_resolutions", {"ticket_id": 0}, agent="investigator")

    assert envelope.outcome == "rejected_invalid_arguments"
    assert harness.resolutions.calls == []


# --- Resultado y procedencia ------------------------------------------------------------------


def test_a_precedent_with_resolutions_is_found_with_exact_version_and_provenance(
    harness: Harness,
) -> None:
    harness.resolutions.by_ticket[11] = [
        confirmed_resolution(
            5, version_no=3, solution_text="Reiniciar el cliente VPN.", diagnosis="Caché dañada"
        )
    ]
    delivered(harness)

    result = body(harness, 11)

    assert result["status"] == "found"
    (resolution,) = result["resolutions"]  # type: ignore[misc]
    assert resolution == {
        "resolution_id": 5,
        "version_no": 3,
        "provenance": "technician_confirmed",
        "validation_status": "technician_confirmed",
        "source_validation_status": None,
        "solution_text": "Reiniciar el cliente VPN.",
        "diagnosis": "Caché dañada",
        "steps_text": None,
        "notes": None,
    }
    assert "version_id" not in json.dumps(result)  # identificador interno, no es del modelo
    trace = harness.audit.traces[-1]
    assert (trace.tool_name, trace.outcome, trace.result_status, trace.result_count) == (
        "get_ticket_resolutions",
        "executed",
        "found",
        1,
    )
    assert trace.arguments == {"ticket_id": 11}


def test_each_provenance_is_preserved_in_the_payload_and_in_the_registry(
    harness: Harness,
) -> None:
    harness.resolutions.by_ticket[11] = [
        confirmed_resolution(1),
        resolution_view(2),  # importada auténtica, sin revisión local
        synthetic_resolution(3),  # generada con IA y sin revisar
    ]
    delivered(harness)

    resolutions = body(harness, 11)["resolutions"]

    seen = {
        r["resolution_id"]: (r["provenance"], r["validation_status"], r["source_validation_status"])  # type: ignore[index]
        for r in resolutions  # type: ignore[attr-defined]
    }
    assert seen == {
        1: ("technician_confirmed", "technician_confirmed", None),
        2: ("imported", "not_validated_by_technician", None),
        3: ("imported", "not_validated_by_technician", "synthetic_unreviewed"),
    }
    stored = {
        d.data.resolution_id: (d.version_id, d.data.provenance, d.data.source_validation_status)
        for d in harness.registry.delivered_resolutions("investigator")
    }
    assert stored == {
        1: (11, "technician_confirmed", None),
        2: (21, "imported", None),
        3: (31, "imported", "synthetic_unreviewed"),
    }


def test_a_precedent_without_resolutions_is_no_resolutions_not_an_error(
    harness: Harness,
) -> None:
    delivered(harness)

    envelope = harness.resolutions_of(11)

    assert (envelope.outcome, envelope.result_status) == ("executed", "no_resolutions")
    assert json.loads(envelope.payload_json) == {
        "status": "no_resolutions",
        "resolutions": [],
        "truncated": False,
    }
    assert harness.registry.delivered_resolutions("investigator") == []
    assert harness.audit.traces[-1].result_count == 0


def test_a_retrieval_failure_is_a_coded_error_and_never_an_empty_result(
    harness: Harness,
) -> None:
    harness.resolutions.error = RuntimeError("fallo con datos del ticket: SECRETO-0001")
    delivered(harness)

    envelope = harness.resolutions_of(11)

    assert (envelope.outcome, envelope.error_code) == ("failed", "internal_error")
    assert envelope.result_status is None
    assert "SECRETO-0001" not in envelope.payload_json
    assert json.loads(envelope.payload_json) == {"error": {"code": "internal_error"}}
    assert harness.registry.delivered_resolutions("investigator") == []


def test_a_precedent_that_disappeared_is_not_found_not_an_empty_result(
    harness: Harness,
) -> None:
    harness.resolutions.unknown_tickets.add(11)
    delivered(harness)

    envelope = harness.resolutions_of(11)

    assert (envelope.outcome, envelope.error_code, envelope.result_status) == (
        "failed",
        "ticket_not_found",
        "not_found",
    )


def test_the_query_receives_the_remaining_time_budget(harness: Harness) -> None:
    delivered(harness)

    harness.resolutions_of(11)

    (budget,) = harness.resolutions.budgets
    assert budget is not None and 0 < budget() <= 5.0


def test_an_unavailable_service_is_a_fixed_code(harness: Harness) -> None:
    harness.executor._implementations._resolutions = None  # type: ignore[attr-defined]
    delivered(harness)

    envelope = harness.resolutions_of(11)

    assert (envelope.outcome, envelope.error_code) == ("failed", "tool_not_available")


# --- Protección y truncado ---------------------------------------------------------------------


def test_delivered_text_is_protected_and_the_registry_keeps_the_protected_text(
    harness: Harness,
) -> None:
    harness.resolutions.by_ticket[11] = [
        synthetic_resolution(
            3,
            solution_text="Escribir a ana@example.com con password=hunter2 adjunto.",
            notes="Llamar al +34 600 123 456",
        )
    ]
    delivered(harness)

    envelope = harness.resolutions_of(11)

    for sensitive in ("ana@example.com", "hunter2", "600 123 456"):
        assert sensitive not in envelope.payload_json
    (stored,) = harness.registry.delivered_resolutions("investigator")
    assert "[EMAIL]" in stored.data.solution_text
    assert "hunter2" not in stored.data.solution_text
    assert "ana@example.com" not in "".join(stored.delivered_texts)


def test_a_large_result_is_truncated_by_whole_resolutions_and_only_delivered_ones_are_sources(
    harness: Harness,
) -> None:
    harness.resolutions.by_ticket[11] = [
        resolution_view(n, solution_text=f"Solución {n}. " + "texto " * 700) for n in (1, 2, 3)
    ]
    delivered(harness)

    result = body(harness, 11)

    assert result["truncated"] is True
    kept = {r["resolution_id"] for r in result["resolutions"]}  # type: ignore[attr-defined]
    stored = {d.data.resolution_id for d in harness.registry.delivered_resolutions("investigator")}
    assert stored == kept
    assert len(kept) < 3
    sources = harness.registry.resolution_sources()
    assert {s.resolution_id for s in sources} == kept
    assert all(s.delivered_to == ("investigator",) for s in sources)
    assert harness.audit.traces[-1].result_count == len(kept)


def test_a_partially_trimmed_resolution_is_delivered_with_the_truncated_flag(
    harness: Harness,
) -> None:
    harness.resolutions.by_ticket[11] = [resolution_view(1, solution_text="largo " * 2000)]
    delivered(harness)

    harness.resolutions_of(11)

    (stored,) = harness.registry.delivered_resolutions("investigator")
    assert stored.truncated is True
    assert stored.data.solution_text.endswith("[TRUNCADO]")
    (source,) = harness.registry.resolution_sources()
    assert source.delivered_truncated is True


def test_the_resolution_result_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        GetTicketResolutionsResult.model_validate(
            {"status": "no_resolutions", "resolutions": [], "extra": 1}
        )


def test_a_ticket_not_found_error_type_is_not_leaked(harness: Harness) -> None:
    harness.resolutions.error = TicketNotFound(11)
    delivered(harness)

    envelope = harness.resolutions_of(11)

    assert (envelope.outcome, envelope.error_code) == ("failed", "ticket_not_found")
