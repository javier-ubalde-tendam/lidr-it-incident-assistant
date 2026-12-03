"""Contrato del proveedor de lenguaje (contracts/agents-and-tools.md §1; FR-044, MVP-12).

Solo define el contrato: recibe exclusivamente texto ya protegido (sin secretos ni datos personales;
la protección la aplica el llamador). Las implementaciones no registran prompts, argumentos ni
respuestas, y los errores del proveedor se traducen a errores con **código fijo** y sin encadenar
la causa (mismo criterio que el proveedor de embeddings de 001).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

ReasoningEffort = Literal["none", "low", "medium", "high"]
ToolChoice = Literal["auto", "required", "none"]

# Elemento de la entrada de la etapa (mensaje, `function_call`, `function_call_output`,
# razonamiento cifrado): la aplicación los reenvía en cada iteración y no interpreta los opacos.
LLMItem = Mapping[str, Any]


def message_item(role: Literal["user", "assistant", "developer"], text: str) -> LLMItem:
    return {"role": role, "content": text}


def tool_output_item(call_id: str, output: str) -> LLMItem:
    return {"type": "function_call_output", "call_id": call_id, "output": output}


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema estricto (additionalProperties=false)


@dataclass(frozen=True)
class OutputSchema:
    name: str
    schema: dict[str, Any]  # JSON Schema estricto (puede incluir enum dinámico)


@dataclass(frozen=True)
class LLMRequest:
    model: str  # por agente (D-01), p. ej. "gpt-6-luna"
    reasoning_effort: ReasoningEffort
    instructions: str  # mensaje developer: primer elemento de la entrada
    items: Sequence[LLMItem]  # mensajes, function_call y function_call_output de la etapa
    tools: Sequence[ToolDefinition]
    tool_choice: ToolChoice
    output_schema: OutputSchema
    max_output_tokens: int
    timeout_seconds: float  # ≤ plazo restante (lo fija el AgentRunner)


@dataclass(frozen=True)
class ToolCallRequest:
    call_id: str
    name: str
    arguments_json: str  # sin validar


@dataclass(frozen=True)
class LLMUsage:
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int  # incluye los tokens de razonamiento
    reasoning_tokens: int


@dataclass(frozen=True)
class LLMResponse:
    tool_calls: list[ToolCallRequest]
    output_text: str | None  # JSON de salida final (si no hay tool_calls)
    continuation: Sequence[LLMItem]  # elementos opacos a reenviar (razonamiento cifrado, llamadas)
    usage: LLMUsage
    model_returned: str
    latency_ms: int
    incomplete_reason: str | None  # p. ej. "max_output_tokens"


class LLMProviderError(Exception):
    """Error del proveedor con un código de catálogo fijo para trazas y registros."""

    code: str = "llm_provider_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class LLMProviderUnavailable(LLMProviderError):
    """Timeout, conexión, 5xx o límite de tasa (un intento): reintentable por el AgentRunner."""

    code = "llm_unavailable"


class LLMProviderRejected(LLMProviderError):
    """Autenticación, 4xx o rechazo de contenido: no se reintenta."""

    code = "llm_rejected"


class LLMProviderNotConfigured(LLMProviderError):
    """Falta configuración (p. ej. la clave): no se intenta nada más en la ejecución."""

    code = "llm_not_configured"


class LLMProvider(Protocol):
    @property
    def provider_id(self) -> str:
        """Identificador del proveedor, p. ej. `openai`."""
        ...

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Un único intento; los reintentos los decide y traza el `AgentRunner`."""
        ...
