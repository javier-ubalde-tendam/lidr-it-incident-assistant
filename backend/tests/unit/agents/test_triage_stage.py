"""Etapa completa del Triage con `FakeLLMProvider`: contexto, herramientas, bucle y validación.

Ensambla las piezas reales de I2-B (`ContextService`, `AgentRunner`, `ToolExecutor`,
`ValidationService`) con servicios de lectura y modelo simulados. No sustituye a la prueba con
proveedor real (I2-D) ni acredita requisitos de IA real.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.agents.runner import AgentRunner
from incident_assistant.agents.spec import StageOutcome
from incident_assistant.agents.triage import TriageOutput, build_triage_spec
from incident_assistant.config import Settings
from incident_assistant.orchestration.context import ContextService
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.validation import TriageValidation, ValidationService
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.catalog import CatalogEntry
from tests.support.fake_llm_provider import FakeLLMProvider, Step, final_output, tool_call
from tests.support.fake_tool_services import similar
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req(
    "002:FR-013",
    "002:FR-016",
    "002:FR-017",
    "002:FR-018",
    "002:FR-019",
    "SC-003",
    "US2-AS3",
    "US2-AS4",
    "MVP-06",
    "002:D-12",
)

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
SRC = Path(__file__).resolve().parents[3] / "src" / "incident_assistant"
LABEL_KEY = re.compile(r'\\*"(?:category|priority|assignment_group|team)\\*"\s*:')
SEARCH = {"query_source": "analyzed_ticket", "query_text": None, "top_k": 5}


def triage_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "summary": "La VPN corporativa no conecta.",
        "category": {"value": "Red", "justification": "Afecta a la conectividad."},
        "priority": {"value": "2 - High", "justification": "Varios usuarios afectados."},
        "team": {
            "value": "Network Support",
            "justification": "Antecedentes asignados a este equipo.",
        },
        "precedent_ticket_ids": [11],
        "uncertainties": [],
        "missing_information": [],
    }
    return output | overrides


class TriageRig:
    def __init__(
        self, script: list[Step], *, teams: tuple[str, ...] = ("Network Support",)
    ) -> None:
        self.harness = Harness()
        self.harness.catalog.priorities = [CatalogEntry("2 - High", 3)]
        self.harness.catalog.teams = [CatalogEntry(team, 1) for team in teams]
        self.harness.retrieval.results = [similar(11), similar(12)]
        self.catalog = self.harness.catalog.current()
        self.spec = build_triage_spec(Settings(database_url=DATABASE_URL), self.catalog)  # type: ignore[call-arg]
        snapshot = self.harness.tickets.get_snapshot(ANALYZED)
        self.context = ContextService(DataProtector()).build(
            "triage", snapshot, self.catalog, None, self.spec
        )
        self.provider = FakeLLMProvider(script, tick=self.harness.clock.advance)
        self.runner = AgentRunner(
            self.provider,
            self.harness.executor,
            protector=DataProtector(),
            llm_timeout_seconds=30,
            llm_max_attempts=2,
            pricing={},
        )
        self.validation = ValidationService()

    def run(self) -> StageOutcome:
        deadline = Deadline.start(120, clock=self.harness.clock).stage(
            self.spec.limits.timeout_seconds
        )
        validator = self.validation.triage_validator(self.catalog, self.harness.run)
        return self.runner.run(self.spec, self.context, self.harness.run, deadline, validator)


def full_flow(output: dict[str, Any]) -> list[Step]:
    return [
        tool_call("search_similar_tickets", SEARCH, call_id="s1"),
        tool_call("get_catalog", call_id="c1"),
        final_output(output),
    ]


# --- Resultado -------------------------------------------------------------------------------


def test_a_complete_triage_is_validated_and_cites_only_delivered_precedents() -> None:
    rig = TriageRig(full_flow(triage_output(precedent_ticket_ids=[11, 77])))

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("completed", None)
    assert (outcome.iterations, outcome.tool_calls, outcome.repair_attempts) == (3, 2, 0)
    assert isinstance(outcome.raw_output, TriageOutput)
    assert outcome.raw_output.precedent_ticket_ids == [11, 77]  # antes de las reglas
    assert isinstance(outcome.validation, TriageValidation)
    assert outcome.validation.has_valid_team_proposal is True
    assert isinstance(outcome.validation.output, TriageOutput)
    assert outcome.validation.output.precedent_ticket_ids == [11]
    assert outcome.validation.summary == {"out_of_catalog": 0, "precedents_removed": 1}


def test_the_triage_uses_the_authorized_tools_and_requires_a_tool_in_the_first_iteration() -> None:
    rig = TriageRig(full_flow(triage_output()))

    rig.run()

    first = rig.provider.requests[0]
    assert first.tool_choice == "required"
    assert [t.name for t in first.tools] == [
        "get_catalog",
        "get_ticket",
        "get_ticket_history",
        "search_similar_tickets",
    ]
    assert first.model == "gpt-6-luna" and first.reasoning_effort == "low"
    assert first.instructions.startswith(rig.spec.prompt.text)
    assert first.output_schema.name == "triage_output"


def test_the_initial_context_has_no_history_nor_precedents_and_no_analyzed_labels() -> None:
    rig = TriageRig(full_flow(triage_output()))

    rig.run()

    initial = json.dumps(list(rig.provider.requests[0].items))
    for forbidden in ("history", "entries", "precedent", "results"):
        assert forbidden not in initial
    assert not LABEL_KEY.search(rig.provider.sent_text())
    assert "DATOS_NO_CONFIABLES" in initial


def test_the_output_schema_sent_to_the_model_carries_the_catalog_enum() -> None:
    rig = TriageRig(full_flow(triage_output()))

    rig.run()

    schema = rig.provider.requests[0].output_schema.schema
    team = schema["$defs"]["TeamProposal"]["properties"]["value"]["anyOf"]
    assert {"enum": ["Network Support"], "type": "string"} in team
    assert {"type": "null"} in team


# --- Catálogo vacío o incompleto -------------------------------------------------------------


def test_an_empty_team_catalog_yields_a_completed_triage_without_a_team_proposal() -> None:
    rig = TriageRig(
        full_flow(
            triage_output(
                team={"value": None, "justification": "El catálogo no tiene equipos."},
                missing_information=["Equipos de asignación en el catálogo."],
            )
        ),
        teams=(),
    )

    outcome = rig.run()

    assert outcome.status == "completed"
    assert outcome.validation is not None and isinstance(outcome.validation, TriageValidation)
    assert outcome.validation.has_valid_team_proposal is False
    schema = rig.provider.requests[0].output_schema.schema
    assert schema["$defs"]["TeamProposal"]["properties"]["value"]["type"] == "null"
    assert (
        json.loads(rig.provider.requests[0].items[0]["content"])["DATOS_NO_CONFIABLES"]["catalog"][
            "teams"
        ]
        == []
    )


def test_a_team_that_is_not_in_the_catalog_is_never_accepted_as_an_assignment() -> None:
    invented = triage_output(team={"value": "Equipo Fantasma", "justification": "Me lo invento."})
    rig = TriageRig(full_flow(invented) + [final_output(invented)])

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "invalid_output")
    assert outcome.repair_attempts == 1
    assert outcome.raw_output is None
    assert outcome.validation is None


def test_insufficient_information_is_returned_with_its_reasons() -> None:
    nulls = {"value": None, "justification": "No hay base suficiente."}
    rig = TriageRig(
        full_flow(
            triage_output(
                category=nulls,
                priority=nulls,
                team=nulls,
                precedent_ticket_ids=[],
                uncertainties=["El ticket no describe el síntoma."],
                missing_information=["Descripción del fallo."],
            )
        )
    )

    outcome = rig.run()

    assert outcome.status == "completed"
    assert outcome.validation is not None and isinstance(outcome.validation, TriageValidation)
    assert outcome.validation.has_valid_team_proposal is False


def test_a_rule_violation_that_survives_the_repair_fails_the_stage() -> None:
    no_reason = triage_output(team={"value": None, "justification": "x"})
    rig = TriageRig(full_flow(no_reason) + [final_output(no_reason)])

    outcome = rig.run()

    assert (outcome.status, outcome.reason, outcome.repair_attempts) == (
        "failed",
        "invalid_output",
        1,
    )
    assert "null_without_reason" in rig.provider.requests[3].items[-1]["content"]


# --- Separación entre etiquetas originales y propuestas --------------------------------------


@pytest.mark.parametrize("module", ["agents/triage.py", "orchestration/validation.py"])
def test_the_triage_and_its_validation_have_no_persistence_or_ticket_write_path(
    module: str,
) -> None:
    source = (SRC / module).read_text(encoding="utf-8")

    assert "sqlalchemy" not in source
    assert "db.models" not in source
