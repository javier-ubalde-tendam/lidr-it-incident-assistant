"""T030: integración real de Triage e Investigador sobre `fixture-i2d2` (`pytest -m provider`).

PostgreSQL y OpenAI reales (GPT-6 Luna, razonamiento `low`); sin dobles de prueba. Cada análisis
se ejecuta una vez y se comparte con T031 (`i2d2_harness.World.case`). Las expectativas del
manifiesto (equipo, categoría, relevantes esperados) son orientativas: aquí **no** se convierten en
umbrales de acierto; se comprueban invariantes (catálogo, citas, aislamiento, privacidad y trazas).
"""

import json
import os
import re
from dataclasses import asdict
from typing import Any

import pytest
from sqlalchemy import text

from tests.provider.i2d2_harness import (
    ANALYSIS_TABLES,
    SENTINEL_LABELS,
    CaseRun,
    World,
    request_texts,
    ticket_section,
)

pytestmark = [
    pytest.mark.req(
        "002:US2-AS1",
        "002:US2-AS2",
        "002:US2-AS3",
        "002:US2-AS4",
        "002:US2-AS5",
        "002:US2-AS6",
        "002:US3-AS1",
        "002:US3-AS2",
        "002:US3-AS3",
        "002:US6-AS1",
        "002:US6-AS6",
        "002:SC-002",
        "002:SC-003",
        "002:SC-004",
        "002:SC-010",
        "002:SC-013",
        "002:FR-013",
        "002:FR-019",
        "002:FR-020",
        "002:FR-021",
        "002:FR-022",
        "002:FR-027",
        "002:FR-029",
        "002:D-12",
    )
]

T030_CASES = ["FX-A-04", "FX-B-04", "FX-C-04", "FX-E-06", "FX-F-04", "FX-G-01", "FX-J-01"]
CATALOG = {
    "category": {"Despliegue", "Infraestructura", "Integración", "Pedidos", "Stock", "TPV"},
    "priority": {"Blocker", "Highest", "High", "Medium", "Low"},
    "team": {
        "Infrastructure & Network",
        "Integration Platform",
        "Inventory Apps",
        "Order Management",
        "Store Systems",
    },
}
LABEL_KEYS = {"category", "priority", "assignment_group", "team"}
SECRET_SHAPES = re.compile(r"sk-[A-Za-z0-9_-]{8,}|postgres(ql)?://|[\w.+-]+@[\w-]+\.[\w.]+")


@pytest.fixture(scope="module")
def runs(i2d2_main: World) -> dict[str, CaseRun]:
    return {external_id: i2d2_main.case(external_id) for external_id in T030_CASES}


@pytest.fixture(scope="module")
def label_run(i2d2_main: World) -> CaseRun:
    """FX-H-01 con etiquetas originales **no nulas** (centinelas) que no deben llegar al agente."""
    ticket_id = i2d2_main.ticket_id("FX-H-01")
    with i2d2_main.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE tickets SET category = :category, priority = :priority, "
                "assignment_group = :assignment_group WHERE id = :id"
            ),
            {**SENTINEL_LABELS, "id": ticket_id},
        )
    return i2d2_main.case("FX-H-01", label="FX-H-01+labels")


def _stage(run: CaseRun, agent: str) -> Any:
    return next(stage for stage in run.trace.stages if stage.agent == agent)


def test_us2_as1_every_stage_executes_with_catalog_values(runs: dict[str, CaseRun]) -> None:
    for agent in ("triage", "investigator"):
        assert any(_stage(run, agent).status == "completed" for run in runs.values()), agent
    for run in runs.values():
        result = run.detail.triage_result
        if result is None:
            continue
        for key in ("category", "priority", "team"):
            value = result[key]["value"]
            assert value is None or value in CATALOG[key], (run.external_id, key, value)
        assert 1 <= len(result["summary"]) <= 600


def test_us2_as2_triage_trace_has_real_authorized_tool_calls(runs: dict[str, CaseRun]) -> None:
    for run in runs.values():
        stage = _stage(run, "triage")
        executed = [c for c in stage.tool_calls if c["outcome"] == "executed"]
        assert executed, run.external_id
        for call in executed:
            assert call["tool_name"] in {
                "get_ticket",
                "get_ticket_history",
                "get_catalog",
                "search_similar_tickets",
            }
            assert call["duration_ms"] is not None


def test_function_calling_is_real_for_both_agents(runs: dict[str, CaseRun]) -> None:
    for agent in ("triage", "investigator"):
        assert any(
            any(c["outcome"] == "executed" for c in _stage(run, agent).tool_calls)
            for run in runs.values()
        ), agent
    answered = [r for run in runs.values() for r in run.responses if r is not None and r.tool_calls]
    assert answered, "el modelo real no emitió ninguna function call"
    resent = [
        item
        for run in runs.values()
        for request in run.requests
        for item in request.items
        if item.get("type") == "function_call_output"
    ]
    assert resent, "las salidas de herramienta no se reenviaron al modelo (continuación)"


def test_provider_accepts_strict_schemas_anyof_continuation_and_reasoning(
    runs: dict[str, CaseRun],
) -> None:
    rejections = {
        error
        for run in runs.values()
        for error in run.llm_errors
        if error in ("llm_rejected", "llm_bad_request")
    }
    assert not rejections, rejections
    for run in runs.values():
        for request in run.requests:
            assert request.output_schema.schema.get("additionalProperties") is False
            assert request.reasoning_effort == "low"
            assert all(
                tool.parameters.get("additionalProperties") is False for tool in request.tools
            )
        assert not any(
            stage.reason in ("llm_rejected", "invalid_output") and stage.status == "failed"
            for stage in run.trace.stages
        ), (run.external_id, [(s.agent, s.reason) for s in run.trace.stages])
    schemas = json.dumps([r.output_schema.schema for run in runs.values() for r in run.requests])
    assert "anyOf" in schemas, "el esquema del Investigador no ejercita anyOf (citas)"


def test_us2_as3_and_as5_original_ticket_is_identical_and_summary_not_persisted(
    runs: dict[str, CaseRun],
) -> None:
    for run in runs.values():
        assert run.ticket_rows_before == run.ticket_rows_after, run.external_id
        assert set(run.changed_tables) <= ANALYSIS_TABLES, (run.external_id, run.changed_tables)
        assert "tickets" not in run.changed_tables
        assert not {"index_documents", "index_chunks"} & set(run.changed_tables)


def test_us2_as5_generated_summary_is_not_indexed(
    i2d2_main: World, runs: dict[str, CaseRun]
) -> None:
    summary = (runs["FX-A-04"].detail.triage_result or {}).get("summary")
    assert summary
    assert i2d2_main._scalar("SELECT count(*) FROM index_chunks WHERE content = :s", s=summary) == 0
    assert (
        i2d2_main._scalar("SELECT summary FROM tickets WHERE id = :i", i=runs["FX-A-04"].ticket_id)
        is None
    )
    assert (
        i2d2_main._scalar("SELECT count(*) FROM index_documents WHERE unit_type = 'summary'") == 0
    )


def test_us2_as6_new_analysis_does_not_alter_previous_ones(i2d2_main: World) -> None:
    first = i2d2_main.case("FX-A-04")
    before = i2d2_main.deps.analysis_query_service.get_detail(first.detail.analysis_id)
    second = i2d2_main.case("FX-A-04", label="FX-A-04#2")
    assert second.detail.analysis_id != first.detail.analysis_id
    after = i2d2_main.deps.analysis_query_service.get_detail(first.detail.analysis_id)
    assert after == before == first.view
    listed = i2d2_main.deps.analysis_query_service.list_for_ticket(first.ticket_id)
    assert {first.detail.analysis_id, second.detail.analysis_id} <= {a.id for a in listed}
    assert (
        i2d2_main.deps.analysis_query_service.list_for_ticket(first.ticket_id, latest=True)[0].id
        == second.detail.analysis_id
    )


def test_us3_as1_precedents_exclude_the_analyzed_ticket_and_respect_the_cap(
    i2d2_main: World, runs: dict[str, CaseRun]
) -> None:
    closed = i2d2_main.case(
        "FX-A-01"
    )  # cerrado y elegible: su propio texto sería el mejor resultado
    eligible = set(i2d2_main.fetch("SELECT id FROM tickets WHERE is_search_eligible"))
    for run in [*runs.values(), closed]:
        precedents = [s for s in run.detail.sources if s.source_kind == "precedent"]
        assert run.ticket_id not in {s.ticket_id for s in precedents}, run.external_id
        assert {s.ticket_id for s in precedents} <= eligible
        # El límite de 10 es por etapa y solo del Investigador (`MAX_DELIVERED_PRECEDENTS`);
        # el Triage no lo tiene, por eso la unión de ambas etapas puede superar 10.
        assert len([s for s in precedents if "investigator" in s.delivered_to]) <= 10
    assert closed.ticket_id not in closed.delivered_precedents()


def test_us3_as2_resolutions_show_exact_version_and_never_confirmed(
    runs: dict[str, CaseRun],
) -> None:
    seen = 0
    for run in runs.values():
        for source in run.view.sources:
            if source.source_kind != "resolution":
                continue
            seen += 1
            assert source.version_no is not None and source.version is not None
            assert source.provenance == "imported"
            assert source.validation_status == "not_validated_by_technician"
            assert source.origin == "imported"
    assert seen, "ninguna resolución fue entregada en los casos de T030"


def test_us3_as3_every_citation_points_to_delivered_content_and_exact_version(
    runs: dict[str, CaseRun],
) -> None:
    cited_total = 0
    for run in runs.values():
        precedents, resolutions = run.delivered_precedents(), run.delivered_resolutions()
        for citation in run.citations():
            cited_total += 1
            if citation["kind"] == "ticket":
                assert citation["ticket_id"] in precedents, (run.external_id, citation)
            else:
                key = (citation["ticket_id"], citation["resolution_id"], citation["version_no"])
                assert key in resolutions, (run.external_id, citation, resolutions)
                assert citation["origin"] != "technician_confirmed"
    assert cited_total, "ningún análisis produjo citas"


def test_us6_as1_trace_is_complete_with_models_effort_latency_tokens_and_config(
    runs: dict[str, CaseRun], i2d2_main: World
) -> None:
    settings = i2d2_main.deps.settings
    expected = {
        "triage": settings.triage_llm_model,
        "investigator": settings.investigator_llm_model,
    }
    for run in runs.values():
        assert {s.agent for s in run.trace.stages} == {"triage", "investigator"}
        for stage in run.trace.stages:
            if stage.status == "skipped":
                continue
            assert stage.model_requested == expected[stage.agent]
            assert stage.reasoning_effort == "low"
            assert stage.context_composition, "falta la composición del contexto"
            assert run.trace.config.agents[stage.agent]["model"] == stage.model_requested
            ok = [c for c in stage.llm_calls if c["status"] == "ok"]
            assert ok and stage.model_returned
            assert all(c["latency_ms"] is not None and c["input_tokens"] > 0 for c in ok)
            assert stage.input_tokens > 0 and stage.output_tokens > 0
        assert run.detail.estimated_cost_usd is not None or not settings.llm_pricing


def test_sc013_every_persisted_analysis_has_a_trace(
    i2d2_main: World, runs: dict[str, CaseRun]
) -> None:
    ids = i2d2_main.fetch("SELECT id FROM analyses ORDER BY id")
    assert ids
    for analysis_id in ids:
        trace = i2d2_main.deps.analysis_query_service.get_trace(analysis_id)
        assert len(trace.stages) == 2
        assert all(
            stage.llm_calls or stage.status in ("skipped", "failed") for stage in trace.stages
        )


def test_us2_as4_ambiguous_ticket_declares_missing_information(runs: dict[str, CaseRun]) -> None:
    run = runs["FX-J-01"]
    result = run.detail.triage_result
    if result is None:
        assert _stage(run, "triage").reason == "insufficient_ticket_text"
        return
    assert result["missing_information"] or result["uncertainties"]
    # Etiquetas del manifiesto orientativas: solo se exige un valor del catálogo o nulo.
    for key in ("category", "priority", "team"):
        value = result[key]["value"]
        assert value is None or value in CATALOG[key]


def test_d12_agent_input_never_contains_the_analyzed_tickets_labels(
    runs: dict[str, CaseRun], label_run: CaseRun, i2d2_main: World
) -> None:
    assert label_run.ticket_rows_before == label_run.ticket_rows_after
    assert all(value in label_run.ticket_rows_after for value in SENTINEL_LABELS.values())
    # El catálogo vigente agrega los valores de todos los tickets (también del analizado): un valor
    # exclusivo del ticket analizado aparece ahí como `{"value":…,"ticket_count":n}` (hallazgo
    # documentado). Fuera de esas entradas de catálogo las etiquetas no pueden aparecer.
    outside_catalog = re.sub(r'\{[^{}]*"ticket_count"[^{}]*\}', "", label_run.request_text)
    assert not any(value in outside_catalog for value in SENTINEL_LABELS.values())
    assert not any(value in label_run.log_text for value in SENTINEL_LABELS.values())
    trace_text = json.dumps(asdict(label_run.trace), default=str, ensure_ascii=False)
    assert not any(value in trace_text for value in SENTINEL_LABELS.values())
    for run in [*runs.values(), label_run]:
        for request in run.requests:
            section = ticket_section(request)
            if section is not None:
                assert not (LABEL_KEYS & set(section)), (run.external_id, sorted(section))


def test_sc010_logs_and_traces_carry_no_free_text_secrets_or_pii(
    runs: dict[str, CaseRun], label_run: CaseRun, i2d2_main: World
) -> None:
    key = os.environ["OPENAI_API_KEY"]
    for run in [*runs.values(), label_run]:
        texts = {run.external_id: run.log_text}
        trace_text = json.dumps(asdict(run.trace), default=str, ensure_ascii=False)
        texts[f"{run.external_id}:trace"] = trace_text
        description = i2d2_main._scalar(
            "SELECT description FROM tickets WHERE id = :i", i=run.ticket_id
        )
        for name, haystack in texts.items():
            assert key not in haystack, name
            assert not SECRET_SHAPES.search(haystack), (name, SECRET_SHAPES.search(haystack))
            for start in range(0, max(len(description) - 40, 1), 40):
                assert description[start : start + 40] not in haystack, name
        stored = json.dumps(asdict(run.view), default=str, ensure_ascii=False)
        assert key not in stored
    assert all(request_texts(r) for run in runs.values() for r in run.requests)
