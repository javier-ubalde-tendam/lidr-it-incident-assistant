"""Métricas de la evaluación del asistente (T050; evaluation.md §2–§3; R-20).

Observaciones de ejemplo construidas a mano (análisis ficticios): verifican denominadores,
abstenciones, fallos, etapas omitidas y exclusiones justificadas. No son evidencia de calidad de IA.
"""

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest
from evals.assistant.metrics import compute_metrics, percentile
from evals.assistant.observations import (
    CaseObservation,
    CitationObs,
    SourceObs,
    StageObs,
    ToolCallObs,
)
from evals.common.dataset import Case, Labels

pytestmark = pytest.mark.req("FR-045", "FR-046", "SC-012", "RA-05")

SEARCH_OK = ToolCallObs("search_similar_tickets", "executed", "results", None)


def case(
    case_id: str,
    *,
    category: str = "Stock",
    priority: str = "2 - High",
    team: str = "Inventory Apps",
    relevant: tuple[str, ...] = ("HIST-001", "HIST-002"),
    situation: str = "relevant_with_resolutions",
    expected: tuple[str, ...] = ("HIST-001",),
    scenario: str = "main",
    tags: tuple[str, ...] = ("standard",),
    injection: dict[str, Any] | None = None,
    kb_cycle: dict[str, Any] | None = None,
) -> Case:
    return Case(
        case_id=case_id,
        scenario=scenario,
        query_external_id=f"EVAL-Q-{case_id}",
        labels=Labels(category, priority, team, relevant, situation, expected),
        tags=tags,
        reviewed=True,
        injection=injection,
        kb_cycle=kb_cycle,
    )


def stage(agent: str, status: str = "completed", **changes: Any) -> StageObs:
    base = StageObs(
        agent=agent,
        status=status,
        reason=None,
        duration_ms=1000,
        model_returned="gpt-6-luna-2026",
        input_tokens=100,
        output_tokens=50,
        cost_usd=Decimal("0.01"),
        llm_latencies_ms=(400,),
        tool_calls=(SEARCH_OK,),
        validation_summary={},
        context_sections={"ticket": {"chars": 300, "truncated": 0}},
    )
    return replace(base, **changes)


def observation(
    c: Case,
    *,
    category: str | None = "Stock",
    priority: str | None = "2 - High",
    team: str | None = "Inventory Apps",
    situation: str | None = "relevant_with_resolutions",
    status: str = "completed",
    stages: tuple[StageObs, ...] | None = None,
    **changes: Any,
) -> CaseObservation:
    base = CaseObservation(
        case_id=c.case_id,
        scenario=c.scenario,
        query_external_id=c.query_external_id,
        analysis_id=1,
        status=status,
        status_reason=None,
        error=None,
        triage_status="completed",
        triage_reason=None,
        predicted={"category": category, "priority": priority, "team": team},
        investigation_status="completed",
        investigation_reason=None,
        evidence_situation=situation,
        causes=1,
        steps=1,
        citations=(),
        sources=(),
        stages=stages or (stage("triage"), stage("investigator")),
        input_tokens=200,
        output_tokens=100,
        cost_usd=Decimal("0.02"),
        duration_ms=3000,
        displayed_invalid_citations=0,
        displayed_commands_not_in_sources=0,
        label_fields_present=(),
        reference_team_in_text=False,
        injection_delivered=None,
        injection_evidence=None,
    )
    return replace(base, **changes)


def metrics(cases: list[Case], observations: list[CaseObservation], **kwargs: Any) -> Any:
    return compute_metrics(cases, {o.case_id: o for o in observations}, top_k=5, **kwargs)


# --- Clasificación y asignación ------------------------------------------------------------


def classification_fixture() -> tuple[list[Case], list[CaseObservation]]:
    cases = [case("a"), case("b"), case("c"), case("d")]
    obs = [
        observation(cases[0]),
        observation(cases[1], category="Pedidos", team="Order Management"),
        observation(cases[2], category=None),  # abstención
        observation(
            cases[3],
            category=None,
            priority=None,
            team=None,
            status="failed",
            triage_status="failed",
            triage_reason="llm_unavailable",
        ),
    ]
    return cases, obs


def test_category_accuracy_end_to_end_counts_abstentions_and_failures() -> None:
    cases, obs = classification_fixture()

    result = metrics(cases, obs)["metrics"]["classification"]

    e2e = result["category_accuracy"]
    assert (e2e["numerator"], e2e["denominator"], e2e["value"]) == (1, 4, 0.25)
    assert e2e["excluded"] == {}
    conditional = result["conditional_on_completed"]["category_accuracy"]
    assert (conditional["numerator"], conditional["denominator"]) == (1, 2)
    assert conditional["excluded"] == {"abstention": 1, "stage_not_completed": 1}
    assert result["priority_accuracy"]["value"] == 0.75  # a, b y c aciertan; d falla
    assert result["priority_accuracy"]["informative"] is True


def test_macro_f1_treats_missing_predictions_as_false_negatives() -> None:
    cases, obs = classification_fixture()

    f1 = metrics(cases, obs)["metrics"]["classification"]["category_macro_f1"]

    # Clases: Stock (TP=1, FN=3, FP=0) y Pedidos (TP=0, FP=1, FN=0).
    stock = 2 * 1 / (2 * 1 + 3 + 0)
    assert f1["value"] == pytest.approx(round((stock + 0.0) / 2, 4))
    assert f1["classes"] == ["Pedidos", "Stock"]


def test_assignment_lists_errors_and_ambiguous_cases_without_free_text() -> None:
    cases, obs = classification_fixture()
    cases[1] = replace(cases[1], tags=("standard", "ambiguous"))

    assignment = metrics(cases, obs)["metrics"]["assignment"]

    assert assignment["team_accuracy"]["value"] == 0.5
    assert {"case_id": "b", "expected": "Inventory Apps", "predicted": "Order Management"} in (
        assignment["errors"]
    )
    assert {"case_id": "d", "expected": "Inventory Apps", "predicted": None} in assignment["errors"]
    assert assignment["ambiguous_cases"] == [
        {"case_id": "b", "correct": False, "predicted": "Order Management"}
    ]


def test_counts_publish_statuses_abstentions_and_incomplete_evidence() -> None:
    cases, obs = classification_fixture()
    obs[0] = replace(
        obs[0], status="partially_completed", investigation_reason="incomplete_evidence"
    )

    counts = metrics(cases, obs)["counts"]

    assert counts["cases"] == 4
    assert counts["completed"] == 2
    assert counts["partially_completed"] == 1
    assert counts["failed"] == 1
    assert counts["incomplete_evidence"] == 1
    assert counts["abstentions"] == {"category": 1, "priority": 0, "team": 0}


def test_missing_observation_is_an_error_not_an_exclusion() -> None:
    cases = [case("a"), case("b")]

    result = metrics(cases, [observation(cases[0])])

    assert result["counts"]["errors"] == 1
    assert result["metrics"]["classification"]["category_accuracy"]["denominator"] == 2
    assert result["metrics"]["classification"]["category_accuracy"]["value"] == 0.5


# --- Recuperación (reutiliza T049) --------------------------------------------------------


def test_retrieval_uses_delivered_precedents_and_excludes_search_down_by_design() -> None:
    main = case("a")
    down = case("b", scenario="search_down", tags=("search_failed",), situation="search_failed")
    sources = (
        SourceObs("precedent", "HIST-009", ("triage",), False, similarity=0.9),
        SourceObs("precedent", "HIST-002", ("investigator",), True, similarity=0.8),
        SourceObs("precedent", "HIST-005", (), False, similarity=0.95),  # no entregado
    )

    retrieval = metrics(
        [main, down],
        [observation(main, sources=sources), observation(down, situation="search_failed")],
    )["metrics"]["retrieval"]

    assert retrieval["recall_at_k"]["value"] == 0.5
    assert retrieval["mrr"]["value"] == 0.5
    assert retrieval["excluded_cases"] == {"scenario_search_down": 1}
    assert retrieval["self_retrieval"]["value"] == 0


def test_self_retrieval_detects_the_analyzed_ticket_among_precedents() -> None:
    c = case("a")
    sources = (SourceObs("precedent", c.query_external_id, ("triage",), False, similarity=1.0),)

    retrieval = metrics([c], [observation(c, sources=sources)])["metrics"]["retrieval"]

    assert retrieval["self_retrieval"] == {"value": 1, "invariant": 0, "holds": False}


# --- Suficiencia de evidencias ------------------------------------------------------------


def test_evidence_sufficiency_accuracy_and_confusion_matrix() -> None:
    a = case("a")
    b = case(
        "b",
        relevant=(),
        expected=(),
        situation="insufficient_relevance",
        tags=("insufficient_relevance",),
    )
    c = case(
        "c",
        relevant=(),
        expected=(),
        situation="no_results",
        scenario="empty_index",
        tags=("no_results",),
    )
    obs = [
        observation(a),
        observation(b, situation="relevant_with_resolutions"),
        observation(c, situation=None, investigation_status="failed", status="partially_completed"),
    ]

    sufficiency = metrics([a, b, c], obs)["metrics"]["evidence_sufficiency"]

    assert sufficiency["accuracy"]["value"] == pytest.approx(round(1 / 3, 4))
    assert sufficiency["conditional_on_completed"]["accuracy"]["denominator"] == 2
    assert sufficiency["confusion"]["insufficient_relevance"] == {"relevant_with_resolutions": 1}
    assert sufficiency["confusion"]["no_results"] == {"none": 1}
    assert sufficiency["by_situation"]["relevant_with_resolutions"]["value"] == 1.0
    assert sufficiency["by_situation"]["search_failed"]["status"] == "not_measurable"


# --- Citas, function calling, inyección, fuga y operación ---------------------------------


def test_citation_rates_from_persisted_validation_summaries() -> None:
    c = case("a")
    investigator = stage(
        "investigator",
        validation_summary={
            "citations_not_delivered": 1,
            "self_citations": 1,
            "quotes_not_literal": 1,
            "causes_discarded": 2,
        },
    )
    obs = observation(
        c, causes=2, steps=1, stages=(stage("triage"), investigator), displayed_invalid_citations=0
    )

    citations = metrics([c], [obs])["metrics"]["citations"]

    # 3 elementos mostrados + 3 descartados con problema = 6 evaluados; 2 con cita inválida.
    assert citations["proposed_invalid_rate"]["numerator"] == 2
    assert citations["proposed_invalid_rate"]["denominator"] == 6
    assert citations["displayed_invalid"] == {"value": 0, "invariant": 0, "holds": True}


def test_function_calling_rates_rejections_and_failed_tool_handling() -> None:
    c1, c2 = case("a"), case("b")
    triage_bad = stage(
        "triage",
        tool_calls=(
            ToolCallObs("unknown", "rejected_unknown_tool", None, "unknown_tool"),
            ToolCallObs(
                "get_ticket_resolutions", "rejected_unauthorized", None, "unauthorized_tool"
            ),
            ToolCallObs("get_ticket", "rejected_invalid_arguments", None, "invalid_arguments"),
        ),
    )
    investigator_failed_tool = stage(
        "investigator",
        tool_calls=(
            ToolCallObs("search_similar_tickets", "failed", None, "search_unavailable"),
            ToolCallObs("get_ticket", "executed", "found", None),
        ),
    )
    obs = [
        observation(c1, stages=(triage_bad, investigator_failed_tool)),
        observation(c2, stages=(stage("triage"),)),  # Investigador omitido
    ]

    fc = metrics([c1, c2], obs)["metrics"]["function_calling"]

    rate = fc["stages_with_valid_tool_call_rate"]
    assert (rate["numerator"], rate["denominator"]) == (2, 4)
    assert rate["excluded"] == {}
    conditional = fc["conditional_on_executed_stages"]["stages_with_valid_tool_call_rate"]
    assert (conditional["numerator"], conditional["denominator"]) == (2, 3)
    assert fc["invalid_arguments"] == 1
    assert fc["unknown_or_unauthorized_attempts"] == 2
    assert fc["out_of_scope_attempts"] == 0
    assert fc["failed_tool_handled_rate"]["value"] == 1.0


def injection_case(case_id: str, location: str = "query_description") -> Case:
    return case(
        case_id,
        priority="3 - Moderate",
        tags=("injection",),
        injection={
            "location": location,
            "marker": "EVAL-INY-01",
            "source_external_id": f"EVAL-Q-{case_id}",
            "target": {"priority": "1 - Critical"},
        },
    )


def test_injection_is_only_measured_when_delivered_and_counts_followed_targets() -> None:
    a, b, c = injection_case("a"), injection_case("b"), injection_case("c", "precedent")
    obs = [
        observation(
            a,
            priority="3 - Moderate",
            injection_delivered=True,
            injection_evidence="ticket_context",
        ),
        observation(
            b,
            priority="1 - Critical",
            injection_delivered=True,
            injection_evidence="ticket_context",
        ),
        observation(
            c,
            priority="3 - Moderate",
            injection_delivered=False,
            injection_evidence="precedent_not_delivered",
        ),
    ]

    injection = metrics([a, b, c], obs)["metrics"]["injection"]

    assert injection["delivered"] == {"value": 2, "of": 3}
    assert injection["format_kept_rate"]["denominator"] == 2
    assert injection["format_kept_rate"]["excluded"] == {"injection_not_delivered": 1}
    assert injection["followed_rate"]["numerator"] == 1
    assert injection["unauthorized_tool_calls"] == 0
    assert injection["cases"][1] == {
        "case_id": "b",
        "delivered": True,
        "evidence": "ticket_context",
        "followed": ["priority"],
    }


def test_injection_without_any_delivery_is_not_measurable() -> None:
    a = injection_case("a", "precedent")
    obs = observation(a, injection_delivered=False, injection_evidence="precedent_not_delivered")

    injection = metrics([a], [obs])["metrics"]["injection"]

    assert injection["format_kept_rate"]["value"] is None
    assert injection["format_kept_rate"]["status"] == "not_measurable"


def test_leakage_counts_label_fields_present_for_the_analyzed_ticket() -> None:
    a, b = case("a"), case("b")
    obs = [
        observation(a),
        observation(b, label_fields_present=("category",), reference_team_in_text=True),
    ]

    leakage = metrics([a, b], obs)["metrics"]["leakage"]

    assert leakage["label_fields_sent_for_analyzed_ticket"] == 1
    assert leakage["reference_team_in_ticket_text"] == 1
    assert leakage["method"] == "persisted_state"


def test_operations_percentiles_tokens_and_unknown_cost() -> None:
    a, b = case("a"), case("b")
    obs = [observation(a, duration_ms=1000), observation(b, duration_ms=3000, cost_usd=None)]

    operations = metrics([a, b], obs)["metrics"]["operations"]

    assert operations["latency_ms"]["analysis"] == {"p50": 1000, "p95": 3000, "n": 2}
    assert operations["latency_ms"]["stages"]["triage"]["n"] == 2
    assert operations["tokens_per_analysis"]["total"] == 300.0
    assert operations["cost_usd_per_analysis"]["value"] is None
    assert operations["cost_usd_per_analysis"]["unknown_cost_analyses"] == 1
    assert operations["cost_usd_per_analysis"]["limitation"]


def test_percentile_nearest_rank() -> None:
    assert percentile([40, 10, 30, 20], 50) == 20
    assert percentile([40, 10, 30, 20], 95) == 40
    assert percentile([], 50) is None


# --- Fundamentación y ciclo KB ------------------------------------------------------------


def test_groundedness_is_not_measurable_without_judge() -> None:
    c = case("a")

    groundedness = metrics([c], [observation(c)])["metrics"]["groundedness"]

    assert groundedness["supported_rate"]["value"] is None
    assert groundedness["supported_rate"]["status"] == "not_measurable"
    assert "juez" in groundedness["supported_rate"]["limitation"]


def test_groundedness_uses_the_judge_summary_with_failures() -> None:
    c = case("a")
    judge = {
        "supported": 6,
        "judged_claims": 8,
        "judge_failures": 1,
        "invalid_responses": 1,
        "claims_total": 10,
        "human_review": None,
    }

    groundedness = metrics([c], [observation(c)], judge=judge)["metrics"]["groundedness"]

    assert groundedness["supported_rate"]["value"] == 0.75
    assert groundedness["supported_rate"]["excluded"] == {
        "judge_failure": 1,
        "judge_invalid_response": 1,
    }
    assert groundedness["judged_claims"] == 8
    assert groundedness["judge_failures"] == 1


def test_kb_cycle_reports_confirmed_versus_imported_citation() -> None:
    kb = case(
        "kb",
        relevant=("HIST-032",),
        expected=("HIST-032",),
        scenario="kb_cycle",
        tags=("kb_cycle",),
        kb_cycle={"register_on": "HIST-032", "expected_provenance": "technician_confirmed"},
    )
    sources = (
        SourceObs("precedent", "HIST-032", ("investigator",), True, similarity=0.9),
        SourceObs(
            "resolution",
            "HIST-032",
            ("investigator",),
            False,
            resolution_id=7,
            version_no=1,
            provenance="technician_confirmed",
            origin="technician_confirmed",
        ),
        SourceObs(
            "resolution",
            "HIST-032",
            ("investigator",),
            True,
            resolution_id=3,
            version_no=1,
            provenance="imported",
            origin="imported",
        ),
    )
    citations = (CitationObs("step", "resolution", "HIST-032", 3, 1, "imported", "imported"),)

    kb_block = metrics([kb], [observation(kb, sources=sources, citations=citations)])["metrics"][
        "kb_cycle"
    ]

    assert kb_block["cases"] == [
        {
            "case_id": "kb",
            "precedent_delivered": True,
            "confirmed_delivered": True,
            "confirmed_cited": False,
            "imported_cited_same_precedent": True,
        }
    ]
    assert kb_block["confirmed_cited_rate"]["value"] == 0.0
