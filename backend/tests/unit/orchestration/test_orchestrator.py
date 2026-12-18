"""`AnalysisOrchestrator`: flujo determinista Triage → Investigador y fallos parciales (T026).

El flujo de etapas lo controla Python, no el modelo. Ensamblado con piezas reales y modelo,
servicios
y almacén simulados (`OrchestratorRig`): sin red ni base de datos. No acredita el funcionamiento de
los agentes reales (FR-046, FR-047); la persistencia real se prueba en `tests/integration`.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.llm.base import LLMProviderUnavailable, LLMRequest
from incident_assistant.orchestration.audit import StaleExecution
from incident_assistant.orchestration.repository import AnalysisInProgress
from tests.support.analysis_scripts import (
    SEARCH,
    investigator_output,
    investigator_steps,
    triage_output,
    triage_steps,
)
from tests.support.fake_llm_provider import ScriptExhausted, failure, final_output, tool_call
from tests.support.fake_tool_services import resolution_view, similar
from tests.support.orchestrator_rig import OrchestratorRig
from tests.support.tool_harness import ANALYZED

pytestmark = pytest.mark.req(
    "002:FR-008",
    "002:FR-009",
    "002:FR-010",
    "002:FR-011",
    "002:FR-012",
    "002:FR-042",
    "002:FR-043",
    "002:SC-011",
    "SC-013",
    "US2-AS1",
    "US2-AS5",
    "US2-AS6",
    "AC-04",
    "MVP-07",
    "002:R-05",
)

SRC = Path(__file__).resolve().parents[3] / "src" / "incident_assistant"
UNAVAILABLE = LLMProviderUnavailable("x", code="llm_timeout")


def requests_of(rig: OrchestratorRig, agent: str) -> list[LLMRequest]:
    return [r for r in rig.provider.requests if r.output_schema.name == f"{agent}_output"]


def untrusted(request: LLMRequest) -> dict[str, Any]:
    return json.loads(request.items[0]["content"])["DATOS_NO_CONFIABLES"]  # type: ignore[no-any-return]


def happy() -> OrchestratorRig:
    return OrchestratorRig([*triage_steps(), *investigator_steps()])


# --- Recorrido completo --------------------------------------------------------------------------


def test_a_complete_analysis_runs_both_stages_in_order_and_is_persisted() -> None:
    rig = happy()

    detail = rig.analyze()

    assert (detail.status, detail.status_reason) == ("completed", None)
    assert (detail.triage.status, detail.investigation.status) == ("completed", "completed")
    assert rig.provider.remaining == 0  # ni una llamada de más ni de menos
    agents = [r.output_schema.name for r in rig.provider.requests]
    assert agents == ["triage_output"] * 3 + ["investigator_output"] * 3
    row = rig.store.only()
    assert (row.status, row.triage_status, row.investigation_status) == (
        "completed",
        "completed",
        "completed",
    )
    assert row.triage_result is not None and row.triage_result["team"]["value"] == "Network Support"
    assert row.has_valid_team_proposal is True
    assert row.evidence_situation == "relevant_with_resolutions"
    assert row.investigation_result is not None
    assert row.investigation_result["evidence_level"] == "sufficient"
    assert row.catalog_sha256 is not None and len(row.catalog_sha256) == 64


def test_the_validated_triage_is_persisted_before_the_investigation_starts() -> None:
    rig = happy()

    rig.analyze()

    events = rig.store.events
    assert events.index("finish_stage:triage") < events.index("start_stage:investigator")
    assert events.index("start_stage:triage") < events.index("finish_stage:triage")
    assert events[-1] == "finish_analysis"


def test_metrics_sources_and_traces_are_persisted() -> None:
    rig = happy()

    detail = rig.analyze()

    row = rig.store.only()
    assert (detail.input_tokens, detail.output_tokens) == (600, 300)
    assert (row.input_tokens, row.output_tokens) == (600, 300)
    assert row.estimated_cost_usd is None  # sin precios configurados
    triage_stage, investigator_stage = row.stages["triage"], row.stages["investigator"]
    assert triage_stage.record is not None and investigator_stage.record is not None
    assert (triage_stage.record.input_tokens, triage_stage.record.iterations) == (300, 3)
    assert len(investigator_stage.record.llm_calls) == 3
    assert investigator_stage.record.model_returned == "gpt-6-luna-fake"
    assert {agent for agent, _ in row.tool_calls} == {"triage", "investigator"}
    assert (
        len(row.tool_calls) == 4
    )  # Triage: búsqueda y catálogo; Investigador: búsqueda y resoluciones
    assert set(row.precedent_sources) == {11, 12}
    assert row.precedent_sources[11].delivered_to == ("investigator", "triage")
    (resolution,) = row.resolution_sources.values()
    assert (resolution.resolution_id, resolution.delivered_to) == (5, ("investigator",))
    assert row.outcome is not None
    assert row.outcome.relevance == {11: "relevant", 12: "not_relevant"}
    assert row.outcome.cited_ticket_ids == {11}
    assert row.outcome.cited_resolution_version_ids == {51}


def test_the_detail_exposes_sources_with_provenance_and_citations() -> None:
    detail = happy().analyze()

    by_kind = {(s.source_kind, s.ticket_id, s.resolution_id): s for s in detail.sources}
    assert set(by_kind) == {("precedent", 11, None), ("precedent", 12, None), ("resolution", 11, 5)}
    resolution = by_kind[("resolution", 11, 5)]
    assert (resolution.provenance, resolution.validation_status, resolution.origin) == (
        "imported",
        "not_validated_by_technician",
        "imported",
    )
    assert resolution.cited is True and by_kind[("precedent", 12, None)].cited is False
    assert by_kind[("precedent", 12, None)].relevance == "not_relevant"


def test_the_configuration_versions_and_fingerprints_are_captured_per_agent() -> None:
    rig = happy()

    rig.analyze()

    row = rig.store.only()
    snapshot = row.config_snapshot
    assert snapshot["triage"]["model"] == snapshot["investigator"]["model"] == "gpt-6-luna"
    assert snapshot["triage"]["reasoning_effort"] == "low"
    assert snapshot["triage"]["limits"]["timeout_seconds"] == 45
    assert snapshot["investigator"]["limits"]["timeout_seconds"] == 75
    assert len(snapshot["triage"]["prompt_version"]) == 12
    assert snapshot["triage"]["prompt_version"] != snapshot["investigator"]["prompt_version"]
    assert snapshot["analysis_timeout_seconds"] == 120
    assert (
        snapshot["embedding_model"] == "fake-embedding" and snapshot["app_version"] == "0.0.0-test"
    )
    assert snapshot["top_k"] == {"default": 5, "max": 10}
    assert (row.ticket_fingerprint, row.history_fingerprint) == ("f" * 64, "h" * 64)
    assert row.requested_by_user_id == 1
    stage = row.stages["investigator"].start
    assert stage.prompt_version == snapshot["investigator"]["prompt_version"]
    assert [s["section"] for s in stage.context_composition][:2] == [
        "instrucciones",
        "herramientas_y_limites",
    ]


def test_the_triage_context_has_no_investigation_data_and_vice_versa() -> None:
    rig = happy()

    rig.analyze()

    (first, *_), (second, *_) = requests_of(rig, "triage"), requests_of(rig, "investigator")
    assert set(untrusted(first)) == {"ticket", "catalog"}
    assert set(untrusted(second)) == {"ticket", "triage"}
    assert untrusted(second)["triage"] == {
        "summary": "La VPN corporativa no conecta.",
        "category": "Red",
    }
    assert [t.name for t in second.tools] == [
        "get_ticket",
        "get_ticket_history",
        "get_ticket_resolutions",
        "search_similar_tickets",
    ]


def test_each_agent_gets_its_own_model_and_limits() -> None:
    rig = OrchestratorRig(
        [*triage_steps(), *investigator_steps()],
        triage_llm_model="modelo-triage",
        investigator_llm_model="modelo-investigador",
        investigator_llm_reasoning_effort="medium",
    )

    rig.analyze()

    triage, investigator = requests_of(rig, "triage")[0], requests_of(rig, "investigator")[0]
    assert (triage.model, triage.reasoning_effort) == ("modelo-triage", "low")
    assert (investigator.model, investigator.reasoning_effort) == ("modelo-investigador", "medium")
    assert (triage.max_output_tokens, investigator.max_output_tokens) == (2000, 3000)


# --- Triage que falla o agota su presupuesto: el Investigador actúa igualmente -----------------


def test_a_failed_triage_does_not_stop_the_investigator_and_gives_it_no_triage_result() -> None:
    rig = OrchestratorRig([failure(UNAVAILABLE), failure(UNAVAILABLE), *investigator_steps()])

    detail = rig.analyze()

    assert (detail.status, detail.status_reason) == ("partially_completed", "llm_unavailable")
    assert (detail.triage.status, detail.triage.reason) == ("failed", "llm_unavailable")
    assert detail.investigation.status == "completed"
    assert detail.triage_result is None and detail.has_valid_team_proposal is False
    (request, *_) = requests_of(rig, "investigator")
    assert set(untrusted(request)) == {"ticket"}  # sin resultado de Triage


def test_a_triage_that_exhausts_its_iterations_still_lets_the_investigator_run() -> None:
    steps = [tool_call("get_catalog", call_id=f"c{n}") for n in range(4)]
    rig = OrchestratorRig([*steps, *investigator_steps()])

    detail = rig.analyze()

    assert (detail.triage.status, detail.triage.reason) == ("limit_reached", "max_iterations")
    assert detail.investigation.status == "completed"
    assert (detail.status, detail.status_reason) == ("partially_completed", "max_iterations")
    assert rig.provider.remaining == 0


def test_an_invalid_triage_result_is_never_given_to_the_investigator() -> None:
    invented = triage_output(team={"value": "Equipo Fantasma", "justification": "Me lo invento."})
    rig = OrchestratorRig([*triage_steps(invented), final_output(invented), *investigator_steps()])

    detail = rig.analyze()

    assert (detail.triage.status, detail.triage.reason) == ("failed", "invalid_output")
    assert detail.triage_result is None
    assert rig.store.only().triage_result is None
    (request, *_) = requests_of(rig, "investigator")
    assert "triage" not in untrusted(request)
    assert detail.status == "partially_completed"


def test_a_triage_with_insufficient_information_is_completed_and_shared_with_its_reasons() -> None:
    nulls = {"value": None, "justification": "No hay base suficiente."}
    insufficient = triage_output(
        category=nulls,
        priority=nulls,
        team=nulls,
        precedent_ticket_ids=[],
        uncertainties=["El ticket no describe el síntoma."],
    )
    rig = OrchestratorRig([*triage_steps(insufficient), *investigator_steps()])

    detail = rig.analyze()

    assert detail.triage.status == "completed" and detail.has_valid_team_proposal is False
    assert detail.status == "completed"
    (request, *_) = requests_of(rig, "investigator")
    assert untrusted(request)["triage"]["category"] is None


# --- Investigador que falla: se conserva el triage validado -----------------------------------


def test_a_failed_investigation_keeps_the_validated_triage() -> None:
    rig = OrchestratorRig([*triage_steps(), failure(UNAVAILABLE), failure(UNAVAILABLE)])

    detail = rig.analyze()

    assert (detail.status, detail.status_reason) == ("partially_completed", "llm_unavailable")
    assert detail.triage.status == "completed" and detail.triage_result is not None
    assert (detail.investigation.status, detail.investigation.reason) == (
        "failed",
        "llm_unavailable",
    )
    row = rig.store.only()
    assert row.triage_result is not None and row.investigation_result is None
    assert row.evidence_situation is None
    record = row.stages["investigator"].record
    assert record is not None and [c["error_code"] for c in record.llm_calls] == [
        "llm_timeout",
        "llm_timeout",
    ]


def test_incomplete_evidence_fails_the_investigation_without_inventing_a_situation() -> None:
    no_search = [
        tool_call("get_ticket", {"ticket_id": ANALYZED}, call_id="g1"),
        final_output(investigator_output(precedents=[])),
        final_output(investigator_output(precedents=[])),
    ]
    rig = OrchestratorRig([*triage_steps(), *no_search])

    detail = rig.analyze()

    assert (detail.investigation.status, detail.investigation.reason) == (
        "failed",
        "incomplete_evidence",
    )
    assert detail.evidence_situation is None
    assert rig.store.only().investigation_result is None
    assert detail.status == "partially_completed"


def test_an_investigation_with_insufficient_evidence_completes_with_its_situation() -> None:
    rig = OrchestratorRig(
        [
            *triage_steps(),
            tool_call("search_similar_tickets", SEARCH, call_id="i-search"),
            final_output(
                investigator_output(
                    precedents=[],
                    possible_causes=[],
                    steps=[],
                    insufficient_evidence_explanation="No hay antecedentes.",
                )
            ),
        ]
    )
    rig.retrieval.results = []

    detail = rig.analyze()

    assert detail.status == "completed"
    assert detail.evidence_situation == "no_results"
    assert detail.investigation_result is not None
    assert detail.investigation_result["evidence_level"] == "insufficient"
    assert detail.investigation_result["steps"] == []


# --- Estado global --------------------------------------------------------------------------


def test_no_completed_stage_is_failed_with_the_first_reason() -> None:
    rig = OrchestratorRig([failure(UNAVAILABLE)] * 4)

    detail = rig.analyze()

    assert (detail.status, detail.status_reason) == ("failed", "llm_unavailable")
    assert (detail.triage.status, detail.investigation.status) == ("failed", "failed")


def test_the_global_deadline_exhausted_by_the_triage_limits_the_analysis() -> None:
    rig = OrchestratorRig(
        [tool_call("get_catalog", call_id="c1", elapse=125)],
        analysis_timeout_seconds=120,
    )

    detail = rig.analyze()

    assert (detail.triage.status, detail.triage.reason) == ("limit_reached", "analysis_timeout")
    assert (detail.investigation.status, detail.investigation.reason) == (
        "limit_reached",
        "analysis_timeout",
    )
    assert (detail.status, detail.status_reason) == ("limit_reached", "analysis_timeout")
    assert rig.provider.calls == 1  # el Investigador no llamó al modelo: sin plazo


def test_a_stage_timeout_of_the_investigator_is_a_partial_not_a_global_limit() -> None:
    rig = OrchestratorRig([*triage_steps(), tool_call("search_similar_tickets", SEARCH, elapse=80)])

    detail = rig.analyze()

    assert (detail.investigation.status, detail.investigation.reason) == (
        "limit_reached",
        "stage_timeout",
    )
    assert (detail.status, detail.status_reason) == ("partially_completed", "stage_timeout")


# --- Ticket sin texto útil -----------------------------------------------------------------------


def test_a_ticket_without_useful_text_after_protection_skips_the_investigator() -> None:
    rig = OrchestratorRig(triage_steps())
    rig.tickets.short_description = "[EMAIL]"
    rig.tickets.description = "[EMAIL] [SECRET:password] ***"
    rig.tickets.history_contents = []

    detail = rig.analyze()

    assert (detail.investigation.status, detail.investigation.reason) == (
        "skipped",
        "insufficient_ticket_text",
    )
    assert rig.provider.calls == 3  # solo el Triage llamó al modelo
    assert detail.status == "partially_completed"
    assert "start_stage:investigator" not in rig.store.events


# --- Fallos de datos y de persistencia -------------------------------------------------------


def test_a_catalog_read_failure_fails_the_triage_and_the_investigator_still_acts() -> None:
    rig = OrchestratorRig(investigator_steps())
    rig.catalog.error = OperationalError("SELECT", {}, Exception("boom"))

    detail = rig.analyze()

    assert (detail.triage.status, detail.triage.reason) == ("failed", "database_error")
    assert detail.investigation.status == "completed"
    assert "start_stage:triage" not in rig.store.events  # sin etapa: no hubo agente


def test_a_persistence_failure_ends_the_analysis_failed_and_keeps_what_was_validated() -> None:
    rig = OrchestratorRig([*triage_steps(), *investigator_steps()])
    rig.store.fail_on("finish_stage:investigator", OperationalError("UPDATE", {}, Exception("x")))

    detail = rig.analyze()

    assert (detail.status, detail.status_reason) == ("failed", "database_error")
    row = rig.store.only()
    assert (row.status, row.status_reason) == ("failed", "database_error")
    assert row.triage_status == "completed" and row.triage_result is not None
    # La etapa que no pudo persistirse no queda «running» en un análisis terminado.
    assert (row.investigation_status, row.investigation_reason) == ("failed", "database_error")
    assert (detail.investigation.status, detail.investigation.reason) == (
        "failed",
        "database_error",
    )


# --- Concurrencia y ejecuciones obsoletas ---------------------------------------------------


def test_only_one_running_analysis_per_ticket_and_no_model_call_for_the_second() -> None:
    rig = happy()
    rig.store.create_analysis(ANALYZED, 1, requested_at=datetime.now(UTC), config_snapshot={})

    with pytest.raises(AnalysisInProgress) as raised:
        rig.analyze()

    assert raised.value.analysis_id == 1
    assert rig.provider.calls == 0


def test_an_execution_that_lost_ownership_stops_writing_and_calling_the_model() -> None:
    rig = happy()
    original = rig.provider.generate

    def interrupt_after_the_triage(request: LLMRequest) -> Any:
        if request.output_schema.name == "investigator_output":
            rig.store.interrupt(1)
        return original(request)

    rig.provider.generate = interrupt_after_the_triage  # type: ignore[method-assign]

    with pytest.raises(StaleExecution):
        rig.analyze()

    row = rig.store.only()
    assert (row.status, row.status_reason) == ("failed", "interrupted")
    assert row.triage_status == "completed" and row.triage_result is not None
    assert row.investigation_result is None
    assert rig.provider.calls == 4  # triage (3) + la primera llamada del Investigador


def test_an_unknown_ticket_creates_nothing_and_calls_no_model() -> None:
    rig = happy()
    rig.store.missing_tickets.add(ANALYZED)

    with pytest.raises(TicketNotFound):
        rig.analyze()

    assert rig.store.analyses == {} and rig.provider.calls == 0


# --- Sin llamadas adicionales, sin datos sensibles en la traza --------------------------------


def test_an_unscripted_model_call_is_detected_and_the_analysis_is_closed() -> None:
    rig = OrchestratorRig(triage_steps())

    with pytest.raises(ScriptExhausted):
        rig.analyze()

    row = rig.store.only()
    assert (row.status, row.status_reason) == ("failed", "internal_error")
    assert row.triage_status == "completed"  # lo validado se conserva


def test_persisted_traces_hold_no_ticket_text_or_tool_results() -> None:
    rig = happy()
    rig.tickets.description = "No conecta la VPN. Contacto SECRETO-TEXTO-0001"
    rig.tickets.history_contents = ["HISTORIAL-TEXTO-0003"]
    rig.retrieval.results = [similar(11, excerpt="EXTRACTO-TEXTO-0002"), similar(12)]
    rig.resolutions.by_ticket[11] = [resolution_view(5, solution_text="RESOLUCION-TEXTO-0004")]

    rig.analyze()

    traces = rig.store.trace_dump()
    for text in (
        "SECRETO-TEXTO-0001",
        "EXTRACTO-TEXTO-0002",
        "RESOLUCION-TEXTO-0004",
        "La VPN corporativa",
        "Reinstalar",
    ):
        assert text not in traces
    assert "get_ticket_resolutions" in traces  # sí el nombre de la herramienta y sus códigos


# --- Aislamiento de capas -------------------------------------------------------------------


def test_the_orchestrator_has_no_database_or_ticket_write_path() -> None:
    source = (SRC / "orchestration" / "orchestrator.py").read_text(encoding="utf-8")

    assert "db.models" not in source
    assert "sessionmaker" not in source and "session_factory" not in source
    assert "ingestion" not in source
