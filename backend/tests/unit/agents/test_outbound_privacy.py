"""Petición saliente al LLM: nada sensible en ninguno de sus elementos (SC-010, FR-027, R-11).

Etapa completa del Triage con `FakeLLMProvider` que registra cada petición. Se serializa **toda** la
`LLMRequest` (instrucciones, elementos de entrada, contexto de continuación, definiciones de
herramientas y esquema de salida) y se comprueba que ningún secreto ni dato personal ficticio
aparece, ni en el contexto, ni en los resultados de herramientas, ni en los argumentos generados por
el modelo, ni en el `enum` dinámico del catálogo. El comportamiento normal del Triage se mantiene.
"""

import dataclasses
import json
from typing import Any

import pytest

from incident_assistant.agents.runner import AgentRunner
from incident_assistant.agents.spec import StageOutcome
from incident_assistant.agents.triage import build_triage_spec
from incident_assistant.config import Settings
from incident_assistant.llm.base import LLMRequest
from incident_assistant.orchestration.context import ContextService
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.validation import TriageValidation, ValidationService
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.catalog import CatalogEntry, without_sensitive_values
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRET_VALUES, FICTITIOUS_SECRETS
from tests.support.fake_llm_provider import FakeLLMProvider, final_output, tool_call
from tests.support.fake_tool_services import similar
from tests.support.tool_harness import ANALYZED, Harness

pytestmark = pytest.mark.req(
    "002:FR-027", "002:FR-028", "SC-010", "AC-06", "002:R-10", "002:R-11", "002:R-12", "MVP-06"
)

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
SENSITIVE_TEXT = f"Datos: {' '.join(FICTITIOUS_PII.values())}\n" + "\n".join(
    FICTITIOUS_SECRETS.values()
)
SENSITIVE_VALUES = (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values())
# Valores de catálogo con secretos y datos personales: no pueden viajar ni sustituirse.
SENSITIVE_CATALOG = {
    "category": FICTITIOUS_SECRETS["api_key"],
    "priority": f"P1 {FICTITIOUS_PII['email']}",
    "team": FICTITIOUS_PII["phone"],
}


def full_text(request: LLMRequest) -> str:
    return json.dumps(dataclasses.asdict(request), ensure_ascii=False, default=str)


def valid_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "summary": "La VPN corporativa no conecta.",
        "category": {"value": "Red", "justification": "Conectividad."},
        "priority": {"value": "2 - High", "justification": "Varios usuarios."},
        "team": {"value": "Network Support", "justification": "Antecedentes."},
        "precedent_ticket_ids": [11],
        "uncertainties": [],
        "missing_information": [],
    }
    return output | overrides


class Rig:
    def __init__(self, script: list[Any], *, with_sensitive_catalog: bool = True) -> None:
        self.harness = Harness()
        catalog, tickets = self.harness.catalog, self.harness.tickets
        catalog.categories = [CatalogEntry("Red", 5)]
        catalog.priorities = [CatalogEntry("2 - High", 3)]
        catalog.teams = [CatalogEntry("Network Support", 2)]
        if with_sensitive_catalog:
            catalog.categories.append(CatalogEntry(SENSITIVE_CATALOG["category"], 1))
            catalog.priorities.append(CatalogEntry(SENSITIVE_CATALOG["priority"], 1))
            catalog.teams.append(CatalogEntry(SENSITIVE_CATALOG["team"], 1))
        tickets.description = SENSITIVE_TEXT
        tickets.history_contents = [SENSITIVE_TEXT]
        self.harness.retrieval.results = [similar(11, excerpt=SENSITIVE_TEXT)]
        self.settings = Settings(database_url=DATABASE_URL, triage_max_iterations=8)  # type: ignore[call-arg]
        self.catalog = catalog.current()
        self.spec = build_triage_spec(self.settings, self.catalog)
        snapshot = tickets.get_snapshot(ANALYZED)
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

    def run(self) -> StageOutcome:
        deadline = Deadline.start(120, clock=self.harness.clock).stage(45)
        validator = ValidationService().triage_validator(self.catalog, self.harness.run)
        return self.runner.run(self.spec, self.context, self.harness.run, deadline, validator)


def sensitive_flow() -> list[Any]:
    return [
        tool_call("get_catalog", call_id="c1"),
        tool_call(
            "search_similar_tickets",
            {"query_source": "text", "query_text": SENSITIVE_TEXT, "top_k": 3},
            call_id="c2",
        ),
        tool_call("get_ticket_history", {"ticket_id": ANALYZED, "limit": 5}, call_id="c3"),
        tool_call("get_ticket", {"ticket_id": 11}, call_id="c4"),
        final_output("Respuesta fuera de esquema con " + SENSITIVE_TEXT),
        final_output(valid_output()),
    ]


def test_no_sensitive_value_appears_anywhere_in_any_outgoing_request() -> None:
    rig = Rig(sensitive_flow())

    outcome = rig.run()

    assert outcome.status == "completed"
    assert rig.provider.calls == 6
    for request in rig.provider.requests:
        text = full_text(request)
        for value in SENSITIVE_VALUES:
            assert value not in text


def test_sensitive_content_is_masked_not_dropped_in_the_text_that_does_travel() -> None:
    rig = Rig(sensitive_flow())

    rig.run()

    last = full_text(rig.provider.requests[-1])
    assert "[SECRET:" in last
    assert "[EMAIL]" in last


def test_the_arguments_and_the_rejected_answer_forwarded_as_continuation_are_protected() -> None:
    rig = Rig(sensitive_flow())

    rig.run()

    items = list(rig.provider.requests[-1].items)
    calls = [
        i for i in items if i.get("type") == "function_call" and i["name"].startswith("search")
    ]
    (call,) = calls
    arguments = json.loads(call["arguments"])
    assert "[SECRET:" in arguments["query_text"] and "[EMAIL]" in arguments["query_text"]
    assert arguments["query_source"] == "text" and arguments["top_k"] == 3
    answers = [i for i in items if i.get("type") == "message" and i.get("role") == "assistant"]
    (answer,) = answers
    assert "[SECRET:" in answer["content"][0]["text"]


def test_opaque_reasoning_items_are_forwarded_untouched() -> None:
    rig = Rig(sensitive_flow())

    rig.run()

    reasoning = [i for i in rig.provider.requests[-1].items if i.get("type") == "reasoning"]
    assert reasoning and all(i["encrypted_content"] == "opaque" for i in reasoning)


def test_the_catalog_enum_carries_only_safe_values_and_null() -> None:
    rig = Rig(sensitive_flow())

    rig.run()

    schema = rig.provider.requests[0].output_schema.schema["$defs"]

    def values(name: str) -> list[Any]:
        branches = schema[name]["properties"]["value"]["anyOf"]
        return [v for branch in branches for v in branch.get("enum", [])]

    assert values("CategoryProposal") == ["Red"]
    assert values("PriorityProposal") == ["2 - High"]
    assert values("TeamProposal") == ["Network Support"]


def test_context_get_catalog_schema_and_validation_use_the_same_catalog() -> None:
    rig = Rig(sensitive_flow())

    outcome = rig.run()

    first_items = json.loads(rig.provider.requests[0].items[0]["content"])
    in_context = first_items["DATOS_NO_CONFIABLES"]["catalog"]
    tool_output = next(
        i for i in rig.provider.requests[1].items if i.get("type") == "function_call_output"
    )
    from_tool = json.loads(tool_output["output"])
    for dimension in ("categories", "priorities", "teams"):
        assert in_context[dimension] == from_tool[dimension]
    assert [v["value"] for v in in_context["teams"]] == ["Network Support"]
    assert without_sensitive_values(rig.catalog).withheld_values == 3
    assert isinstance(outcome.validation, TriageValidation)
    assert outcome.validation.has_valid_team_proposal is True


def test_a_withheld_catalog_value_is_never_a_valid_assignment() -> None:
    sensitive_team = valid_output(team={"value": SENSITIVE_CATALOG["team"], "justification": "x"})
    script = sensitive_flow()[:4] + [final_output(sensitive_team), final_output(sensitive_team)]
    rig = Rig(script)

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("failed", "invalid_output")
    assert outcome.raw_output is None


def test_normal_triage_behaviour_is_unchanged_without_sensitive_catalog_values() -> None:
    rig = Rig(
        [tool_call("get_catalog", call_id="c1"), final_output(valid_output())],
        with_sensitive_catalog=False,
    )

    outcome = rig.run()

    assert (outcome.status, outcome.reason) == ("completed", None)
    assert isinstance(outcome.validation, TriageValidation)
    assert outcome.validation.has_valid_team_proposal is True
