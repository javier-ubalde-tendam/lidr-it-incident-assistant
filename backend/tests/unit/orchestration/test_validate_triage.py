"""`ValidationService.validate_triage`: reglas deterministas 1–5 (T022; agents-and-tools.md §4).

1. valores ∈ catálogo del análisis o `null`; 2. `precedent_ticket_ids` ⊆ entregados al Triage (los
demás se eliminan y se cuentan); 3. `null` exige un motivo; 4. `has_valid_team_proposal` solo con un
equipo válido; 5. al menos una herramienta ejecutada. Un equipo inexistente nunca se convierte en
una asignación válida y el catálogo vacío o incompleto es un resultado válido con `null`.
"""

from typing import Any

import pytest

from incident_assistant.agents.triage import TriageOutput
from incident_assistant.orchestration.validation import ValidationService
from incident_assistant.tickets.catalog import Catalog, CatalogEntry
from tests.support.builders import FICTITIOUS_SECRETS

pytestmark = pytest.mark.req(
    "002:FR-016",
    "002:FR-017",
    "002:FR-018",
    "002:FR-019",
    "SC-003",
    "US2-AS3",
    "US2-AS4",
    "MVP-06",
    "R-12",
)

DELIVERED = frozenset({11, 12})


def a_catalog(
    categories: tuple[str, ...] = ("Red", "Software"),
    priorities: tuple[str, ...] = ("2 - High",),
    teams: tuple[str, ...] = ("Network Support",),
) -> Catalog:
    def entries(values: tuple[str, ...]) -> list[CatalogEntry]:
        return [CatalogEntry(value, 1) for value in values]

    return Catalog(entries(categories), entries(priorities), entries(teams), "a" * 64)


def an_output(**overrides: Any) -> TriageOutput:
    values: dict[str, Any] = {
        "summary": "La VPN no conecta.",
        "category": {"value": "Red", "justification": "Conectividad."},
        "priority": {"value": "2 - High", "justification": "Varios usuarios."},
        "team": {"value": "Network Support", "justification": "Antecedentes."},
        "precedent_ticket_ids": [11, 12],
        "uncertainties": [],
        "missing_information": [],
    }
    return TriageOutput.model_validate(values | overrides)


def validate(output: TriageOutput, **overrides: Any) -> Any:
    arguments: dict[str, Any] = {
        "catalog": a_catalog(),
        "delivered_ticket_ids": DELIVERED,
        "executed_tool_calls": 2,
    }
    return ValidationService().validate_triage(output, **(arguments | overrides))


def null_value(reason: str = "Sin base suficiente.") -> dict[str, Any]:
    return {"value": None, "justification": reason}


# --- Salida válida ---------------------------------------------------------------------------


def test_a_valid_output_is_accepted_unchanged_with_a_valid_team_proposal() -> None:
    report = validate(an_output())

    assert report.ok and report.reason is None
    assert report.has_valid_team_proposal is True
    assert report.output == an_output()
    assert report.summary == {"out_of_catalog": 0, "precedents_removed": 0}


# --- Regla 1: catálogo del análisis ----------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value", "count"),
    [("category", "Inventada", 1), ("priority", "9 - Nueva", 1), ("team", "Equipo Fantasma", 1)],
)
def test_a_value_outside_the_analysis_catalog_is_rejected_and_counted(
    field: str, value: str, count: int
) -> None:
    output = TriageOutput.model_validate(
        an_output().model_dump() | {field: {"value": value, "justification": "x"}}
    )

    report = validate(output)

    assert not report.ok
    assert report.reason == "value_out_of_catalog"
    assert report.summary["out_of_catalog"] == count
    assert report.failure_reason == "invalid_output"
    assert report.has_valid_team_proposal is False


def test_an_invented_team_never_becomes_a_valid_team_proposal() -> None:
    output = TriageOutput.model_validate(
        an_output().model_dump() | {"team": {"value": "Equipo Fantasma", "justification": "x"}}
    )

    assert validate(output).has_valid_team_proposal is False


def test_the_catalog_used_is_the_one_of_the_analysis_not_a_later_one() -> None:
    later = a_catalog(teams=("Otro equipo",))

    assert validate(an_output(), catalog=later).ok is False


# --- Regla 2: antecedentes entregados --------------------------------------------------------


def test_precedents_not_delivered_to_the_triage_are_removed_and_counted() -> None:
    report = validate(an_output(precedent_ticket_ids=[11, 99, 12, 77]))

    assert report.ok
    assert report.output.precedent_ticket_ids == [11, 12]
    assert report.summary["precedents_removed"] == 2


def test_duplicated_precedents_are_cited_once() -> None:
    report = validate(an_output(precedent_ticket_ids=[11, 11, 12]))

    assert report.output.precedent_ticket_ids == [11, 12]
    assert report.summary["precedents_removed"] == 1


def test_without_delivered_precedents_no_citation_survives() -> None:
    report = validate(an_output(), delivered_ticket_ids=frozenset())

    assert report.ok and report.output.precedent_ticket_ids == []
    assert report.summary["precedents_removed"] == 2


# --- Regla 3: null con motivo ----------------------------------------------------------------


def test_a_null_value_with_an_uncertainty_or_missing_information_is_valid() -> None:
    with_uncertainty = validate(
        an_output(team=null_value(), uncertainties=["No hay antecedentes concluyentes."])
    )
    with_missing = validate(
        an_output(priority=null_value(), missing_information=["Número de usuarios afectados."])
    )

    assert with_uncertainty.ok and with_missing.ok
    assert with_uncertainty.has_valid_team_proposal is False
    assert with_missing.has_valid_team_proposal is True


def test_a_null_value_without_any_reason_is_rejected() -> None:
    report = validate(an_output(team=null_value()))

    assert not report.ok
    assert report.reason == "null_without_reason"
    assert report.failure_reason == "invalid_output"


# --- Regla 4: propuesta de equipo ------------------------------------------------------------


def test_the_team_proposal_is_valid_only_with_a_team_from_the_catalog() -> None:
    assert validate(an_output()).has_valid_team_proposal is True
    assert (
        validate(an_output(team=null_value(), missing_information=["x"])).has_valid_team_proposal
        is False
    )


def test_a_withheld_sensitive_catalog_value_is_never_a_valid_assignment() -> None:
    sensitive = FICTITIOUS_SECRETS["api_key"]
    catalog = a_catalog(teams=("Network Support", sensitive))
    output = TriageOutput.model_validate(
        an_output().model_dump() | {"team": {"value": sensitive, "justification": "x"}}
    )

    report = validate(output, catalog=catalog)

    assert not report.ok
    assert report.reason == "value_out_of_catalog"
    assert report.has_valid_team_proposal is False
    assert validate(an_output(), catalog=catalog).has_valid_team_proposal is True


# --- Catálogo vacío o incompleto, información insuficiente -----------------------------------


def test_an_empty_catalog_is_a_valid_scenario_with_null_values_and_a_reason() -> None:
    output = an_output(
        category=null_value("El catálogo no tiene categorías."),
        priority=null_value("El catálogo no tiene prioridades."),
        team=null_value("El catálogo no tiene equipos."),
        precedent_ticket_ids=[],
        missing_information=["Catálogo vacío."],
    )

    report = validate(output, catalog=a_catalog(categories=(), priorities=(), teams=()))

    assert report.ok
    assert report.has_valid_team_proposal is False
    assert (report.output.team.value, report.output.category.value) == (None, None)


def test_an_incomplete_catalog_without_teams_allows_categories_but_no_team() -> None:
    output = an_output(team=null_value("No hay equipos."), missing_information=["Equipos."])

    report = validate(output, catalog=a_catalog(teams=()))

    assert report.ok
    assert report.has_valid_team_proposal is False
    assert report.output.category.value == "Red"


def test_any_team_is_rejected_when_the_catalog_has_no_teams() -> None:
    report = validate(an_output(), catalog=a_catalog(teams=()))

    assert not report.ok
    assert report.reason == "value_out_of_catalog"


def test_insufficient_information_is_a_valid_result_with_uncertainties() -> None:
    output = an_output(
        category=null_value(),
        priority=null_value(),
        team=null_value(),
        precedent_ticket_ids=[],
        uncertainties=["El ticket no describe el síntoma."],
        missing_information=["Descripción del fallo."],
    )

    report = validate(output)

    assert report.ok and report.has_valid_team_proposal is False


# --- Regla 5: herramientas ejecutadas --------------------------------------------------------


def test_an_output_without_any_executed_tool_is_rejected() -> None:
    report = validate(an_output(), executed_tool_calls=0)

    assert not report.ok
    assert report.reason == "tools_not_used"
    assert report.failure_reason == "tools_not_used"


# --- Sin efectos sobre los datos del ticket --------------------------------------------------


def test_validation_is_pure_and_never_mutates_the_model_output() -> None:
    output = an_output(precedent_ticket_ids=[11, 99])

    report = validate(output)

    assert output.precedent_ticket_ids == [11, 99]
    assert report.output is not output
