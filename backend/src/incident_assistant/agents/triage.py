"""Agente Triage: salida estructurada con `enum` dinámico y definición declarativa (T022).

`TriageOutput` es la salida del contrato (agents-and-tools.md §4). Los valores de categoría,
prioridad y equipo proceden del **catálogo vigente del análisis** o son `null`:
`triage_output_model` construye, para cada análisis, un modelo cuyo esquema JSON restringe cada
dimensión con un `enum` de los valores del catálogo (solo `null` si la dimensión está vacía). Las
reglas deterministas posteriores (`ValidationService.validate_triage`) revalidan el resultado: el
`enum` guía al modelo, no sustituye a la validación.

Las propuestas son datos generados, separados de las etiquetas originales del ticket, que este
módulo nunca lee ni modifica (no tiene acceso a persistencia).
"""

from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, create_model

from incident_assistant.agents.prompts import VersionedPrompt, load_prompt
from incident_assistant.agents.spec import AgentLimits, AgentSpec
from incident_assistant.config import Settings
from incident_assistant.tickets.catalog import Catalog, CatalogEntry, without_sensitive_values
from incident_assistant.tools.contracts import TOOL_MATRIX

TRIAGE_PROMPT = "triage"
ShortText = Annotated[str, StringConstraints(max_length=300)]


class ValueProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(
        description="Valor propuesto del catálogo vigente, o null si no hay base suficiente."
    )
    justification: str = Field(max_length=600, description="Justificación breve (≤ 600).")


class TriageOutput(BaseModel):
    """Salida del Triage; el modelo estático admite cualquier texto: úsese `triage_output_model`."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=600, description="Resumen del incidente (1–600).")
    category: ValueProposal
    priority: ValueProposal
    team: ValueProposal
    precedent_ticket_ids: list[int] = Field(
        max_length=10,
        description="Identificadores de antecedentes devueltos por las herramientas y usados "
        "para justificar la propuesta (≤ 10).",
    )
    uncertainties: list[ShortText] = Field(max_length=10, description="Incertidumbres (≤ 10).")
    missing_information: list[ShortText] = Field(
        max_length=10, description="Información que falta para decidir (≤ 10)."
    )


def _proposal_model(name: str, entries: list[CatalogEntry]) -> type[ValueProposal]:
    values = tuple(dict.fromkeys(entry.value for entry in entries))
    value_type: Any = (cast(Any, Literal)[values] | None) if values else None
    return create_model(
        f"{name}Proposal",
        __base__=ValueProposal,
        value=(
            value_type,
            Field(description="Valor del catálogo vigente, o null si no hay base suficiente."),
        ),
    )


def triage_output_model(catalog: Catalog) -> type[TriageOutput]:
    """Modelo de salida con el `enum` del catálogo del análisis (y `null`) en cada dimensión.

    El esquema viaja al proveedor: solo incluye valores del catálogo transmisible
    (`without_sensitive_values`), los mismos que ven el contexto, `get_catalog` y la validación.
    """
    catalog = without_sensitive_values(catalog)
    return create_model(
        "TriageOutput",
        __base__=TriageOutput,
        category=(_proposal_model("Category", catalog.categories), ...),
        priority=(_proposal_model("Priority", catalog.priorities), ...),
        team=(_proposal_model("Team", catalog.teams), ...),
    )


def triage_limits(settings: Settings) -> AgentLimits:
    return AgentLimits(
        max_iterations=settings.triage_max_iterations,
        max_tool_calls=settings.triage_max_tool_calls,
        timeout_seconds=settings.triage_timeout_seconds,
        context_max_chars=settings.context_max_chars,
        stage_max_input_chars=settings.triage_stage_max_input_chars,
        tool_result_max_chars=settings.tool_result_max_chars,
        max_output_tokens=settings.triage_max_output_tokens,
    )


def build_triage_spec(
    settings: Settings, catalog: Catalog, *, prompt: VersionedPrompt | None = None
) -> AgentSpec:
    """`AgentSpec` del Triage con modelo, razonamiento y límites de la configuración."""
    return AgentSpec(
        name="triage",
        model=settings.triage_llm_model,
        reasoning_effort=settings.triage_llm_reasoning_effort,
        prompt=prompt or load_prompt(TRIAGE_PROMPT),
        allowed_tools=TOOL_MATRIX["triage"],
        output_model=triage_output_model(catalog),
        limits=triage_limits(settings),
    )
