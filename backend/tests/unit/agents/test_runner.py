"""`AgentRunner`: bucle de agente con function calling, límites, reintentos y reparación (T021).

Pruebas unitarias con `FakeLLMProvider` guionizado y el `ToolExecutor` real sobre servicios
sustituidos. Verifican R-03: `tool_choice=required` solo en la primera iteración, asociación de
llamadas y salidas, límites de iteraciones/llamadas/plazo/entrada sin llamadas adicionales,
reintentos explícitos solo ante `LLMProviderUnavailable`, una única reparación y que una salida
válida sin herramientas ejecutadas nunca se considera completada.
"""

import json
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from incident_assistant.agents.prompts import VersionedPrompt
from incident_assistant.agents.runner import AgentRunner
from incident_assistant.agents.spec import AgentLimits, AgentSpec, StageOutcome, ValidationReport
from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.llm.base import (
    LLMProviderNotConfigured,
    LLMProviderRejected,
    LLMProviderUnavailable,
    LLMUsage,
    ToolCallRequest,
    message_item,
)
from incident_assistant.llm.pricing import ModelPricing
from incident_assistant.orchestration.context import AgentContext
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tools.contracts import TOOL_MATRIX
from tests.support.fake_llm_provider import (
    FakeLLMProvider,
    Step,
    empty_response,
    failure,
    final_output,
    tool_call,
    tool_calls,
)
from tests.support.fake_tool_services import similar
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req(
    "002:FR-009",
    "002:FR-011",
    "002:FR-013",
    "002:FR-015",
    "002:FR-043",
    "SC-002",
    "002:SC-011",
    "002:US6-AS2",
    "MVP-07",
    "002:R-03",
    "002:R-23",
)

VALID_OUTPUT = {"summary": "Sin VPN", "items": ["uno"]}
GET_TICKET = {"ticket_id": ANALYZED}
SEARCH = {"query_source": "analyzed_ticket", "query_text": None, "top_k": 3}


class DemoOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    items: list[str]


def accept(output: BaseModel) -> ValidationReport:
    return ValidationReport(ok=True, output=output)


class Rig:
    def __init__(
        self,
        script: list[Step],
        *,
        max_iterations: int = 4,
        max_tool_calls: int = 4,
        llm_timeout: float = 30.0,
        max_attempts: int = 2,
        stage_timeout: float = 45.0,
        global_timeout: float = 120.0,
        stage_max_input_chars: int = 48_000,
        pricing: dict[str, ModelPricing] | None = None,
        context: AgentContext | None = None,
    ) -> None:
        self.harness = Harness()
        self.clock = self.harness.clock
        self.provider = FakeLLMProvider(script, tick=self.clock.advance)
        self.spec = AgentSpec(
            name="triage",
            model="gpt-6-luna",
            reasoning_effort="low",
            prompt=VersionedPrompt.from_text("triage", "PROMPT"),
            allowed_tools=TOOL_MATRIX["triage"],
            output_model=DemoOutput,
            limits=AgentLimits(
                max_iterations=max_iterations,
                max_tool_calls=max_tool_calls,
                timeout_seconds=stage_timeout,
                context_max_chars=16_000,
                stage_max_input_chars=stage_max_input_chars,
                tool_result_max_chars=6_000,
                max_output_tokens=2_000,
            ),
        )
        self.runner = AgentRunner(
            self.provider,
            self.harness.executor,
            protector=DataProtector(),
            llm_timeout_seconds=llm_timeout,
            llm_max_attempts=max_attempts,
            pricing=pricing or {},
        )
        self.context = context or AgentContext(
            instructions="INSTRUCCIONES",
            initial_items=[message_item("user", '{"DATOS_NO_CONFIABLES":{"ticket":{}}}')],
            composition=[],
        )
        self.deadline = Deadline.start(global_timeout, clock=self.clock).stage(stage_timeout)

    def run(self, validator: Callable[[BaseModel], ValidationReport] = accept) -> StageOutcome:
        return self.runner.run(self.spec, self.context, self.harness.run, self.deadline, validator)

    @property
    def tool_outcomes(self) -> list[str]:
        return [trace.outcome for trace in self.harness.audit.traces]


def outputs(items: Any) -> list[dict[str, Any]]:
    return [item for item in items if item.get("type") == "function_call_output"]


# --- Camino correcto -------------------------------------------------------------------------


def test_a_stage_that_uses_tools_and_returns_a_valid_output_is_completed() -> None:
    rig = Rig(
        [
            tool_call("get_ticket", GET_TICKET, call_id="c1"),
            tool_call("get_catalog", call_id="c2"),
            final_output(VALID_OUTPUT),
        ]
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("completed", None)
    assert outcome.raw_output == DemoOutput(summary="Sin VPN", items=["uno"])
    assert (outcome.iterations, outcome.tool_calls, outcome.repair_attempts) == (3, 2, 0)
    assert outcome.validation is not None and outcome.validation.ok
    assert rig.provider.remaining == 0
    assert rig.tool_outcomes == ["executed", "executed"]


def test_tool_choice_is_required_only_in_the_first_iteration() -> None:
    rig = Rig(
        [
            tool_call("get_ticket", GET_TICKET, call_id="c1"),
            tool_call("get_catalog", call_id="c2"),
            final_output(VALID_OUTPUT),
        ]
    )

    rig.run()

    assert [r.tool_choice for r in rig.provider.requests] == ["required", "auto", "auto"]


def test_each_request_carries_the_agent_configuration_and_a_bounded_timeout() -> None:
    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT)])

    rig.run()

    request = rig.provider.requests[0]
    assert (request.model, request.reasoning_effort) == ("gpt-6-luna", "low")
    assert request.instructions == "INSTRUCCIONES"
    assert request.max_output_tokens == 2_000
    assert [t.name for t in request.tools] == [
        "get_catalog",
        "get_ticket",
        "get_ticket_history",
        "search_similar_tickets",
    ]
    assert request.output_schema.schema["additionalProperties"] is False
    assert request.output_schema.name == "triage_output"
    assert request.timeout_seconds == 30.0


def test_the_request_timeout_is_the_smaller_of_the_llm_timeout_and_the_remaining_time() -> None:
    rig = Rig(
        [tool_call("get_catalog"), final_output(VALID_OUTPUT)], llm_timeout=30, stage_timeout=12
    )

    rig.run()

    assert [r.timeout_seconds for r in rig.provider.requests] == [12, 12]


def test_tool_calls_and_outputs_are_paired_and_the_opaque_items_are_forwarded() -> None:
    rig = Rig(
        [
            tool_call("get_ticket", GET_TICKET, call_id="call-A"),
            tool_call("get_catalog", call_id="call-B"),
            final_output(VALID_OUTPUT),
        ]
    )

    rig.run()

    second, third = rig.provider.requests[1], rig.provider.requests[2]
    initial = rig.context.initial_items[0]
    assert second.items[0] == initial
    assert second.items[1]["type"] == "reasoning"  # elemento opaco reenviado sin interpretar
    assert second.items[2]["type"] == "function_call" and second.items[2]["call_id"] == "call-A"
    assert [o["call_id"] for o in outputs(second.items)] == ["call-A"]
    assert [o["call_id"] for o in outputs(third.items)] == ["call-A", "call-B"]
    first_output = json.loads(outputs(third.items)[0]["output"])
    assert first_output["status"] == "found"
    assert len(third.items) == 1 + 3 + 3  # inicial + (razonamiento, llamada, salida) por llamada


def test_several_calls_in_one_response_are_executed_in_order_each_with_its_output() -> None:
    rig = Rig(
        [
            tool_calls(
                [
                    ToolCallRequest("a", "get_ticket", json.dumps(GET_TICKET)),
                    ToolCallRequest("b", "get_catalog", "{}"),
                ]
            ),
            final_output(VALID_OUTPUT),
        ]
    )

    outcome = rig.run()

    assert outcome.status == "completed" and outcome.tool_calls == 2
    assert [o["call_id"] for o in outputs(rig.provider.requests[1].items)] == ["a", "b"]


def test_tokens_and_the_estimated_cost_are_accumulated_per_model() -> None:
    pricing = {"gpt-6-luna": ModelPricing(Decimal("0.1"), Decimal("0.01"), Decimal("0.5"))}
    rig = Rig(
        [
            tool_call("get_catalog"),
            tool_call("get_catalog", call_id="c2"),
            final_output(VALID_OUTPUT),
        ],
        pricing=pricing,
    )

    outcome = rig.run()

    assert (outcome.input_tokens, outcome.output_tokens) == (300, 150)
    assert outcome.estimated_cost_usd == Decimal("0.000099")
    assert outcome.model_returned == "gpt-6-luna-fake"


def test_without_a_configured_price_the_cost_is_unknown_never_invented() -> None:
    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert outcome.estimated_cost_usd is None
    assert outcome.input_tokens == 200


def test_every_model_call_is_traced_without_text() -> None:
    usage = LLMUsage(10, 4, 7, 3)
    rig = Rig([tool_call("get_catalog", usage=usage), final_output(VALID_OUTPUT, usage=usage)])

    outcome = rig.run()

    first, second = outcome.llm_calls
    assert first.as_dict() == {
        "seq": 1,
        "attempt": 1,
        "model_returned": "gpt-6-luna-fake",
        "status": "ok",
        "latency_ms": first.latency_ms,
        "input_tokens": 10,
        "cached_input_tokens": 4,
        "output_tokens": 7,
        "reasoning_tokens": 3,
        "error_code": None,
    }
    assert second.seq == 2
    assert "VPN" not in json.dumps([c.as_dict() for c in outcome.llm_calls])


# --- Una respuesta válida sin herramientas no completa la etapa -------------------------------


def test_a_valid_output_without_any_executed_tool_is_never_completed() -> None:
    rig = Rig([final_output(VALID_OUTPUT), final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "tools_not_used")
    assert (outcome.tool_calls, outcome.repair_attempts, outcome.iterations) == (0, 1, 2)
    assert outcome.raw_output is None
    assert "tools_not_used" in json.dumps(list(rig.provider.requests[1].items))


def test_the_single_repair_can_make_the_model_use_a_tool_and_complete_the_stage() -> None:
    rig = Rig([final_output(VALID_OUTPUT), tool_call("get_catalog"), final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert (outcome.status, outcome.repair_attempts, outcome.iterations) == ("completed", 1, 3)
    assert [r.tool_choice for r in rig.provider.requests] == ["required", "auto", "auto"]


def test_a_tool_that_fails_when_executed_counts_as_tool_usage_so_search_failed_is_reachable() -> (
    None
):
    rig = Rig(
        [
            tool_call("search_similar_tickets", {"query_source": "analyzed_ticket"}),
            final_output(VALID_OUTPUT),
        ]
    )
    rig.harness.retrieval.error = EmbeddingProviderUnavailable("sin red")

    outcome = rig.run()

    assert rig.tool_outcomes == ["failed"]
    assert (outcome.status, outcome.reason) == ("completed", None)
    assert outcome.repair_attempts == 0


def test_rejected_tool_calls_do_not_count_as_an_executed_tool() -> None:
    rig = Rig(
        [tool_call("inventada"), final_output(VALID_OUTPUT), final_output(VALID_OUTPUT)],
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "tools_not_used")
    assert outcome.tool_calls == 1
    assert rig.tool_outcomes == ["rejected_unknown_tool"]


# --- Rechazos del ToolExecutor devueltos al modelo -------------------------------------------


@pytest.mark.parametrize(
    ("step", "outcome_name", "code"),
    [
        (tool_call("inventada", {}), "rejected_unknown_tool", "unknown_tool"),
        (
            tool_call("get_ticket_resolutions", {"ticket_id": 1}),
            "rejected_unauthorized",
            "unauthorized_tool",
        ),
        (tool_call("get_ticket", {"ticket_id": 555}), "rejected_out_of_scope", "out_of_scope"),
        (
            tool_call("get_ticket", {"ticket_id": "x"}),
            "rejected_invalid_arguments",
            "invalid_arguments",
        ),
    ],
)
def test_rejections_are_returned_to_the_model_as_coded_errors_and_the_loop_continues(
    step: Step, outcome_name: str, code: str
) -> None:
    rig = Rig([step, tool_call("get_catalog", call_id="ok"), final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert outcome.status == "completed"
    assert rig.tool_outcomes == [outcome_name, "executed"]
    error = json.loads(outputs(rig.provider.requests[1].items)[0]["output"])
    assert error["error"]["code"] == code


# --- Límites sin llamadas adicionales --------------------------------------------------------


def test_exceeding_the_tool_call_limit_ends_the_stage_without_further_model_calls() -> None:
    rig = Rig(
        [
            tool_call("get_catalog", call_id="1"),
            tool_call("get_catalog", call_id="2"),
            tool_call("get_catalog", call_id="3"),
            final_output(VALID_OUTPUT),
        ],
        max_tool_calls=2,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "max_tool_calls")
    assert rig.provider.calls == 3
    assert rig.provider.remaining == 1
    assert rig.tool_outcomes == ["executed", "executed", "rejected_limit"]
    assert outcome.raw_output is None


def test_exhausting_the_iterations_ends_the_stage_without_further_model_calls() -> None:
    rig = Rig(
        [tool_call("get_catalog", call_id=str(n)) for n in range(5)] + [final_output(VALID_OUTPUT)],
        max_iterations=3,
        max_tool_calls=10,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "max_iterations")
    assert (outcome.iterations, rig.provider.calls) == (3, 3)


def test_an_expired_stage_deadline_ends_the_stage_without_calling_the_model_again() -> None:
    rig = Rig([tool_call("get_catalog", elapse=50), final_output(VALID_OUTPUT)], stage_timeout=45)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "stage_timeout")
    assert rig.provider.calls == 1


def test_an_expired_global_deadline_is_reported_as_the_analysis_timeout() -> None:
    rig = Rig(
        [tool_call("get_catalog", elapse=30), final_output(VALID_OUTPUT)],
        stage_timeout=45,
        global_timeout=20,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "analysis_timeout")
    assert rig.provider.calls == 1


def test_a_stage_without_time_never_calls_the_model() -> None:
    rig = Rig([final_output(VALID_OUTPUT)])
    rig.clock.advance(60)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "stage_timeout")
    assert rig.provider.calls == 0 and outcome.iterations == 0


def test_the_accumulated_input_budget_stops_the_stage_before_the_next_call() -> None:
    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT)], stage_max_input_chars=300)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "context_budget")
    assert rig.provider.calls == 1


def test_a_context_that_already_exceeds_its_budget_makes_no_model_call() -> None:
    context = AgentContext("INSTRUCCIONES", [], [], limit_reason="context_budget")
    rig = Rig([final_output(VALID_OUTPUT)], context=context)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "context_budget")
    assert rig.provider.calls == 0


# --- Reintentos explícitos -------------------------------------------------------------------


def test_a_transient_error_is_retried_once_and_each_attempt_is_traced_and_counted() -> None:
    rig = Rig(
        [
            failure(LLMProviderUnavailable("x", code="llm_timeout")),
            tool_call("get_catalog"),
            final_output(VALID_OUTPUT),
        ]
    )

    outcome = rig.run()

    assert outcome.status == "completed"
    assert outcome.iterations == 3
    assert [(c.seq, c.attempt, c.status, c.error_code) for c in outcome.llm_calls] == [
        (1, 1, "error", "llm_timeout"),
        (2, 2, "ok", None),
        (3, 1, "ok", None),
    ]
    assert [r.tool_choice for r in rig.provider.requests] == ["required", "required", "auto"]
    assert outcome.llm_calls[0].input_tokens == 0


def test_when_every_attempt_fails_the_stage_fails_after_the_configured_attempts() -> None:
    rig = Rig(
        [
            failure(LLMProviderUnavailable("x", code="llm_timeout")),
            failure(LLMProviderUnavailable("x", code="llm_server_error")),
            final_output(VALID_OUTPUT),
        ]
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "llm_unavailable")
    assert rig.provider.calls == 2
    assert [c.error_code for c in outcome.llm_calls] == ["llm_timeout", "llm_server_error"]


def test_with_a_single_attempt_configured_nothing_is_retried() -> None:
    rig = Rig([failure(LLMProviderUnavailable("x")), final_output(VALID_OUTPUT)], max_attempts=1)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "llm_unavailable")
    assert rig.provider.calls == 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (LLMProviderRejected("x", code="llm_auth_error"), "llm_rejected"),
        (LLMProviderNotConfigured("x"), "llm_not_configured"),
    ],
)
def test_rejections_and_missing_configuration_are_not_retried(
    error: Exception, reason: str
) -> None:
    rig = Rig([failure(error), final_output(VALID_OUTPUT)])  # type: ignore[arg-type]

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", reason)
    assert rig.provider.calls == 1


def test_a_retry_that_would_exceed_the_deadline_is_not_attempted() -> None:
    rig = Rig(
        [failure(LLMProviderUnavailable("x"), elapse=50), final_output(VALID_OUTPUT)],
        stage_timeout=45,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "stage_timeout")
    assert rig.provider.calls == 1


def test_a_retry_that_would_exceed_the_iteration_limit_is_not_attempted() -> None:
    rig = Rig([failure(LLMProviderUnavailable("x")), final_output(VALID_OUTPUT)], max_iterations=1)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "max_iterations")
    assert rig.provider.calls == 1


# --- Salida inválida y reparación ------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        final_output("esto no es JSON"),
        final_output({"summary": "x"}),
        final_output({"summary": "x", "items": [], "extra": 1}),
        final_output(VALID_OUTPUT, incomplete_reason="max_output_tokens"),
        empty_response(),
    ],
)
def test_an_invalid_output_gets_one_repair_and_then_fails(bad: Step) -> None:
    rig = Rig([tool_call("get_catalog"), bad, bad, final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "invalid_output")
    assert (outcome.repair_attempts, outcome.iterations) == (1, 3)
    assert rig.provider.remaining == 1
    repair = rig.provider.requests[2].items[-1]
    assert repair["role"] == "user" and "invalid_output" in repair["content"]


def test_the_repair_can_fix_an_invalid_output() -> None:
    rig = Rig([tool_call("get_catalog"), final_output("{"), final_output(VALID_OUTPUT)])

    outcome = rig.run()

    assert (outcome.status, outcome.repair_attempts, outcome.iterations) == ("completed", 1, 3)
    assert outcome.raw_output == DemoOutput(summary="Sin VPN", items=["uno"])


def test_a_rule_violation_is_repaired_with_its_fixed_code_and_then_fails() -> None:
    def reject(_: BaseModel) -> ValidationReport:
        return ValidationReport(
            ok=False, reason="value_out_of_catalog", summary={"out_of_catalog": 1}
        )

    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT), final_output(VALID_OUTPUT)])

    outcome = rig.run(reject)

    assert (outcome.status, outcome.reason) == ("failed", "invalid_output")
    assert outcome.repair_attempts == 1
    assert "value_out_of_catalog" in rig.provider.requests[2].items[-1]["content"]
    assert outcome.validation is not None and outcome.validation.summary == {"out_of_catalog": 1}


def test_a_validator_can_name_the_stage_failure_reason() -> None:
    def incomplete(_: BaseModel) -> ValidationReport:
        return ValidationReport(
            ok=False, reason="search_missing", failure_reason="incomplete_evidence"
        )

    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT), final_output(VALID_OUTPUT)])

    outcome = rig.run(incomplete)

    assert (outcome.status, outcome.reason) == ("failed", "incomplete_evidence")


def test_a_repair_that_does_not_fit_in_the_iteration_limit_is_a_limit_not_a_failure() -> None:
    rig = Rig(
        [tool_call("get_catalog"), final_output("{"), final_output(VALID_OUTPUT)], max_iterations=2
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "max_iterations")
    assert rig.provider.calls == 2
    assert outcome.repair_attempts == 1


def test_a_repair_that_does_not_fit_in_the_deadline_is_a_limit_not_a_failure() -> None:
    rig = Rig(
        [tool_call("get_catalog"), final_output("{", elapse=50), final_output(VALID_OUTPUT)],
        stage_timeout=45,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("limit_reached", "stage_timeout")
    assert rig.provider.calls == 2


# --- Reutilización y aislamiento -------------------------------------------------------------


def test_the_stage_counters_restart_for_each_run_and_the_context_is_not_mutated() -> None:
    rig = Rig([tool_call("get_catalog"), final_output(VALID_OUTPUT)])
    before = list(rig.context.initial_items)

    rig.run()

    assert list(rig.context.initial_items) == before
    assert rig.harness.run.stage("triage").calls == 1


def test_a_search_result_delivered_during_the_stage_enters_the_registry_of_that_agent() -> None:
    rig = Rig([tool_call("search_similar_tickets", SEARCH), final_output(VALID_OUTPUT)])
    rig.harness.retrieval.results = [similar(11)]

    outcome = rig.run()

    assert outcome.status == "completed"
    assert rig.harness.registry.delivered_ticket_ids("triage") == {11}


# --- Motivos de finalización: códigos fijos compatibles con los contratos ------------------------


def test_every_stage_reason_is_a_fixed_code_that_fits_the_trace_column_without_a_check() -> None:
    from sqlalchemy import CheckConstraint

    from incident_assistant.agents.spec import STAGE_REASONS
    from incident_assistant.db.models import AgentRun

    assert {
        "incomplete_evidence",
        "max_iterations",
        "max_tool_calls",
        "stage_timeout",
    } <= STAGE_REASONS
    assert all(re.fullmatch(r"[a-z_]{1,64}", reason) for reason in STAGE_REASONS)
    reason_column = AgentRun.__table__.c.reason
    assert reason_column.type.length == 64  # type: ignore[attr-defined]
    checks = [
        str(c.sqltext) for c in AgentRun.__table__.constraints if isinstance(c, CheckConstraint)
    ]
    assert not any(re.search(r"\breason\b", sql) for sql in checks)


def test_the_reasons_produced_by_the_runner_belong_to_the_approved_set() -> None:
    from incident_assistant.agents.spec import STAGE_REASONS

    scenarios = [
        Rig([tool_call("get_catalog"), final_output("{"), final_output("{")]),
        Rig([final_output(VALID_OUTPUT), final_output(VALID_OUTPUT)]),
        Rig([failure(LLMProviderRejected("x")), final_output(VALID_OUTPUT)]),
        Rig([failure(LLMProviderUnavailable("x")), failure(LLMProviderUnavailable("x"))]),
        Rig([failure(LLMProviderNotConfigured("x"))]),
        Rig([tool_call("get_catalog", call_id=str(n)) for n in range(5)], max_iterations=2),
        Rig([tool_call("get_catalog"), tool_call("get_catalog")], max_tool_calls=1),
        Rig([tool_call("get_catalog", elapse=50)], stage_timeout=45),
        Rig([tool_call("get_catalog", elapse=30)], stage_timeout=45, global_timeout=20),
    ]

    reasons = {scenario.run().reason for scenario in scenarios}

    assert None not in reasons
    assert reasons <= STAGE_REASONS
