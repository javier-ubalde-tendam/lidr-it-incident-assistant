"""Regresión funcional fijada del análisis (T027; FR-046.4, SC-012a, US6-AS3, Constitution VI).

`AnalysisDetail` normalizado (sin identificadores volátiles ni tiempos) producido por el orquestador
real con modelo y herramientas **guionizados**, sin red ni base de datos, comparado con los *golden*
de `tests/fixtures/golden/analysis_detail_*.json`. Un cambio en un golden exige justificar el cambio
de comportamiento que lo provoca: **no hay** regeneración automática.

Fijan estructura, estados, situaciones de evidencia, procedencia de las fuentes, trazas de
validación y métricas; no el texto generativo (los guiones usan textos mínimos). **No** acreditan el
funcionamiento de los agentes reales ni de la calidad de IA (FR-046, FR-047, RA-05 parcial).
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.llm.base import LLMProviderUnavailable
from incident_assistant.orchestration.detail import AnalysisDetail
from tests.support.analysis_scripts import (
    SEARCH,
    investigator_output,
    investigator_steps,
    triage_output,
    triage_steps,
)
from tests.support.fake_llm_provider import failure, final_output, tool_call
from tests.support.fake_tool_services import (
    confirmed_resolution,
    resolution_view,
    synthetic_resolution,
)
from tests.support.orchestrator_rig import OrchestratorRig
from tests.support.tool_harness import ANALYZED

pytestmark = [
    pytest.mark.regression,
    pytest.mark.req("002:FR-046", "002:SC-012a", "002:US6-AS3", "RA-05", "Constitution-VI"),
]

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
VOLATILE_KEYS = ("analysis_id", "duration_ms")
NULLS = {"value": None, "justification": "No hay base suficiente."}


def normalize(detail: AnalysisDetail) -> dict[str, Any]:
    """Sin identificadores volátiles ni tiempos: el resto es determinista."""
    data = detail.as_dict()
    for key in VOLATILE_KEYS:
        data.pop(key)
    return data


def completed() -> AnalysisDetail:
    return OrchestratorRig([*triage_steps(), *investigator_steps()]).analyze()


def triage_unavailable() -> AnalysisDetail:
    down = LLMProviderUnavailable("x", code="llm_timeout")
    return OrchestratorRig([failure(down), failure(down), *investigator_steps()]).analyze()


def relevant_without_resolutions() -> AnalysisDetail:
    output = investigator_output(
        steps=[],
        insufficient_evidence_explanation="Hay antecedentes relevantes pero sin resoluciones.",
    )
    rig = OrchestratorRig([*triage_steps(), *investigator_steps(output)])
    rig.resolutions.by_ticket = {}
    return rig.analyze()


def search_failed() -> AnalysisDetail:
    triage = triage_output(
        category=NULLS,
        priority=NULLS,
        team=NULLS,
        precedent_ticket_ids=[],
        missing_information=["No hay antecedentes consultables."],
    )
    empty = investigator_output(
        precedents=[],
        possible_causes=[],
        steps=[],
        insufficient_evidence_explanation="El servicio de búsqueda no estuvo disponible.",
    )
    script = [
        *triage_steps(triage),
        tool_call("search_similar_tickets", SEARCH, call_id="i-search"),
        tool_call("get_ticket", {"ticket_id": ANALYZED}, call_id="i-ticket"),
        final_output(empty),
    ]
    rig = OrchestratorRig(script)
    rig.retrieval.error = EmbeddingProviderUnavailable("down")
    return rig.analyze()


def resolution_provenance() -> AnalysisDetail:
    def cite(rid: int) -> list[dict[str, Any]]:
        return [{"kind": "resolution", "ticket_id": 11, "resolution_id": rid, "version_no": 1}]

    # La sintética sin revisar solo puede citarse en una causa: no fundamenta pasos.
    steps = [
        {"description": f"Paso {name}", "citations": cite(rid), "quoted_reference": None}
        for name, rid in (("confirmado", 1), ("importado", 2))
    ]
    causes = [{"description": "Causa sintética", "citations": cite(3)}]
    output = investigator_output(steps=steps, possible_causes=causes)
    rig = OrchestratorRig([*triage_steps(), *investigator_steps(output)])
    rig.resolutions.by_ticket[11] = [
        confirmed_resolution(1),
        resolution_view(2),
        synthetic_resolution(3),
    ]
    return rig.analyze()


def global_limit() -> AnalysisDetail:
    rig = OrchestratorRig(
        [tool_call("get_catalog", call_id="c1", elapse=125)], analysis_timeout_seconds=120
    )
    return rig.analyze()


SCENARIOS: dict[str, Callable[[], AnalysisDetail]] = {
    "completed": completed,
    "triage_unavailable": triage_unavailable,
    "relevant_without_resolutions": relevant_without_resolutions,
    "search_failed": search_failed,
    "resolution_provenance": resolution_provenance,
    "global_limit": global_limit,
}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_the_analysis_detail_matches_its_golden(name: str) -> None:
    golden = json.loads((GOLDEN_DIR / f"analysis_detail_{name}.json").read_text(encoding="utf-8"))

    assert normalize(SCENARIOS[name]()) == golden


def test_every_golden_file_has_a_scenario_and_vice_versa() -> None:
    files = {
        p.stem.removeprefix("analysis_detail_") for p in GOLDEN_DIR.glob("analysis_detail_*.json")
    }

    assert files == set(SCENARIOS)


def test_the_golden_files_hold_no_volatile_identifiers_or_times() -> None:
    for path in GOLDEN_DIR.glob("analysis_detail_*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert not set(VOLATILE_KEYS) & set(data)


def test_a_golden_scenario_is_reproducible() -> None:
    assert normalize(completed()) == normalize(completed())
