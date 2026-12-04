"""Agente Investigador: salida estructurada con citas y definición declarativa (T024).

`InvestigatorOutput` es la salida del contrato (agents-and-tools.md §5): un veredicto de relevancia
por antecedente entregado, causas y pasos con citas a tickets o a la **versión** exacta de una
resolución, una referencia literal opcional y la explicación de evidencia insuficiente. Las reglas
deterministas (citas a contenido entregado, situación de evidencia, comandos) las aplica
`ValidationService.validate_investigation`: el esquema guía al modelo, no sustituye a la validación.

Las citas no llevan procedencia ni estado de validación: los declara la aplicación a partir de lo
entregado y de la base de datos, nunca el modelo (FR-023). Este módulo es solo datos y no tiene
acceso a persistencia.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from incident_assistant.agents.prompts import VersionedPrompt, load_prompt
from incident_assistant.agents.spec import AgentLimits, AgentSpec
from incident_assistant.config import Settings
from incident_assistant.tools.contracts import MAX_DELIVERED_PRECEDENTS, TOOL_MATRIX

INVESTIGATOR_PROMPT = "investigator"
MAX_PRECEDENTS = MAX_DELIVERED_PRECEDENTS["investigator"]
MAX_CITATIONS = 5
ReasonText = Annotated[str, StringConstraints(max_length=300)]
Description = Annotated[str, StringConstraints(min_length=1, max_length=600)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PrecedentVerdict(_Strict):
    ticket_id: int = Field(description="Identificador de un antecedente que te han entregado.")
    relevance: Literal["relevant", "not_relevant"]
    relevance_reason: ReasonText = Field(description="Motivo breve del veredicto (≤ 300).")


class TicketCitation(_Strict):
    kind: Literal["ticket"]
    ticket_id: int


class ResolutionCitation(_Strict):
    kind: Literal["resolution"]
    ticket_id: int
    resolution_id: int
    version_no: int = Field(description="Versión exacta de la resolución que te entregaron.")


Citation = TicketCitation | ResolutionCitation


class PossibleCause(_Strict):
    description: Description
    citations: list[Citation] = Field(
        min_length=1, max_length=MAX_CITATIONS, description="De 1 a 5 citas a evidencia recibida."
    )


class DiagnosticStep(_Strict):
    description: Description
    citations: list[Citation] = Field(
        min_length=1, max_length=MAX_CITATIONS, description="De 1 a 5 citas a evidencia recibida."
    )
    quoted_reference: str | None = Field(
        max_length=500,
        description="Fragmento literal de una fuente citada, o null. Nunca un comando inventado.",
    )


class InvestigatorOutput(_Strict):
    precedents: list[PrecedentVerdict] = Field(
        max_length=MAX_PRECEDENTS,
        description="Un veredicto de relevancia por cada antecedente entregado (≤ 10).",
    )
    possible_causes: list[PossibleCause] = Field(max_length=5, description="Causas (≤ 5).")
    steps: list[DiagnosticStep] = Field(max_length=8, description="Pasos (≤ 8).")
    insufficient_evidence_explanation: str | None = Field(
        max_length=600,
        description="Obligatoria si la evidencia es insuficiente; null en otro caso.",
    )


def investigator_limits(settings: Settings) -> AgentLimits:
    return AgentLimits(
        max_iterations=settings.investigator_max_iterations,
        max_tool_calls=settings.investigator_max_tool_calls,
        timeout_seconds=settings.investigator_timeout_seconds,
        context_max_chars=settings.context_max_chars,
        stage_max_input_chars=settings.investigator_stage_max_input_chars,
        tool_result_max_chars=settings.tool_result_max_chars,
        max_output_tokens=settings.investigator_max_output_tokens,
    )


def build_investigator_spec(
    settings: Settings, *, prompt: VersionedPrompt | None = None
) -> AgentSpec:
    """`AgentSpec` del Investigador con modelo, razonamiento y límites de la configuración."""
    return AgentSpec(
        name="investigator",
        model=settings.investigator_llm_model,
        reasoning_effort=settings.investigator_llm_reasoning_effort,
        prompt=prompt or load_prompt(INVESTIGATOR_PROMPT),
        allowed_tools=TOOL_MATRIX["investigator"],
        output_model=InvestigatorOutput,
        limits=investigator_limits(settings),
    )
