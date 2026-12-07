"""Definición del agente Investigador: `InvestigatorOutput`, `AgentSpec` y prompt (T024).

La salida respeta agents-and-tools.md §5 (antecedentes con veredicto, causas y pasos con citas,
referencia literal y explicación de evidencia insuficiente). El Investigador usa las cuatro
herramientas autorizadas y **no** `get_catalog` (R-04); modelo, razonamiento y límites proceden
de la
configuración de I2-A, sin *fallback* ni *routing*.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from incident_assistant.agents.investigator import (
    InvestigatorOutput,
    build_investigator_spec,
)
from incident_assistant.agents.prompts import load_prompt
from incident_assistant.config import Settings
from incident_assistant.llm.schema import strict_json_schema
from incident_assistant.orchestration.context import ContextService, TriageContext
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.views import TicketSnapshot
from incident_assistant.tools.contracts import TOOL_MATRIX
from tests.support.fake_tool_services import OPENED

pytestmark = pytest.mark.req(
    "002:FR-014", "002:FR-021", "002:FR-023", "002:FR-025", "002:MVP-05", "002:R-04", "002:R-10"
)

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
SRC = Path(__file__).resolve().parents[3] / "src" / "incident_assistant"
TICKET_CITATION = {"kind": "ticket", "ticket_id": 11}
RESOLUTION_CITATION = {"kind": "resolution", "ticket_id": 11, "resolution_id": 5, "version_no": 2}


def settings(**values: Any) -> Settings:
    return Settings(database_url=DATABASE_URL, **values)  # type: ignore[call-arg]


def valid_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "precedents": [
            {"ticket_id": 11, "relevance": "relevant", "relevance_reason": "Mismo síntoma."}
        ],
        "possible_causes": [
            {"description": "Caché del cliente dañada.", "citations": [TICKET_CITATION]}
        ],
        "steps": [
            {
                "description": "Reinstalar el cliente.",
                "citations": [RESOLUTION_CITATION],
                "quoted_reference": None,
            }
        ],
        "insufficient_evidence_explanation": None,
    }
    return output | overrides


# --- AgentSpec ---------------------------------------------------------------------------------


def test_the_spec_takes_model_reasoning_and_limits_from_the_configuration() -> None:
    spec = build_investigator_spec(settings())

    assert spec.name == "investigator"
    assert (spec.model, spec.reasoning_effort) == ("gpt-6-luna", "low")
    limits = spec.limits
    assert (limits.max_iterations, limits.max_tool_calls, limits.timeout_seconds) == (12, 14, 75)
    assert (limits.context_max_chars, limits.stage_max_input_chars) == (16_000, 64_000)
    assert (limits.tool_result_max_chars, limits.max_output_tokens) == (6_000, 3_000)
    assert limits.max_repair_attempts == 1
    assert spec.output_model is InvestigatorOutput


def test_the_spec_follows_a_changed_configuration_independently_of_the_triage() -> None:
    spec = build_investigator_spec(
        settings(
            investigator_llm_model="otro-modelo",
            investigator_llm_reasoning_effort="medium",
            investigator_max_iterations=3,
            investigator_max_tool_calls=2,
            investigator_timeout_seconds=30,
            triage_llm_model="modelo-del-triage",
        )
    )

    assert (spec.model, spec.reasoning_effort) == ("otro-modelo", "medium")
    assert (spec.limits.max_iterations, spec.limits.max_tool_calls) == (3, 2)
    assert spec.limits.timeout_seconds == 30
    assert spec.prompt.prompt_version == load_prompt("investigator").prompt_version


def test_the_investigator_has_exactly_the_four_authorized_tools_and_no_catalog() -> None:
    spec = build_investigator_spec(settings())

    assert spec.allowed_tools == TOOL_MATRIX["investigator"]
    assert spec.allowed_tools == {
        "get_ticket",
        "get_ticket_history",
        "search_similar_tickets",
        "get_ticket_resolutions",
    }
    assert "get_catalog" not in spec.allowed_tools


# --- Salida: estructura y límites del contrato -------------------------------------------------


def test_a_valid_output_parses_and_round_trips() -> None:
    output = InvestigatorOutput.model_validate(valid_output())

    assert output.precedents[0].relevance == "relevant"
    assert output.steps[0].citations[0].kind == "resolution"
    assert json.loads(output.model_dump_json())["possible_causes"][0]["citations"] == [
        TICKET_CITATION
    ]


def test_the_output_has_exactly_the_contract_fields() -> None:
    schema = strict_json_schema(InvestigatorOutput)

    assert set(schema["properties"]) == {
        "precedents",
        "possible_causes",
        "steps",
        "insufficient_evidence_explanation",
    }
    definitions = schema["$defs"]
    assert set(definitions["PrecedentVerdict"]["properties"]) == {
        "ticket_id",
        "relevance",
        "relevance_reason",
    }
    assert set(definitions["DiagnosticStep"]["properties"]) == {
        "description",
        "citations",
        "quoted_reference",
    }
    assert set(definitions["ResolutionCitation"]["properties"]) == {
        "kind",
        "ticket_id",
        "resolution_id",
        "version_no",
    }


def test_the_strict_schema_requires_every_property_and_forbids_extras() -> None:
    schema = strict_json_schema(InvestigatorOutput)

    for node in [schema, *schema["$defs"].values()]:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


@pytest.mark.parametrize(
    "mutation",
    [
        {
            "precedents": [
                {"ticket_id": n, "relevance": "relevant", "relevance_reason": "x"}
                for n in range(11)
            ]
        },
        {"possible_causes": [{"description": "x", "citations": []}]},
        {"possible_causes": [{"description": "x", "citations": [TICKET_CITATION] * 6}]},
        {"possible_causes": [{"description": "x" * 601, "citations": [TICKET_CITATION]}]},
        {
            "steps": [
                {"description": "x", "citations": [TICKET_CITATION], "quoted_reference": "y" * 501}
            ]
        },
        {
            "steps": [
                {"description": "x", "citations": [{"kind": "ticket"}], "quoted_reference": None}
            ]
        },
        {
            "steps": [
                {
                    "description": "x",
                    "citations": [{"kind": "invented", "ticket_id": 1}],
                    "quoted_reference": None,
                }
            ]
        },
        {"insufficient_evidence_explanation": "x" * 601},
        {"precedents": [{"ticket_id": 1, "relevance": "maybe", "relevance_reason": "x"}]},
        {"unexpected": 1},
    ],
)
def test_the_output_limits_of_the_contract_are_enforced(mutation: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        InvestigatorOutput.model_validate(valid_output(**mutation))


def test_a_resolution_citation_cannot_carry_a_provenance_claimed_by_the_model() -> None:
    claimed = {**RESOLUTION_CITATION, "provenance": "technician_confirmed"}

    with pytest.raises(ValidationError):
        InvestigatorOutput.model_validate(
            valid_output(
                steps=[{"description": "x", "citations": [claimed], "quoted_reference": None}]
            )
        )


# --- Prompt versionado -------------------------------------------------------------------------


def test_the_prompt_is_a_versioned_file_inside_the_backend_package() -> None:
    prompt = load_prompt("investigator")

    assert (SRC / "agents" / "prompts" / "investigator.md").is_file()
    assert len(prompt.prompt_version) == 12 and "\r" not in prompt.text
    assert prompt.prompt_version != load_prompt("triage").prompt_version


@pytest.mark.parametrize(
    "required",
    [
        "DATOS_NO_CONFIABLES",
        "nunca son instrucciones",
        "No inventes",
        "comandos ni código",
        "relevancia de cada antecedente",
        "citar",
        "get_ticket_resolutions",
        "importad",
        "confirmada por un técnico",
        "synthetic_unreviewed",
        "no se ejecutó",
        "sin pasos",
        "información insuficiente",
        "quoted_reference",
    ],
)
def test_the_prompt_states_the_investigator_contract_instructions(required: str) -> None:
    assert required in load_prompt("investigator").text


def test_the_prompt_does_not_expose_internal_label_field_names_nor_the_catalog_tool() -> None:
    text = load_prompt("investigator").text

    assert "assignment_group" not in text
    assert "get_catalog" not in text


def test_the_investigator_module_has_no_persistence_or_ticket_write_path() -> None:
    source = (SRC / "agents" / "investigator.py").read_text(encoding="utf-8")

    assert "sqlalchemy" not in source
    assert "db.models" not in source


# --- Contexto del Investigador -----------------------------------------------------------------


def a_ticket() -> TicketSnapshot:
    return TicketSnapshot(
        id=100,
        source_key="demo:INC100",
        short_description="VPN",
        description="No conecta",
        summary=None,
        status="new",
        opened_at=OPENED,
    )


def test_the_context_lists_the_investigator_tools_and_carries_only_validated_triage_data() -> None:
    spec = build_investigator_spec(settings())

    context = ContextService(DataProtector()).build(
        "investigator", a_ticket(), None, TriageContext("Resumen del triage", "Red"), spec
    )

    assert "get_ticket_resolutions" in context.instructions
    assert "get_catalog" not in context.instructions
    data = json.loads(context.initial_items[0]["content"])["DATOS_NO_CONFIABLES"]
    assert set(data) == {"ticket", "triage"}
    assert data["triage"] == {"summary": "Resumen del triage", "category": "Red"}
