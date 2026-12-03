"""Proveedor de lenguaje guionizado para pruebas unitarias (T021; aplazado desde T016).

Vive solo en `tests/support/`: **no** es seleccionable por configuración, la factoría del producto
nunca lo devuelve y **no** acredita requisitos de IA real (Constitution IV; D-10). Reproduce el
contrato `LLMProvider`: cada llamada a `generate` consume el siguiente paso del guion y registra la
petición recibida, de modo que las pruebas pueden inspeccionar exactamente lo enviado al proveedor
(p. ej. la ausencia de etiquetas, secretos y datos personales). Una llamada sin paso guionizado
falla de forma ruidosa: así se detecta cualquier llamada adicional al modelo.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from incident_assistant.llm.base import (
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMUsage,
    ToolCallRequest,
)

DEFAULT_MODEL_RETURNED = "gpt-6-luna-fake"
DEFAULT_USAGE = LLMUsage(
    input_tokens=100, cached_input_tokens=20, output_tokens=50, reasoning_tokens=10
)


class ScriptExhausted(AssertionError):
    """El modelo simulado recibió una llamada que el guion no preveía."""


@dataclass(frozen=True)
class Step:
    """Un paso del guion: una respuesta o un error, con el tiempo simulado que consume."""

    response: LLMResponse | None = None
    error: LLMProviderError | None = None
    elapse: float = 0.0


def tool_call(
    name: str,
    arguments: dict[str, Any] | str | None = None,
    *,
    call_id: str = "call-1",
    usage: LLMUsage = DEFAULT_USAGE,
    model_returned: str = DEFAULT_MODEL_RETURNED,
    elapse: float = 0.0,
    reasoning: bool = True,
) -> Step:
    """Respuesta que pide ejecutar una herramienta (`arguments` sin validar, como en el contrato)"""
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments or {})
    return tool_calls(
        [ToolCallRequest(call_id, name, raw)], usage, model_returned, elapse, reasoning
    )


def tool_calls(
    calls: list[ToolCallRequest],
    usage: LLMUsage = DEFAULT_USAGE,
    model_returned: str = DEFAULT_MODEL_RETURNED,
    elapse: float = 0.0,
    reasoning: bool = True,
) -> Step:
    continuation: list[dict[str, Any]] = []
    if reasoning:  # elemento opaco que la aplicación debe reenviar sin interpretarlo
        continuation.append({"type": "reasoning", "id": "rs_fake", "encrypted_content": "opaque"})
    continuation.extend(
        {
            "type": "function_call",
            "call_id": c.call_id,
            "name": c.name,
            "arguments": c.arguments_json,
        }
        for c in calls
    )
    response = LLMResponse(
        tool_calls=list(calls),
        output_text=None,
        continuation=continuation,
        usage=usage,
        model_returned=model_returned,
        latency_ms=5,
        incomplete_reason=None,
    )
    return Step(response=response, elapse=elapse)


def final_output(
    output: dict[str, Any] | str,
    *,
    usage: LLMUsage = DEFAULT_USAGE,
    model_returned: str = DEFAULT_MODEL_RETURNED,
    incomplete_reason: str | None = None,
    elapse: float = 0.0,
) -> Step:
    """Respuesta final con la salida estructurada (JSON) o un texto arbitrario."""
    text = output if isinstance(output, str) else json.dumps(output)
    message = {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": text}],
    }
    response = LLMResponse(
        tool_calls=[],
        output_text=text,
        continuation=[message],
        usage=usage,
        model_returned=model_returned,
        latency_ms=5,
        incomplete_reason=incomplete_reason,
    )
    return Step(response=response, elapse=elapse)


def empty_response(usage: LLMUsage = DEFAULT_USAGE) -> Step:
    """Respuesta sin llamadas ni texto."""
    response = LLMResponse([], None, [], usage, DEFAULT_MODEL_RETURNED, 5, None)
    return Step(response=response)


def failure(error: LLMProviderError, *, elapse: float = 0.0) -> Step:
    return Step(error=error, elapse=elapse)


@dataclass
class FakeLLMProvider:
    script: Iterable[Step] = ()
    tick: Callable[[float], None] | None = None  # avanza el reloj simulado de la prueba
    requests: list[LLMRequest] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._steps = list(self.script)
        self._position = 0

    @property
    def provider_id(self) -> str:
        return "fake"

    @property
    def calls(self) -> int:
        return len(self.requests)

    @property
    def remaining(self) -> int:
        return len(self._steps) - self._position

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self._position >= len(self._steps):
            raise ScriptExhausted("FakeLLMProvider: llamada al modelo no guionizada")
        step = self._steps[self._position]
        self._position += 1
        if step.elapse and self.tick is not None:
            self.tick(step.elapse)
        if step.error is not None:
            raise step.error
        assert step.response is not None
        return step.response

    def sent_text(self) -> str:
        """Todo el texto enviado al proveedor: instrucciones, elementos y herramientas."""
        return json.dumps(
            [
                {
                    "instructions": r.instructions,
                    "items": list(r.items),
                    "tools": [t.name for t in r.tools],
                }
                for r in self.requests
            ],
            ensure_ascii=False,
            default=str,
        )
