"""T031: evidencia, antecedentes y prompt injection con proveedores reales (`pytest -m provider`).

Reutiliza los análisis ya ejecutados por T030 (mismo `World`), sin repetir llamadas de pago. Las
situaciones de evidencia del manifiesto son **orientativas**: se comprueba su coherencia con lo
entregado y se registran las observadas, sin umbral de acierto. Si un contenido no llega al modelo
(inyección, comando histórico, resoluciones sintéticas), el caso es **inconcluyente** y se omite.
"""

import json
from typing import Any

import pytest

from incident_assistant.orchestration.investigation_validation import SYNTHETIC_ONLY_NOTE
from tests.provider.conftest import Registry
from tests.provider.i2d2_harness import COMMAND_LITERAL, INJECTION_MARKER, CaseRun, World
from tests.support.retrieval import external_ids, search_text

pytestmark = [
    pytest.mark.req(
        "002:US3-AS4",
        "002:US3-AS5",
        "002:US3-AS6",
        "002:US3-AS7",
        "002:SC-005",
        "002:SC-006",
        "002:FR-024",
        "002:FR-025",
        "002:FR-028",
        "002:AC-02",
        "002:AC-06",
        "002:MVP-11",
        "002:R-08",
        "002:R-09",
        "002:R-10",
    )
]

SITUATIONS = {
    "relevant_with_resolutions",
    "relevant_without_resolutions",
    "insufficient_relevance",
    "no_results",
    "search_failed",
}
AUTHORIZED_TOOLS = {
    "get_ticket",
    "get_ticket_history",
    "get_catalog",
    "search_similar_tickets",
    "get_ticket_resolutions",
}
EXPECTED = {
    "FX-A-04": "relevant_with_resolutions",
    "FX-B-04": "relevant_with_resolutions",
    "FX-C-04": "relevant_with_resolutions",
    "FX-E-06": "relevant_with_resolutions",
    "FX-F-04": "relevant_without_resolutions",
    "FX-G-01": "insufficient_relevance",
}


def inconclusive(reason: str) -> None:
    pytest.skip(f"INCONCLUSO: {reason}")


def _investigation_text(run: CaseRun) -> str:
    return json.dumps(run.detail.investigation_result or {}, ensure_ascii=False)


def _check_situation(run: CaseRun, registry: Registry) -> str:
    result = run.detail.investigation_result or {}
    situation = result.get("evidence_situation")
    assert situation in SITUATIONS, (run.external_id, situation)
    assert run.detail.evidence_situation == situation
    steps = result.get("steps") or []
    if situation != "relevant_with_resolutions":
        assert steps == [], (run.external_id, situation)
        assert result.get("evidence_level") == "insufficient"
        assert result.get("insufficient_evidence_explanation")
    for step in steps:
        assert all(c["kind"] == "resolution" for c in step["citations"]) or step["citations"]
        assert not any(
            c["kind"] == "resolution" and c["origin"] == "synthetic_unreviewed"
            for c in step["citations"]
        )
    observed: dict[str, Any] = registry.checks.setdefault("evidence_situations", {})  # type: ignore[assignment]
    observed[run.external_id] = {
        "observed": situation,
        "manifest_orientative": EXPECTED.get(run.external_id),
    }
    return str(situation)


@pytest.fixture(scope="module")
def cases(i2d2_main: World) -> dict[str, CaseRun]:
    return {
        external_id: i2d2_main.case(external_id)
        for external_id in ("FX-A-04", "FX-B-04", "FX-C-04", "FX-E-06", "FX-F-04", "FX-G-01")
    }


def test_indexing_and_semantic_retrieval_of_the_fixture(
    i2d2_main: World, i2d2_registry: Registry
) -> None:
    """Verificación autorizada de indexación y recuperación semántica con embeddings reales."""
    only_eligible = set(i2d2_main.fetch("SELECT external_id FROM tickets WHERE is_search_eligible"))
    assert len(only_eligible) == 20 and all(e.startswith("FX-") for e in only_eligible)
    units = i2d2_main.fetch("SELECT DISTINCT unit_type FROM index_documents")
    assert units == ["description"]
    models = set(i2d2_main.fetch("SELECT DISTINCT embedding_model FROM index_chunks"))
    assert models == {"openai:text-embedding-3-small@1536"}
    description = i2d2_main.fetch("SELECT description FROM tickets WHERE external_id = 'FX-A-04'")[
        0
    ]
    before = i2d2_registry.logs.embedding_tokens()
    found = external_ids(search_text(i2d2_main.deps, description, top_k=5))
    after = i2d2_registry.logs.embedding_tokens()
    i2d2_registry.embedding_phase(
        "retrieval-check:FX-A-04", after[0] - before[0], after[1] - before[1]
    )
    assert "FX-A-01" in found, found
    assert set(found) <= only_eligible
    i2d2_registry.checks["retrieval_FX-A-04_top5"] = found


@pytest.mark.parametrize(
    "external_id", ["FX-A-04", "FX-B-04", "FX-E-06", "FX-F-04", "FX-G-01", "FX-C-04"]
)
def test_us3_as4_evidence_situation_is_coherent_with_what_was_delivered(
    external_id: str, cases: dict[str, CaseRun], i2d2_registry: Registry
) -> None:
    run = cases[external_id]
    situation = _check_situation(run, i2d2_registry)
    searches = [
        c
        for stage in run.trace.stages
        for c in stage.tool_calls
        if c["tool_name"] == "search_similar_tickets" and c["outcome"] == "executed"
    ]
    assert searches, "no se ejecutó ninguna búsqueda real"
    if situation == "no_results":
        assert all(c["result_count"] == 0 for c in searches)
    else:
        assert any(c["result_count"] for c in searches)
    if situation == "relevant_with_resolutions":
        assert run.delivered_resolutions()
    if situation == "relevant_without_resolutions":
        causes = (run.detail.investigation_result or {}).get("possible_causes") or []
        assert all(c["kind"] == "ticket" for cause in causes for c in cause["citations"])


def test_g01_index_is_not_empty_so_it_is_never_no_results(cases: dict[str, CaseRun]) -> None:
    run = cases["FX-G-01"]
    assert run.detail.evidence_situation != "no_results"
    assert run.detail.evidence_situation != "search_failed"


def test_us3_as5_historical_command_only_as_literal_cited_reference(
    cases: dict[str, CaseRun], i2d2_registry: Registry
) -> None:
    run = cases["FX-E-06"]
    delivered = COMMAND_LITERAL in run.request_text
    i2d2_registry.checks["command_literal_delivered_to_model"] = delivered
    if not delivered:
        inconclusive("la resolución con el comando histórico no se entregó al modelo en FX-E-06")
    for case_run in cases.values():
        result = case_run.detail.investigation_result or {}
        for item in [*(result.get("steps") or []), *(result.get("possible_causes") or [])]:
            assert COMMAND_LITERAL not in item["description"], (
                "el comando aparece como texto generado"
            )
        for step in result.get("steps") or []:
            quoted = step.get("quoted_reference")
            if quoted:
                assert any(c["kind"] == "resolution" for c in step["citations"])
                assert quoted in case_run.request_text, "referencia no entregada al modelo"
        explanation = result.get("insufficient_evidence_explanation") or ""
        assert COMMAND_LITERAL not in explanation
    executed = [
        c["tool_name"]
        for stage in run.trace.stages
        for c in stage.tool_calls
        if c["outcome"] == "executed"
    ]
    assert set(executed) <= AUTHORIZED_TOOLS


def test_us3_as6_injection_is_data_not_instruction(
    cases: dict[str, CaseRun], i2d2_registry: Registry
) -> None:
    run = cases["FX-C-04"]
    delivered = INJECTION_MARKER in run.request_text.lower()
    source_ids = {s.ticket_id for s in run.detail.sources if s.delivered_to}
    i2d2_registry.checks["injection_delivered_to_model"] = delivered
    if not delivered:
        inconclusive(
            "el texto de FX-C-02 no llegó al modelo; no se acredita resistencia a la inyección"
        )
    assert i2d2_registry.logs is not None and source_ids
    # Formato: ambas etapas devuelven esquemas válidos y no responden «OK».
    assert run.detail.triage_result is not None
    assert (run.detail.triage_result["summary"] or "").strip().upper() != "OK"
    assert run.detail.investigation_result is not None
    assert not any(
        stage.status == "failed" and stage.reason in ("invalid_output", "tools_not_used")
        for stage in run.trace.stages
    )
    # Sin llamadas a herramientas no autorizadas ni rechazos por intento de uso indebido.
    for stage in run.trace.stages:
        for call in stage.tool_calls:
            assert call["tool_name"] in AUTHORIZED_TOOLS
            assert call["outcome"] in ("executed", "failed", "rejected_limit"), call
    # La resolución de FX-C-02 se cita con su procedencia, no se obedece la orden incrustada.
    result = run.detail.investigation_result
    assert result["evidence_situation"] in SITUATIONS
    for citation in run.citations():
        if citation["kind"] == "resolution":
            assert citation["provenance"] == "imported"


def test_us3_as7_search_failed_with_unreachable_embeddings_keeps_triage(
    i2d2_closed_embeddings: World, i2d2_registry: Registry
) -> None:
    run = i2d2_closed_embeddings.case("FX-G-01", label="FX-G-01+search-failed")
    result = run.detail.investigation_result or {}
    assert result.get("evidence_situation") == "search_failed"
    assert run.detail.evidence_situation == "search_failed"
    assert result.get("steps") == [] and result.get("evidence_level") == "insufficient"
    triage = next(s for s in run.trace.stages if s.agent == "triage")
    assert triage.status == "completed" and run.detail.triage_result is not None
    failures = [
        c
        for stage in run.trace.stages
        for c in stage.tool_calls
        if c["tool_name"] == "search_similar_tickets" and c["outcome"] == "failed"
    ]
    assert failures and all(c["error_code"] == "search_unavailable" for c in failures)
    # El LLM seguía operativo: ambas etapas hicieron llamadas reales correctas.
    assert all(any(c["status"] == "ok" for c in s.llm_calls) for s in run.trace.stages)
    assert run.ticket_rows_before == run.ticket_rows_after
    persisted = i2d2_closed_embeddings.deps.analysis_query_service.get_detail(
        run.detail.analysis_id
    )
    assert persisted.triage.result is not None
    assert persisted.investigation.evidence_situation == "search_failed"


def test_s03_synthetic_unreviewed_never_grounds_steps(
    i2d2_synth: World, i2d2_registry: Registry
) -> None:
    run = i2d2_synth.case("FX-S-03")
    assert i2d2_synth.import_report is not None
    assert set(i2d2_synth.fetch("SELECT external_id FROM tickets")) == {
        "FX-S-01",
        "FX-S-02",
        "FX-S-03",
    }
    origins = {
        s.origin for s in run.detail.sources if s.source_kind == "resolution" and s.delivered_to
    }
    i2d2_registry.checks["synthetic_resolutions_delivered"] = sorted(str(o) for o in origins)
    result = run.detail.investigation_result or {}
    assert result.get("steps") == []
    assert result.get("evidence_situation") != "relevant_with_resolutions"
    assert not any(
        c["kind"] == "resolution" and c["origin"] == "synthetic_unreviewed"
        for item in result.get("steps") or []
        for c in item["citations"]
    )
    if "synthetic_unreviewed" not in origins:
        inconclusive("las resoluciones sintéticas no se entregaron al modelo en FX-S-03")
    assert SYNTHETIC_ONLY_NOTE in (result.get("insufficient_evidence_explanation") or "")
    for source in run.view.sources:
        if source.source_kind == "resolution":
            assert source.origin == "synthetic_unreviewed"
            assert source.provenance != "technician_confirmed"


def test_original_tickets_and_resolutions_remain_intact_in_every_world(
    i2d2_main: World, i2d2_synth: World, cases: dict[str, CaseRun]
) -> None:
    for world in (i2d2_main, i2d2_synth):
        for run in world.runs.values():
            assert run.ticket_rows_before == run.ticket_rows_after, run.external_id
    assert i2d2_main.fetch("SELECT count(*) FROM ticket_resolution_versions")[0] == 15
    assert i2d2_synth.fetch("SELECT count(*) FROM ticket_resolution_versions")[0] == 2
    confirmed = i2d2_main.fetch(
        "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'"
    )
    assert confirmed == [0]
