"""Extracción de observaciones y afirmaciones desde análisis **persistidos** (T050, T051).

Reutiliza `seed_full_analysis` (T028): un análisis terminado insertado con el ORM en PostgreSQL
real, sin orquestador ni proveedores. Verifica que la evaluación lee lo persistido (resultado del
Triage, fuentes, citas, trazas, estado del ticket analizado) y no inventa nada. No es evidencia de
calidad.
"""

from typing import Any

import pytest
from evals.assistant.judge import collect_claims
from evals.assistant.metrics import compute_metrics
from evals.assistant.observations import extract_observation
from evals.common.database import ScenarioWorld
from evals.common.dataset import Case, Labels
from sqlalchemy import Engine, text

from incident_assistant.tickets.views import UserRef
from tests.support.analysis_api_seed import HISTORIC_TEXT, seed_full_analysis
from tests.support.builders import seed_user

pytestmark = pytest.mark.req("FR-045", "RA-05")


def world_for(deps: Any, engine: Engine) -> ScenarioWorld:
    with engine.connect() as connection:
        ids = {
            r[0]: int(r[1]) for r in connection.execute(text("SELECT external_id, id FROM tickets"))
        }
    return ScenarioWorld(
        "kb_cycle", "ia_eval_prueba_kb_cycle", "", engine, deps, UserRef(0, ""), ids, {}
    )


def case() -> Case:
    return Case(
        case_id="kb-x",
        scenario="kb_cycle",
        query_external_id="INC0000001",
        labels=Labels(
            "Red",
            "2 - High",
            "Network Support",
            ("INC0000001P",),
            "relevant_with_resolutions",
            ("INC0000001P",),
        ),
        tags=("kb_cycle",),
        reviewed=True,
        kb_cycle={"register_on": "INC0000001P", "expected_provenance": "technician_confirmed"},
    )


def test_observation_is_built_from_the_persisted_analysis(deps: Any, db_engine: Engine) -> None:
    with deps.session_factory.begin() as session:
        user_id = seed_user(session).id
    seeded = seed_full_analysis(deps, user_id, status="completed", investigation_ok=True)
    world = world_for(deps, db_engine)

    observation = extract_observation(world, case(), seeded.analysis_id)

    assert observation.status == "completed"
    assert observation.predicted == {
        "category": "Red",
        "priority": "2 - High",
        "team": "Network Support",
    }
    assert observation.evidence_situation == "relevant_with_resolutions"
    assert (observation.causes, observation.steps) == (1, 1)
    assert [c.kind for c in observation.citations] == ["ticket", "resolution", "resolution"]
    assert {c.provenance for c in observation.citations if c.kind == "resolution"} == {
        "imported",
        "technician_confirmed",
    }
    assert observation.displayed_invalid_citations == 0
    assert observation.displayed_commands_not_in_sources == 0
    assert [s.kind for s in observation.sources].count("resolution") == 2
    assert [s.agent for s in observation.stages] == ["triage", "investigator"]
    assert observation.stages[0].tool_calls[0].outcome == "executed"
    assert observation.stages[0].context_sections["ticket"]["chars"] == 1840
    assert observation.label_fields_present == ()
    assert observation.reference_team_in_text is False
    assert (observation.input_tokens, observation.output_tokens) == (9120, 1430)
    assert observation.duration_ms == 41230

    result = compute_metrics([case()], {"kb-x": observation}, top_k=5)
    kb = result["metrics"]["kb_cycle"]["cases"][0]
    assert kb == {
        "case_id": "kb-x",
        "precedent_delivered": True,
        "confirmed_delivered": True,
        "confirmed_cited": True,
        "imported_cited_same_precedent": True,
    }
    assert result["metrics"]["citations"]["proposed_invalid_rate"]["denominator"] == 2
    assert result["metrics"]["retrieval"]["recall_at_k"]["value"] == 1.0


def test_label_fields_of_the_analyzed_ticket_are_detected(deps: Any, db_engine: Engine) -> None:
    with deps.session_factory.begin() as session:
        user_id = seed_user(session).id
    seeded = seed_full_analysis(deps, user_id, status="completed", investigation_ok=True)
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE tickets SET assignment_group = 'Network Support' WHERE id = :t"),
            {"t": seeded.ticket_id},
        )

    observation = extract_observation(world_for(deps, db_engine), case(), seeded.analysis_id)

    assert observation.label_fields_present == ("assignment_group",)


def test_claims_carry_the_cited_evidence_only_in_memory(deps: Any, db_engine: Engine) -> None:
    with deps.session_factory.begin() as session:
        user_id = seed_user(session).id
    seeded = seed_full_analysis(deps, user_id, status="completed", investigation_ok=True)
    world = world_for(deps, db_engine)
    observation = extract_observation(world, case(), seeded.analysis_id)

    claims = collect_claims(world, observation)

    assert [c.claim_id for c in claims] == [
        f"{seeded.analysis_id}:cause:0",
        f"{seeded.analysis_id}:step:0",
    ]
    cause, step = claims
    assert cause.text == "Caché DNS obsoleta."
    assert "Descripción detallada de la incidencia INC0000001P" in cause.evidence[0]
    assert len(step.evidence) == 2
    assert any(HISTORIC_TEXT in e for e in step.evidence)
    assert {c.situation for c in claims} == {"relevant_with_resolutions"}
    # T055: la procedencia sale de los datos persistidos y va alineada con cada evidencia.
    for claim in claims:
        assert claim.provenance_available
        assert len(claim.evidence_provenance) == len(claim.evidence)
        assert {p.kind for p in claim.evidence_provenance} <= {"resolution", "ticket"}
    for p in step.evidence_provenance:
        if p.kind == "resolution":
            assert p.provenance in {"imported", "technician_confirmed"}
            assert p.origin is not None and p.validation_status is not None
