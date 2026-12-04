"""Extensiones del `AgentRunner` para la validación del Investigador (T025).

- Un validador que no puede comprobar la evidencia (`ValidationUnavailable`, p. ej. error de base de
  datos) termina la etapa `failed` con su motivo, sin gastar la reparación ni volver a llamar al
  modelo.
- La reparación comunica el código fijo y, si lo hay, el detalle numérico del propio análisis.
- El validador ve cuántas reparaciones se han consumido (`StageCounters.repairs`), para pedir la
  única reparación solo mientras quede.
"""

import json
from collections.abc import Callable

import pytest
from pydantic import BaseModel

from incident_assistant.agents.investigator import build_investigator_spec
from incident_assistant.agents.runner import AgentRunner
from incident_assistant.agents.spec import StageOutcome, ValidationReport, ValidationUnavailable
from incident_assistant.config import Settings
from incident_assistant.orchestration.context import ContextService
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.protection.protector import DataProtector
from tests.support.analysis_scripts import SEARCH, investigator_output
from tests.support.fake_llm_provider import FakeLLMProvider, Step, final_output, tool_call
from tests.support.fake_tool_services import similar
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req("002:FR-009", "002:FR-043", "002:R-03", "002:R-08")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
Validator = Callable[[BaseModel], ValidationReport]


class Rig:
    def __init__(self, script: list[Step]) -> None:
        self.harness = Harness()
        self.harness.retrieval.results = [similar(11)]
        self.spec = build_investigator_spec(Settings(database_url=DATABASE_URL))  # type: ignore[call-arg]
        snapshot = self.harness.tickets.get_snapshot(ANALYZED)
        self.context = ContextService(DataProtector()).build(
            "investigator", snapshot, None, None, self.spec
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

    def run(self, validator: Validator) -> StageOutcome:
        deadline = Deadline.start(120, clock=self.harness.clock).stage(75)
        return self.runner.run(self.spec, self.context, self.harness.run, deadline, validator)


def search_then(*finals: Step) -> list[Step]:
    return [tool_call("search_similar_tickets", SEARCH, call_id="s1"), *finals]


def test_an_unavailable_validation_fails_the_stage_without_a_repair_or_another_model_call() -> None:
    def unavailable(output: BaseModel) -> ValidationReport:
        raise ValidationUnavailable("database_error")

    rig = Rig(search_then(final_output(investigator_output())))

    outcome = rig.run(unavailable)

    assert (outcome.status, outcome.reason) == ("failed", "database_error")
    assert outcome.repair_attempts == 0
    assert rig.provider.remaining == 0 and rig.provider.calls == 2
    assert outcome.llm_calls and outcome.input_tokens > 0  # las métricas se conservan


def test_the_repair_message_carries_the_fixed_code_and_the_numeric_detail() -> None:
    reports = iter(
        [
            ValidationReport(
                False,
                "relevance_verdicts_missing",
                failure_reason="incomplete_evidence",
                detail="Sin veredicto: 11.",
            ),
            ValidationReport(True, None, {}, None),
        ]
    )
    rig = Rig(search_then(final_output(investigator_output()), final_output(investigator_output())))

    outcome = rig.run(lambda _output: next(reports))

    assert outcome.status == "completed" and outcome.repair_attempts == 1
    message = rig.provider.requests[-1].items[-1]["content"]
    assert "REPARACION codigo=relevance_verdicts_missing" in message
    assert "Sin veredicto: 11." in message
    assert json.dumps(message)  # texto fijo: sin contenido de los datos


def test_a_failed_precondition_that_survives_the_repair_reports_its_failure_reason() -> None:
    def unmet(_output: BaseModel) -> ValidationReport:
        return ValidationReport(False, "search_not_executed", failure_reason="incomplete_evidence")

    rig = Rig(search_then(final_output(investigator_output()), final_output(investigator_output())))

    outcome = rig.run(unmet)

    assert (outcome.status, outcome.reason) == ("failed", "incomplete_evidence")
    assert outcome.repair_attempts == 1 and outcome.validation is not None


def test_the_validator_sees_the_repairs_already_consumed() -> None:
    seen: list[int] = []

    def watching(_output: BaseModel) -> ValidationReport:
        seen.append(rig.harness.run.stage("investigator").repairs)
        return ValidationReport(len(seen) > 1, "invalid_citations")

    rig = Rig(search_then(final_output(investigator_output()), final_output(investigator_output())))

    outcome = rig.run(watching)

    assert seen == [0, 1] and outcome.status == "completed"
