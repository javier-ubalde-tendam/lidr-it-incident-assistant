"""Definición declarativa de un agente y resultado de su etapa (contracts/agents-and-tools.md §2).

`AgentSpec` es solo datos: nombre, modelo y razonamiento, prompt versionado, herramientas
autorizadas, esquema de salida y límites. El `AgentRunner` es el único motor que los ejecuta.
`ValidationReport` es el resultado de las reglas deterministas de cada agente
(`ValidationService`, orquestación) y vive aquí para que el motor no dependa de esa capa.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from incident_assistant.agents.prompts import VersionedPrompt
from incident_assistant.llm.base import ReasoningEffort

StageStatus = Literal["completed", "limit_reached", "failed"]
AgentName = Literal["triage", "investigator"]
# Motivos de finalización de etapa (`agent_runs.reason`, VARCHAR(64) sin `CHECK`; data-model §2.4
# deja el catálogo abierto con «…»). Códigos fijos: `incomplete_evidence` lo emite el Investigador
# (I2-C); `analysis_timeout` coincide con el `status_reason` global del análisis.
STAGE_REASONS = frozenset(
    {
        "incomplete_evidence",
        "invalid_output",
        "tools_not_used",
        "max_iterations",
        "max_tool_calls",
        "stage_timeout",
        "analysis_timeout",
        "context_budget",
        "llm_unavailable",
        "llm_rejected",
        "llm_not_configured",
        "llm_error",
        "database_error",
        "insufficient_ticket_text",
    }
)


@dataclass(frozen=True)
class AgentLimits:
    max_iterations: int
    max_tool_calls: int
    timeout_seconds: float
    context_max_chars: int
    stage_max_input_chars: int
    tool_result_max_chars: int
    max_output_tokens: int
    max_repair_attempts: int = 1


@dataclass(frozen=True)
class AgentSpec:
    name: AgentName
    model: str
    reasoning_effort: ReasoningEffort
    prompt: VersionedPrompt
    allowed_tools: frozenset[str]
    output_model: type[BaseModel]
    limits: AgentLimits


@dataclass(frozen=True)
class ValidationReport:
    """Resultado de las reglas deterministas sobre la salida de un agente.

    `reason` es un código fijo (sin texto sensible) que el motor usa para pedir una única
    reparación, con `detail` opcional (solo identificadores numéricos de la propia ejecución);
    `summary` son recuentos para `agent_runs.validation_summary`; `output` es la salida saneada
    (p. ej. sin los antecedentes no entregados) cuando `ok`.
    """

    ok: bool
    reason: str | None = None
    summary: Mapping[str, int] = field(default_factory=dict)
    output: BaseModel | None = None
    failure_reason: str = "invalid_output"  # `agent_runs.reason` si la reparación no basta
    detail: str | None = None


class ValidationUnavailable(Exception):
    """La validación no pudo comprobarse (p. ej. error de base de datos): la etapa falla con
    `reason` sin gastar una reparación, porque repetir la petición al modelo no la arreglaría."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class LLMCallTrace:
    """Un intento de llamada al LLM (`agent_runs.llm_calls`): solo recuentos y códigos fijos."""

    seq: int
    attempt: int
    model_returned: str | None
    status: Literal["ok", "error"]
    latency_ms: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    error_code: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "attempt": self.attempt,
            "model_returned": self.model_returned,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "output_tokens": self.output_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class StageOutcome:
    status: StageStatus
    reason: str | None  # código fijo (p. ej. `incomplete_evidence`, `max_iterations`)
    raw_output: BaseModel | None  # salida validada por esquema, antes de las reglas deterministas
    iterations: int
    tool_calls: int
    repair_attempts: int
    llm_calls: tuple[LLMCallTrace, ...] = ()
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: Decimal | None = None
    model_returned: str | None = None
    validation: ValidationReport | None = None
