"""Definición del agente Triage: `TriageOutput` con `enum` dinámico y `AgentSpec` (T022).

La salida respeta exactamente agents-and-tools.md §4. Los valores de categoría, prioridad y equipo
se restringen con `enum` construido con el catálogo vigente del análisis, más `null`; con un
catálogo vacío solo admiten `null`. Modelo, razonamiento y límites proceden de la configuración de
I2-A, sin *fallback* ni *routing*.
"""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from incident_assistant.agents.prompts import load_prompt
from incident_assistant.agents.triage import TriageOutput, build_triage_spec, triage_output_model
from incident_assistant.config import Settings
from incident_assistant.llm.schema import strict_json_schema
from incident_assistant.tickets.catalog import Catalog, CatalogEntry
from incident_assistant.tools.contracts import TOOL_MATRIX
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRET_VALUES, FICTITIOUS_SECRETS

pytestmark = pytest.mark.req(
    "002:FR-016", "002:FR-017", "002:FR-018", "002:FR-019", "SC-003", "US2-AS3", "US2-AS4", "MVP-06"
)

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def a_catalog(
    categories: tuple[str, ...] = ("Red", "Software"),
    priorities: tuple[str, ...] = ("2 - High",),
    teams: tuple[str, ...] = ("Network Support",),
) -> Catalog:
    def entries(values: tuple[str, ...]) -> list[CatalogEntry]:
        return [CatalogEntry(value, 1) for value in values]

    return Catalog(entries(categories), entries(priorities), entries(teams), "a" * 64)


def valid_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "summary": "La VPN corporativa no conecta desde esta mañana.",
        "category": {"value": "Red", "justification": "Afecta a la conectividad."},
        "priority": {"value": "2 - High", "justification": "Impacta a varios usuarios."},
        "team": {
            "value": "Network Support",
            "justification": "Los antecedentes van a este equipo.",
        },
        "precedent_ticket_ids": [11, 12],
        "uncertainties": ["No se indica la versión del cliente."],
        "missing_information": [],
    }
    return output | overrides


def settings(**values: Any) -> Settings:
    return Settings(database_url=DATABASE_URL, **values)  # type: ignore[call-arg]


# --- AgentSpec -------------------------------------------------------------------------------


def test_the_spec_takes_model_reasoning_and_limits_from_the_configuration() -> None:
    spec = build_triage_spec(settings(), a_catalog())

    assert spec.name == "triage"
    assert (spec.model, spec.reasoning_effort) == ("gpt-6-luna", "low")
    assert spec.allowed_tools == TOOL_MATRIX["triage"]
    limits = spec.limits
    assert (limits.max_iterations, limits.max_tool_calls, limits.timeout_seconds) == (4, 4, 45)
    assert (limits.context_max_chars, limits.stage_max_input_chars) == (16_000, 48_000)
    assert (limits.tool_result_max_chars, limits.max_output_tokens) == (6_000, 2_000)
    assert limits.max_repair_attempts == 1


def test_the_spec_follows_a_changed_configuration_and_the_prompt_is_versioned() -> None:
    spec = build_triage_spec(
        settings(
            triage_llm_model="otro-modelo",
            triage_llm_reasoning_effort="medium",
            triage_max_iterations=3,
            triage_max_tool_calls=2,
            triage_timeout_seconds=30,
            triage_max_output_tokens=500,
        ),
        a_catalog(),
    )

    assert (spec.model, spec.reasoning_effort) == ("otro-modelo", "medium")
    assert (spec.limits.max_iterations, spec.limits.max_tool_calls) == (3, 2)
    assert (spec.limits.timeout_seconds, spec.limits.max_output_tokens) == (30, 500)
    assert spec.prompt.prompt_version == load_prompt("triage").prompt_version


def test_the_triage_does_not_receive_the_investigators_tools() -> None:
    spec = build_triage_spec(settings(), a_catalog())

    assert "get_ticket_resolutions" not in spec.allowed_tools


# --- Salida: estructura y límites del contrato -----------------------------------------------


def test_the_output_has_exactly_the_contract_fields() -> None:
    schema = strict_json_schema(triage_output_model(a_catalog()))

    assert set(schema["properties"]) == {
        "summary",
        "category",
        "priority",
        "team",
        "precedent_ticket_ids",
        "uncertainties",
        "missing_information",
    }
    for name in ("CategoryProposal", "PriorityProposal", "TeamProposal"):
        assert set(schema["$defs"][name]["properties"]) == {"value", "justification"}


def test_the_strict_schema_requires_every_property_and_forbids_extras() -> None:
    schema = strict_json_schema(triage_output_model(a_catalog()))

    objects = [schema, *schema["$defs"].values()]
    assert len(objects) == 4
    for node in objects:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


@pytest.mark.parametrize(
    "invalid",
    [
        {"summary": ""},
        {"summary": "x" * 601},
        {"precedent_ticket_ids": list(range(1, 12))},
        {"uncertainties": ["x"] * 11},
        {"uncertainties": ["x" * 301]},
        {"missing_information": ["x"] * 11},
        {"missing_information": ["x" * 301]},
        {"category": {"value": "Red", "justification": "x" * 601}},
        {"extra": "no permitido"},
    ],
)
def test_the_contract_bounds_are_enforced(invalid: dict[str, Any]) -> None:
    model = triage_output_model(a_catalog())

    with pytest.raises(ValidationError):
        model.model_validate(valid_output(**invalid))


def test_a_valid_output_is_accepted_at_the_upper_bounds() -> None:
    model = triage_output_model(a_catalog())

    output = model.model_validate(
        valid_output(
            summary="x" * 600,
            precedent_ticket_ids=list(range(1, 11)),
            uncertainties=["u" * 300] * 10,
            missing_information=["m" * 300] * 10,
        )
    )

    assert isinstance(output, TriageOutput)
    assert len(output.precedent_ticket_ids) == 10


# --- Enum dinámico ---------------------------------------------------------------------------


def test_each_dimension_admits_only_its_catalog_values_and_null() -> None:
    model = triage_output_model(a_catalog())
    schema = strict_json_schema(model)

    def allowed(name: str) -> list[Any]:
        branches = schema["$defs"][name]["properties"]["value"]["anyOf"]
        values = [v for branch in branches for v in branch.get("enum", [])]
        return values + [None for branch in branches if branch == {"type": "null"}]

    assert allowed("CategoryProposal") == ["Red", "Software", None]
    assert allowed("PriorityProposal") == ["2 - High", None]
    assert allowed("TeamProposal") == ["Network Support", None]


@pytest.mark.parametrize(
    "field",
    ["category", "priority", "team"],
)
def test_a_value_outside_the_catalog_is_rejected_and_null_is_accepted(field: str) -> None:
    model = triage_output_model(a_catalog())

    with pytest.raises(ValidationError):
        model.model_validate(valid_output(**{field: {"value": "Inventado", "justification": "x"}}))
    accepted = model.model_validate(valid_output(**{field: {"value": None, "justification": "x"}}))
    assert getattr(accepted, field).value is None


def test_an_empty_dimension_only_admits_null() -> None:
    model = triage_output_model(a_catalog(teams=()))
    schema = strict_json_schema(model)

    assert schema["$defs"]["TeamProposal"]["properties"]["value"]["type"] == "null"
    assert (
        model.model_validate(
            valid_output(team={"value": None, "justification": "El catálogo no tiene equipos."})
        ).team.value
        is None
    )
    with pytest.raises(ValidationError):
        model.model_validate(valid_output())  # "Network Support" no existe en este catálogo


def test_a_fully_empty_catalog_yields_a_model_that_only_admits_null_values() -> None:
    model = triage_output_model(a_catalog(categories=(), priorities=(), teams=()))
    nulls = {"value": None, "justification": "Sin catálogo."}

    output = model.model_validate(
        valid_output(
            category=nulls, priority=nulls, team=nulls, missing_information=["Catálogo vacío."]
        )
    )

    assert (output.category.value, output.priority.value, output.team.value) == (None, None, None)


def test_the_enum_follows_the_catalog_of_each_analysis() -> None:
    first = strict_json_schema(triage_output_model(a_catalog(teams=("A",))))
    second = strict_json_schema(triage_output_model(a_catalog(teams=("B",))))

    assert first != second
    assert triage_output_model(a_catalog(teams=("A",))) is not triage_output_model(
        a_catalog(teams=("B",))
    )


def test_sensitive_catalog_values_never_reach_the_json_schema_nor_the_model() -> None:
    sensitive = [FICTITIOUS_SECRETS["api_key"], f"Equipo {FICTITIOUS_PII['email']}"]
    catalog = a_catalog(
        categories=("Red", sensitive[0]),
        priorities=(sensitive[1], "2 - High"),
        teams=(sensitive[1],),
    )
    model = triage_output_model(catalog)

    schema_text = json.dumps(strict_json_schema(model), ensure_ascii=False)

    for value in (*FICTITIOUS_SECRET_VALUES, FICTITIOUS_PII["email"]):
        assert value not in schema_text
    for marker in ("[SECRET", "[EMAIL]"):
        assert marker not in schema_text  # retirados, no sustituidos por su versión enmascarada
    schema = strict_json_schema(model)["$defs"]
    assert schema["CategoryProposal"]["properties"]["value"]["anyOf"][0]["enum"] == ["Red"]
    assert schema["PriorityProposal"]["properties"]["value"]["anyOf"][0]["enum"] == ["2 - High"]
    assert schema["TeamProposal"]["properties"]["value"]["type"] == "null"
    with pytest.raises(ValidationError):
        model.model_validate(valid_output(category={"value": sensitive[0], "justification": "x"}))


def test_the_static_model_is_not_shared_with_the_dynamic_ones() -> None:
    static = TriageOutput.model_validate(
        valid_output(team={"value": "Cualquiera", "justification": "x"})
    )

    assert static.team.value == "Cualquiera"  # la restricción la aporta el modelo dinámico
    with pytest.raises(ValidationError):
        triage_output_model(a_catalog()).model_validate(
            valid_output(team={"value": "Cualquiera", "justification": "x"})
        )
