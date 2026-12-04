"""`ValidationService.validate_investigation`: P1–P4, citas y situación de evidencia (T025).

Usa el `ToolExecutor` real con servicios de lectura sustituidos para producir el `EvidenceRegistry`
y los resultados de herramientas **del Investigador** (lo recuperado, lo entregado y lo ejecutado),
y comprueba de forma determinista (R-08, R-09; agents-and-tools.md §5):

- las precondiciones P1–P4 y la clasificación de las cinco situaciones, sin confundir búsqueda sin
  resultados con búsqueda fallida, antecedente irrelevante con ausencia de resolución, resolución
  no consultada con inexistente, ni recuperada pero no entregada con evidencia disponible;
- que las citas apuntan a contenido realmente entregado al Investigador, con versión exacta y
  coherentes con la base de datos, y que la procedencia sintética no se pierde ni se presenta como
  confirmada;
- las citas literales y la heurística de comandos, con una única reparación y descarte posterior.
"""

from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from incident_assistant.agents.investigator import InvestigatorOutput
from incident_assistant.agents.spec import ValidationUnavailable
from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.orchestration.investigation_result import InvestigationResult
from incident_assistant.orchestration.validation import (
    InvestigationValidation,
    InvestigatorEvidence,
    ValidationService,
)
from tests.support.fake_tool_services import (
    confirmed_resolution,
    resolution_view,
    similar,
    synthetic_resolution,
)
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req(
    "002:FR-021",
    "002:FR-022",
    "002:FR-023",
    "002:FR-024",
    "002:FR-025",
    "SC-004",
    "SC-005",
    "SC-006",
    "US3-AS3",
    "US3-AS4",
    "US3-AS5",
    "US3-AS7",
    "AC-02",
    "KB-05",
    "002:R-08",
    "002:R-09",
)

AGENT = "investigator"


def cite_ticket(ticket_id: int) -> dict[str, Any]:
    return {"kind": "ticket", "ticket_id": ticket_id}


def cite_resolution(ticket_id: int, resolution_id: int, version_no: int = 1) -> dict[str, Any]:
    return {
        "kind": "resolution",
        "ticket_id": ticket_id,
        "resolution_id": resolution_id,
        "version_no": version_no,
    }


def verdict(ticket_id: int, relevance: str = "relevant") -> dict[str, Any]:
    return {"ticket_id": ticket_id, "relevance": relevance, "relevance_reason": "Motivo breve."}


def cause(*citations: dict[str, Any], text: str = "Posible causa.") -> dict[str, Any]:
    return {"description": text, "citations": list(citations)}


def step(
    *citations: dict[str, Any], text: str = "Aplicar el paso.", quote: str | None = None
) -> dict[str, Any]:
    return {"description": text, "citations": list(citations), "quoted_reference": quote}


def output(
    precedents: list[dict[str, Any]],
    causes: list[dict[str, Any]] | None = None,
    steps: list[dict[str, Any]] | None = None,
    explanation: str | None = None,
) -> InvestigatorOutput:
    return InvestigatorOutput.model_validate(
        {
            "precedents": precedents,
            "possible_causes": causes or [],
            "steps": steps or [],
            "insufficient_evidence_explanation": explanation,
        }
    )


class Rig:
    """El Investigador ya ejecutó (o no) sus herramientas: se valida su salida final."""

    def __init__(self) -> None:
        self.harness = Harness()
        self.harness.retrieval.results = [similar(11), similar(12)]
        self.service = ValidationService(self.harness.resolutions)  # type: ignore[arg-type]

    def search(self, *results: int, text: bool = False) -> None:
        self.harness.retrieval.results = [similar(n) for n in results]
        if text:
            self.harness.call(
                "search_similar_tickets",
                {"query_source": "text", "query_text": f"consulta {results}", "top_k": 5},
                agent=AGENT,
            )
        else:
            self.harness.search(agent=AGENT)

    def lookup(self, *ticket_ids: int) -> None:
        for ticket_id in ticket_ids:
            self.harness.resolutions_of(ticket_id)

    def validate(
        self, model_output: InvestigatorOutput, *, repairable: bool = True
    ) -> InvestigationValidation:
        evidence = InvestigatorEvidence.from_run(self.harness.run)
        return self.service.validate_investigation(
            model_output, evidence=evidence, repairable=repairable
        )

    def result(self, model_output: InvestigatorOutput) -> InvestigationResult:
        report = self.validate(model_output)
        assert report.ok, (report.reason, dict(report.summary))
        assert isinstance(report.output, InvestigationResult)
        return report.output


@pytest.fixture
def rig() -> Rig:
    return Rig()


def sufficient_rig() -> Rig:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [
        resolution_view(5, solution_text="Reiniciar el cliente.")
    ]
    rig.search(11, 12)
    rig.lookup(11)
    return rig


# --- P1: búsqueda ejecutada --------------------------------------------------------------------


def test_p1_a_search_that_was_never_executed_is_not_an_empty_search(rig: Rig) -> None:
    report = rig.validate(output([]))

    assert report.ok is False
    assert (report.reason, report.failure_reason) == ("search_not_executed", "incomplete_evidence")
    assert report.evidence_situation is None
    assert report.summary["preconditions_unmet"] == 1


def test_p1_a_rejected_search_does_not_count_as_executed(rig: Rig) -> None:
    rig.harness.call("search_similar_tickets", {"query_source": "text"}, agent=AGENT)  # inválida

    report = rig.validate(output([]))

    assert (report.ok, report.reason) == (False, "search_not_executed")


def test_p1_a_search_by_the_triage_does_not_count_for_the_investigator(rig: Rig) -> None:
    rig.harness.search(agent="triage")

    assert rig.validate(output([])).reason == "search_not_executed"


# --- Situaciones sin antecedentes ----------------------------------------------------------------


def test_a_search_without_results_is_no_results_and_never_search_failed(rig: Rig) -> None:
    rig.search()

    report = rig.validate(output([], explanation="No hay antecedentes."))

    assert report.ok and report.evidence_situation == "no_results"
    assert isinstance(report.output, InvestigationResult)
    assert report.output.evidence_level == "insufficient"


def test_a_failed_search_is_search_failed_and_never_no_results(rig: Rig) -> None:
    rig.harness.retrieval.error = EmbeddingProviderUnavailable("down")
    rig.harness.search(agent=AGENT)

    report = rig.validate(output([], explanation="La búsqueda no estuvo disponible."))

    assert report.ok and report.evidence_situation == "search_failed"


def test_a_failed_and_an_empty_search_is_search_failed(rig: Rig) -> None:
    rig.harness.retrieval.error = EmbeddingProviderUnavailable("down")
    rig.harness.search(agent=AGENT)
    rig.harness.retrieval.error = None
    rig.search(text=True)  # sin resultados

    report = rig.validate(output([], explanation="Sin datos."))

    assert report.ok and report.evidence_situation == "search_failed"


def test_a_failed_search_followed_by_a_search_with_results_is_classified_by_relevance(
    rig: Rig,
) -> None:
    rig.harness.retrieval.error = EmbeddingProviderUnavailable("down")
    rig.harness.search(agent=AGENT)
    rig.harness.retrieval.error = None
    rig.search(11, text=True)

    report = rig.validate(output([verdict(11, "not_relevant")], explanation="No aplica."))

    assert report.ok and report.evidence_situation == "insufficient_relevance"


@pytest.mark.parametrize("situation_search", ["empty", "failed"])
def test_insufficient_situations_require_an_explanation_and_no_steps(
    rig: Rig, situation_search: str
) -> None:
    if situation_search == "failed":
        rig.harness.retrieval.error = EmbeddingProviderUnavailable("down")
    else:
        rig.harness.retrieval.results = []
    rig.harness.search(agent=AGENT)

    report = rig.validate(output([]))

    assert (report.ok, report.reason, report.failure_reason) == (
        False,
        "explanation_required",
        "invalid_output",
    )


def test_steps_and_causes_are_dropped_when_there_is_nothing_to_cite(rig: Rig) -> None:
    rig.search()
    invented = output(
        [],
        causes=[cause(cite_ticket(999))],
        steps=[step(cite_resolution(999, 1))],
        explanation="Sin antecedentes.",
    )

    report = rig.validate(invented, repairable=False)

    assert report.ok and report.evidence_situation == "no_results"
    assert isinstance(report.output, InvestigationResult)
    assert (report.output.steps, report.output.possible_causes) == ([], [])
    assert report.summary["steps_discarded"] == 1 and report.summary["causes_discarded"] == 1


# --- P2: veredicto de relevancia --------------------------------------------------------------


def test_p2_every_delivered_precedent_needs_a_relevance_verdict(rig: Rig) -> None:
    rig.search(11, 12)

    report = rig.validate(output([verdict(11)]))

    assert (report.ok, report.reason, report.failure_reason) == (
        False,
        "relevance_verdicts_missing",
        "incomplete_evidence",
    )
    assert report.detail is not None and "12" in report.detail and "11" not in report.detail
    assert report.evidence_situation is None


def test_p2_contradictory_verdicts_for_the_same_precedent_are_not_a_verdict(rig: Rig) -> None:
    rig.search(11)

    report = rig.validate(output([verdict(11, "relevant"), verdict(11, "not_relevant")]))

    assert (report.ok, report.reason) == (False, "relevance_verdicts_missing")


def test_p2_repeated_identical_verdicts_collapse_and_are_counted(rig: Rig) -> None:
    rig.search(11)

    report = rig.validate(
        output([verdict(11, "not_relevant"), verdict(11, "not_relevant")], explanation="No aplica.")
    )

    assert report.ok and report.summary["duplicate_verdicts"] == 1
    assert isinstance(report.output, InvestigationResult)
    assert [p.ticket_id for p in report.output.precedents] == [11]


def test_verdicts_for_tickets_that_were_not_delivered_are_removed_and_counted(rig: Rig) -> None:
    rig.search(11)

    report = rig.validate(
        output(
            [verdict(11, "not_relevant"), verdict(777), verdict(ANALYZED)], explanation="No aplica."
        )
    )

    assert report.ok and report.summary["precedents_removed"] == 2
    assert isinstance(report.output, InvestigationResult)
    assert [p.ticket_id for p in report.output.precedents] == [11]


def test_a_precedent_delivered_only_to_the_triage_needs_no_verdict_and_cannot_be_judged(
    rig: Rig,
) -> None:
    rig.harness.retrieval.results = [similar(11), similar(12)]
    rig.harness.search(agent="triage")
    rig.search(12, text=True)

    report = rig.validate(output([verdict(12, "not_relevant"), verdict(11)], explanation="x"))

    assert report.ok and report.evidence_situation == "insufficient_relevance"
    assert report.summary["precedents_removed"] == 1


def test_all_delivered_precedents_judged_not_relevant_is_insufficient_relevance(rig: Rig) -> None:
    rig.search(11, 12)

    report = rig.validate(
        output(
            [verdict(11, "not_relevant"), verdict(12, "not_relevant")],
            explanation="Ninguno guarda relación.",
        )
    )

    assert report.ok and report.evidence_situation == "insufficient_relevance"
    assert report.relevance == {11: "not_relevant", 12: "not_relevant"}


def test_an_irrelevant_precedent_is_not_a_missing_resolution(rig: Rig) -> None:
    rig.search(11)
    rig.lookup(11)  # sin resoluciones

    report = rig.validate(output([verdict(11, "not_relevant")], explanation="No aplica."))

    assert (
        report.evidence_situation == "insufficient_relevance"
    )  # no `relevant_without_resolutions`


# --- P3 / P4 y situaciones con antecedentes relevantes -----------------------------------------


def test_relevant_precedents_whose_resolutions_exist_are_sufficient(rig: Rig) -> None:
    rig = sufficient_rig()

    result = rig.result(
        output(
            [verdict(11), verdict(12, "not_relevant")],
            causes=[cause(cite_ticket(11))],
            steps=[step(cite_resolution(11, 5))],
        )
    )

    assert (result.evidence_situation, result.evidence_level) == (
        "relevant_with_resolutions",
        "sufficient",
    )
    assert len(result.steps) == 1 and len(result.possible_causes) == 1


def test_p3_relevant_precedents_all_without_resolutions_is_relevant_without_resolutions(
    rig: Rig,
) -> None:
    rig.search(11, 12)
    rig.lookup(11, 12)  # ambos `no_resolutions`

    result = rig.result(
        output(
            [verdict(11), verdict(12, "not_relevant")],
            causes=[cause(cite_ticket(11))],
            steps=[step(cite_ticket(11))],
            explanation="Hay antecedentes relevantes pero sin resoluciones.",
        )
    )

    assert result.evidence_situation == "relevant_without_resolutions"
    assert result.steps == []  # 0 pasos atribuidos a esas fuentes
    assert [c.citations[0].ticket_id for c in result.possible_causes] == [11]  # causas permitidas


def test_p3_resolutions_not_consulted_are_never_classified_as_absent(rig: Rig) -> None:
    rig.search(11)

    report = rig.validate(output([verdict(11)], explanation="Sin resoluciones."))

    assert (report.ok, report.reason, report.failure_reason) == (
        False,
        "resolution_lookup_pending",
        "incomplete_evidence",
    )
    assert report.detail is not None and "11" in report.detail
    assert report.evidence_situation is None


def test_p3_a_failed_resolution_lookup_is_not_an_absence_of_resolutions(rig: Rig) -> None:
    rig.search(11)
    rig.harness.resolutions.error = RuntimeError("db")
    rig.lookup(11)  # `failed`

    report = rig.validate(output([verdict(11)], explanation="Sin resoluciones."))

    assert (report.ok, report.reason) == (False, "resolution_lookup_pending")


def test_p3_one_relevant_without_lookup_blocks_the_absence_classification(rig: Rig) -> None:
    rig.search(11, 12)
    rig.lookup(11)  # no_resolutions; el 12 sin consultar

    report = rig.validate(output([verdict(11), verdict(12)], explanation="Sin resoluciones."))

    assert (report.ok, report.reason) == (False, "resolution_lookup_pending")
    assert report.detail is not None and "12" in report.detail and "11" not in report.detail


def test_a_failed_precondition_is_reported_even_without_repair_budget(rig: Rig) -> None:
    rig.search(11)

    report = rig.validate(output([verdict(11)], explanation="x"), repairable=False)

    assert (report.ok, report.failure_reason) == (False, "incomplete_evidence")


def test_p4_a_step_over_a_relevant_precedent_without_a_resolution_lookup_is_dropped(
    rig: Rig,
) -> None:
    rig = sufficient_rig()  # el 11 con resoluciones consultadas; el 12 relevante sin consultar

    result = rig.result(
        output(
            [verdict(11), verdict(12)],
            steps=[step(cite_resolution(11, 5)), step(cite_ticket(12), text="Paso del 12")],
        )
    )

    assert result.evidence_situation == "relevant_with_resolutions"
    assert [s.description for s in result.steps] == ["Aplicar el paso."]
    report = rig.validate(
        output(
            [verdict(11), verdict(12)],
            steps=[step(cite_resolution(11, 5)), step(cite_ticket(12))],
        )
    )
    assert report.summary["resolution_lookup_missing"] == 1  # descartado sin reparación


def test_a_recovered_resolution_that_was_not_delivered_is_not_available_evidence(
    rig: Rig,
) -> None:
    rig.harness.resolutions.by_ticket[11] = [
        resolution_view(n, solution_text=f"Solución {n}. " + "texto " * 700) for n in (1, 2, 3)
    ]
    rig.search(11)
    rig.lookup(11)
    delivered = {d.data.resolution_id for d in rig.harness.registry.delivered_resolutions(AGENT)}
    omitted = ({1, 2, 3} - delivered).pop()

    report = rig.validate(
        output([verdict(11)], steps=[step(cite_resolution(11, omitted))]), repairable=True
    )

    assert (report.ok, report.reason) == (False, "invalid_citations")
    final = rig.validate(
        output([verdict(11)], steps=[step(cite_resolution(11, omitted))]), repairable=False
    )
    assert final.ok and final.summary["citations_not_delivered"] == 1
    assert isinstance(final.output, InvestigationResult) and final.output.steps == []


# --- Citas ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("citation", "counter"),
    [
        (cite_resolution(11, 999), "citations_not_delivered"),  # resolución inventada
        (cite_resolution(11, 5, 2), "citations_not_delivered"),  # versión no entregada
        (cite_resolution(12, 5), "citations_not_delivered"),  # resolución de otro ticket
        (cite_ticket(999), "citations_not_delivered"),  # ticket nunca entregado
        (cite_ticket(ANALYZED), "self_citations"),  # autocita
        (cite_resolution(ANALYZED, 5), "self_citations"),
    ],
)
def test_citations_that_do_not_match_delivered_content_are_repaired_once_then_dropped(
    citation: dict[str, Any], counter: str
) -> None:
    rig = sufficient_rig()
    model_output = output(
        [verdict(11), verdict(12, "not_relevant")],
        causes=[cause(cite_ticket(11)), cause(citation, text="Causa inválida")],
        steps=[step(cite_resolution(11, 5)), step(citation, text="Paso inválido")],
    )

    first = rig.validate(model_output, repairable=True)
    final = rig.validate(model_output, repairable=False)

    assert (first.ok, first.reason, first.failure_reason) == (
        False,
        "invalid_citations",
        "invalid_output",
    )
    assert first.summary[counter] == 2
    assert final.ok and final.summary[counter] == 2
    assert isinstance(final.output, InvestigationResult)
    assert [s.description for s in final.output.steps] == ["Aplicar el paso."]
    assert [c.description for c in final.output.possible_causes] == ["Posible causa."]
    assert (final.summary["steps_discarded"], final.summary["causes_discarded"]) == (1, 1)


def test_a_citation_to_a_not_relevant_precedent_is_dropped_without_repair(rig: Rig) -> None:
    rig = sufficient_rig()

    report = rig.validate(
        output(
            [verdict(11), verdict(12, "not_relevant")],
            causes=[cause(cite_ticket(11)), cause(cite_ticket(12), text="Del irrelevante")],
            steps=[step(cite_resolution(11, 5))],
        )
    )

    assert report.ok and report.summary["cites_not_relevant"] == 1
    assert isinstance(report.output, InvestigationResult)
    assert [c.description for c in report.output.possible_causes] == ["Posible causa."]


def test_a_step_must_be_backed_by_a_resolution_citation(rig: Rig) -> None:
    rig = sufficient_rig()
    only_ticket = output([verdict(11), verdict(12, "not_relevant")], steps=[step(cite_ticket(11))])

    first = rig.validate(only_ticket)
    final = rig.validate(only_ticket, repairable=False)

    assert (first.ok, first.reason) == (False, "invalid_citations")
    assert first.summary["steps_without_resolution"] == 1
    assert final.ok and isinstance(final.output, InvestigationResult) and final.output.steps == []


def test_validated_citations_carry_provenance_from_the_database_not_from_the_model(
    rig: Rig,
) -> None:
    rig.harness.resolutions.by_ticket[11] = [confirmed_resolution(1)]
    rig.harness.resolutions.by_ticket[12] = [
        resolution_view(2, solution_text="Reiniciar el servicio importado."),
        synthetic_resolution(3, solution_text="Texto sintético sin revisar."),
    ]
    rig.search(11, 12)
    rig.lookup(11, 12)

    result = rig.result(
        output(
            [verdict(11), verdict(12)],
            causes=[cause(cite_resolution(12, 3), text="Causa sintética")],
            steps=[
                step(cite_resolution(11, 1), text="Paso confirmado"),
                step(cite_resolution(12, 2), text="Paso importado"),
            ],
        )
    )

    seen = {
        s.description: (c.provenance, c.validation_status, c.source_validation_status, c.origin)
        for s in [*result.steps, *result.possible_causes]
        for c in s.citations
        if c.kind == "resolution"
    }
    assert seen == {
        "Paso confirmado": (
            "technician_confirmed",
            "technician_confirmed",
            None,
            "technician_confirmed",
        ),
        "Paso importado": ("imported", "not_validated_by_technician", None, "imported"),
        "Causa sintética": (
            "imported",
            "not_validated_by_technician",
            "synthetic_unreviewed",
            "synthetic_unreviewed",
        ),
    }


# --- Resoluciones sintéticas sin revisar: no fundamentan pasos ------------------------------------


def synthetic_rig(*, with_usable: bool = False) -> Rig:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [synthetic_resolution(3)]
    if with_usable:
        rig.harness.resolutions.by_ticket[12] = [resolution_view(6)]
    rig.search(11, 12)
    rig.lookup(11, 12)
    return rig


def test_only_synthetic_resolutions_mean_relevant_without_resolutions() -> None:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [synthetic_resolution(3)]
    rig.search(11)
    rig.lookup(11)

    result = rig.result(
        output(
            [verdict(11)],
            causes=[cause(cite_resolution(11, 3), text="Causa")],
            steps=[step(cite_resolution(11, 3))],
            explanation="No hay pasos fiables.",
        )
    )

    assert (result.evidence_situation, result.evidence_level) == (
        "relevant_without_resolutions",
        "insufficient",
    )
    assert result.steps == []
    explanation = result.insufficient_evidence_explanation or ""
    assert explanation.startswith("No hay pasos fiables.")
    assert explanation.endswith("pero no evidencia histórica utilizable.")
    assert "sintéticas" in explanation
    (citation,) = result.possible_causes[0].citations  # la procedencia sigue visible
    assert citation.kind == "resolution" and citation.origin == "synthetic_unreviewed"


def test_synthetic_only_still_requires_the_models_explanation() -> None:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [synthetic_resolution(3)]
    rig.search(11)
    rig.lookup(11)

    report = rig.validate(output([verdict(11)]))

    assert (report.ok, report.reason) == (False, "explanation_required")


def test_a_synthetic_resolution_whose_lookup_failed_is_pending_not_synthetic_only() -> None:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [synthetic_resolution(3)]
    rig.search(11)
    rig.harness.resolutions.error = RuntimeError("db")
    rig.lookup(11)

    report = rig.validate(output([verdict(11)], explanation="x"))

    assert (report.ok, report.reason) == (False, "resolution_lookup_pending")


def test_with_mixed_provenance_only_the_usable_resolutions_can_back_steps() -> None:
    rig = synthetic_rig(with_usable=True)
    model_output = output(
        [verdict(11), verdict(12)],
        steps=[
            step(cite_resolution(12, 6), text="Paso útil"),
            step(cite_resolution(11, 3), text="Paso sintético"),
            step(cite_resolution(11, 3), cite_resolution(12, 6), text="Paso mixto"),
            step(cite_ticket(11), text="Paso solo con ticket"),
        ],
    )

    first = rig.validate(model_output)
    final = rig.validate(model_output, repairable=False)

    assert (first.ok, first.reason) == (False, "invalid_citations")
    assert first.summary["synthetic_not_usable"] == 2
    assert final.ok and final.evidence_situation == "relevant_with_resolutions"
    assert isinstance(final.output, InvestigationResult)
    assert [s.description for s in final.output.steps] == ["Paso útil"]
    assert final.summary["steps_without_resolution"] == 1
    assert final.output.insufficient_evidence_explanation is None


def test_a_synthetic_resolution_can_still_be_cited_by_a_cause_with_its_origin_visible() -> None:
    rig = synthetic_rig(with_usable=True)

    result = rig.result(
        output(
            [verdict(11), verdict(12)],
            causes=[cause(cite_resolution(11, 3))],
            steps=[step(cite_resolution(12, 6))],
        )
    )

    assert result.evidence_situation == "relevant_with_resolutions"
    (citation,) = result.possible_causes[0].citations
    assert citation.kind == "resolution" and citation.origin == "synthetic_unreviewed"


def test_a_synthetic_resolution_is_never_the_only_backing_of_the_situation() -> None:
    rig = synthetic_rig()  # 11 sintética; 12 sin resoluciones

    report = rig.validate(
        output([verdict(11), verdict(12)], explanation="Solo hay sintéticas."), repairable=False
    )

    assert report.ok and report.evidence_situation == "relevant_without_resolutions"
    assert report.summary["synthetic_only_precedents"] == 1


def test_the_synthetic_resolutions_cited_are_counted() -> None:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [synthetic_resolution(3)]
    rig.search(11)
    rig.lookup(11)

    report = rig.validate(
        output(
            [verdict(11)],
            causes=[cause(cite_resolution(11, 3))],
            explanation="Sin evidencia utilizable.",
        )
    )

    assert report.ok and report.summary["synthetic_resolutions_cited"] == 1
    assert report.cited_resolution_version_ids == {31}


def test_cited_sources_are_reported_for_persistence(rig: Rig) -> None:
    rig = sufficient_rig()

    report = rig.validate(
        output(
            [verdict(11), verdict(12, "not_relevant")],
            causes=[cause(cite_ticket(11))],
            steps=[step(cite_resolution(11, 5))],
        )
    )

    assert report.cited_ticket_ids == {11}
    assert report.cited_resolution_version_ids == {51}
    assert report.relevance == {11: "relevant", 12: "not_relevant"}


def test_a_citation_is_checked_against_the_database_version_and_provenance(rig: Rig) -> None:
    rig = sufficient_rig()
    # Tras la entrega, la versión vigente cambia de identidad: la entregada ya no coincide.
    rig.harness.resolutions.by_ticket[11] = [resolution_view(5, version_id=999)]
    model_output = output(
        [verdict(11), verdict(12, "not_relevant")], steps=[step(cite_resolution(11, 5))]
    )

    first = rig.validate(model_output)
    final = rig.validate(model_output, repairable=False)

    assert (first.ok, first.reason) == (False, "invalid_citations")
    assert first.summary["citations_inconsistent"] == 1
    assert final.ok and isinstance(final.output, InvestigationResult) and final.output.steps == []


def test_a_resolution_whose_provenance_changed_in_the_database_is_inconsistent(rig: Rig) -> None:
    rig = sufficient_rig()
    rig.harness.resolutions.by_ticket[11] = [confirmed_resolution(5, version_id=51)]

    report = rig.validate(
        output([verdict(11), verdict(12, "not_relevant")], steps=[step(cite_resolution(11, 5))])
    )

    assert (report.ok, report.summary["citations_inconsistent"]) == (False, 1)


def test_a_database_failure_while_verifying_is_unavailable_not_a_repairable_error(
    rig: Rig,
) -> None:
    rig = sufficient_rig()
    rig.harness.resolutions.error = OperationalError("SELECT", {}, Exception("boom"))

    with pytest.raises(ValidationUnavailable) as raised:
        rig.validate(
            output([verdict(11), verdict(12, "not_relevant")], steps=[step(cite_resolution(11, 5))])
        )

    assert raised.value.reason == "database_error"


# --- Citas literales y comandos (R-09, FR-025) ------------------------------------------------


def literal_rig(solution: str) -> Rig:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [resolution_view(5, solution_text=solution)]
    rig.search(11)
    rig.lookup(11)
    return rig


def test_a_literal_reference_from_a_cited_delivered_resolution_is_valid() -> None:
    rig = literal_rig("Ejecutar `ipconfig /flushdns` y reiniciar.")

    result = rig.result(
        output(
            [verdict(11)],
            steps=[
                step(
                    cite_resolution(11, 5),
                    text="Limpiar la caché DNS.",
                    quote="ipconfig /flushdns",
                )
            ],
        )
    )

    assert result.steps[0].quoted_reference == "ipconfig /flushdns"


def test_a_reference_that_is_not_literal_is_repaired_once_then_the_step_is_dropped() -> None:
    rig = literal_rig("Ejecutar ipconfig /flushdns y reiniciar.")
    model_output = output(
        [verdict(11)], steps=[step(cite_resolution(11, 5), quote="ipconfig /renew")]
    )

    first = rig.validate(model_output)
    final = rig.validate(model_output, repairable=False)

    assert (first.ok, first.reason) == (False, "quote_not_literal")
    assert final.ok and final.summary["quotes_not_literal"] == 1
    assert isinstance(final.output, InvestigationResult) and final.output.steps == []


def test_a_reference_that_exists_only_in_an_uncited_source_is_not_literal() -> None:
    rig = Rig()
    rig.harness.resolutions.by_ticket[11] = [resolution_view(5, solution_text="Reiniciar.")]
    rig.harness.resolutions.by_ticket[12] = [resolution_view(6, solution_text="ipconfig /renew")]
    rig.search(11, 12)
    rig.lookup(11, 12)

    report = rig.validate(
        output(
            [verdict(11), verdict(12)],
            steps=[step(cite_resolution(11, 5), quote="ipconfig /renew")],
        )
    )

    assert (report.ok, report.reason) == (False, "quote_not_literal")


def test_a_reference_may_be_quoted_from_the_delivered_excerpt_of_a_cited_precedent() -> None:
    rig = Rig()
    rig.harness.retrieval.results = [similar(11, excerpt="El usuario reinició el router")]
    rig.harness.resolutions.by_ticket[11] = [resolution_view(5, solution_text="Reiniciar.")]
    rig.harness.search(agent=AGENT)
    rig.lookup(11)

    result = rig.result(
        output(
            [verdict(11)],
            steps=[
                step(cite_resolution(11, 5), cite_ticket(11), quote="reinició el router"),
            ],
        )
    )

    assert result.steps[0].quoted_reference == "reinició el router"


@pytest.mark.parametrize(
    "description",
    [
        "Ejecute `rm -rf /tmp/cache` en el servidor.",
        "Abra una consola y ejecute:\n```\nnetsh winsock reset\n```",
        "Ejecute Restart-Service -Name Spooler para reiniciar la cola.",
        "$ sudo systemctl restart vpn",
        "Use sudo systemctl restart vpn para reiniciar.",
    ],
)
def test_a_command_that_is_not_literally_in_a_cited_source_drops_the_step(
    description: str,
) -> None:
    rig = literal_rig("Reiniciar el servicio de VPN desde el panel.")
    model_output = output([verdict(11)], steps=[step(cite_resolution(11, 5), text=description)])

    first = rig.validate(model_output)
    final = rig.validate(model_output, repairable=False)

    assert (first.ok, first.reason) == (False, "generated_command")
    assert final.ok and final.summary["generated_commands"] == 1
    assert isinstance(final.output, InvestigationResult) and final.output.steps == []


def test_a_command_that_appears_literally_in_a_cited_source_is_a_valid_historical_reference() -> (
    None
):
    rig = literal_rig("Ejecutar `ipconfig /flushdns` y reiniciar.")

    result = rig.result(
        output(
            [verdict(11)],
            steps=[step(cite_resolution(11, 5), text="La resolución usó `ipconfig /flushdns`.")],
        )
    )

    assert len(result.steps) == 1


def test_a_generated_command_in_a_cause_is_also_dropped() -> None:
    rig = literal_rig("Reiniciar el servicio.")

    report = rig.validate(
        output(
            [verdict(11)],
            causes=[cause(cite_ticket(11), text="Falla del servicio: `sudo reboot`")],
            steps=[step(cite_resolution(11, 5))],
        ),
        repairable=False,
    )

    assert report.ok and report.summary["generated_commands"] == 1
    assert isinstance(report.output, InvestigationResult) and report.output.possible_causes == []


# --- Reparación única -----------------------------------------------------------------------------


def test_the_validator_only_asks_for_a_repair_while_one_is_still_available() -> None:
    rig = sufficient_rig()
    model_output = output(
        [verdict(11), verdict(12, "not_relevant")], steps=[step(cite_resolution(11, 999))]
    )
    validator = rig.service.investigator_validator(rig.harness.run, max_repair_attempts=1)

    first = validator(model_output)
    rig.harness.run.stage(AGENT).repairs = 1
    second = validator(model_output)

    assert (first.ok, first.reason) == (False, "invalid_citations")
    assert second.ok is True


def test_the_validator_requires_the_resolution_reader() -> None:
    harness = Harness()
    harness.search(agent=AGENT)

    with pytest.raises(RuntimeError, match="resoluciones"):
        ValidationService().validate_investigation(
            output([]),
            evidence=InvestigatorEvidence.from_run(harness.run),
            repairable=False,
        )
