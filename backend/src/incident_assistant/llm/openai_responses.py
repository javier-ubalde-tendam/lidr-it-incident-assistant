"""Proveedor de lenguaje de OpenAI mediante la Responses API y el SDK oficial (R-01, R-02).

Cada llamada a `generate` es **un** intento: el cliente se construye con `max_retries=0` y los
reintentos los decide y traza el `AgentRunner` (`LLM_MAX_ATTEMPTS`). Sin estado en el proveedor
(`store=False`, que **no** equivale a *Zero Data Retention*): el historial de la etapa lo gestiona
la aplicación y se reenvía en cada iteración junto con el razonamiento cifrado. Sin *routing* ni
*fallback* entre modelos. Recibe solo texto ya protegido; no registra textos y los errores del SDK
(cuyo mensaje puede incluir fragmentos de la petición) se traducen a códigos fijos sin encadenar la
causa.
"""

import logging
import time
from typing import Any

import openai
from openai import OpenAI

from incident_assistant.llm.base import (
    LLMItem,
    LLMProviderError,
    LLMProviderRejected,
    LLMProviderUnavailable,
    LLMRequest,
    LLMResponse,
    LLMUsage,
    ToolCallRequest,
    ToolDefinition,
)
from incident_assistant.logging_setup import LLM_CALL_EVENT

logger = logging.getLogger(__name__)

PROVIDER_ID = "openai"
SERVER_ERROR_STATUS = 500
AUTH_STATUSES = frozenset({401, 403})
TIMEOUT_STATUS = 408
RATE_LIMIT_STATUS = 429
QUOTA_ERROR_CODE = "insufficient_quota"
TRANSIENT_RESPONSE_ERRORS = {
    "server_error": "llm_server_error",
    "rate_limit_exceeded": "llm_rate_limited",
}


class OpenAIResponsesProvider:
    def __init__(self, *, api_key: str, client: OpenAI | None = None) -> None:
        self.client = client or OpenAI(api_key=api_key, max_retries=0)

    @property
    def provider_id(self) -> str:
        return PROVIDER_ID

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.monotonic()
        try:
            response = self._create(request)
            result = _normalize(response, latency_ms=_elapsed_ms(started))
        except LLMProviderError as error:
            _log_call(request, started, outcome="error", error_code=error.code)
            raise
        _log_call(request, started, outcome="ok", usage=result.usage)
        return result

    def _create(self, request: LLMRequest) -> Any:
        try:
            return self.client.responses.create(**_parameters(request))
        except openai.APITimeoutError:
            raise LLMProviderUnavailable(
                "El proveedor de lenguaje no responde.", code="llm_timeout"
            ) from None
        except openai.APIConnectionError:
            raise LLMProviderUnavailable(
                "No se puede conectar con el proveedor de lenguaje.", code="llm_connection_error"
            ) from None
        except openai.APIStatusError as error:
            raise _status_error(error) from None
        except openai.OpenAIError:
            raise LLMProviderRejected(
                "El proveedor de lenguaje ha rechazado la petición."
            ) from None


def _parameters(request: LLMRequest) -> dict[str, Any]:
    parameters: dict[str, Any] = {
        "model": request.model,
        "reasoning": {"effort": request.reasoning_effort},
        "input": [{"role": "developer", "content": request.instructions}, *request.items],
        "store": False,
        "include": ["reasoning.encrypted_content"],
        "parallel_tool_calls": False,
        "text": {
            "format": {
                "type": "json_schema",
                "name": request.output_schema.name,
                "schema": request.output_schema.schema,
                "strict": True,
            }
        },
        "max_output_tokens": request.max_output_tokens,
        "timeout": request.timeout_seconds,
    }
    if request.tools:
        parameters["tools"] = [_tool(tool) for tool in request.tools]
        parameters["tool_choice"] = request.tool_choice
    return parameters


def _tool(tool: ToolDefinition) -> dict[str, Any]:
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description,
        "parameters": tool.parameters,
        "strict": True,
    }


def _status_error(error: openai.APIStatusError) -> LLMProviderError:
    status = error.status_code
    if status == RATE_LIMIT_STATUS:
        if getattr(error, "code", None) == QUOTA_ERROR_CODE:
            return LLMProviderRejected(
                "Cuota del proveedor de lenguaje agotada.", code="llm_quota_exceeded"
            )
        return LLMProviderUnavailable(
            "Límite de tasa del proveedor de lenguaje.", code="llm_rate_limited"
        )
    if status >= SERVER_ERROR_STATUS:
        return LLMProviderUnavailable(
            "El proveedor de lenguaje no está disponible.", code="llm_server_error"
        )
    if status == TIMEOUT_STATUS:
        return LLMProviderUnavailable("El proveedor de lenguaje no responde.", code="llm_timeout")
    if status in AUTH_STATUSES:
        return LLMProviderRejected(
            "El proveedor de lenguaje ha rechazado las credenciales.", code="llm_auth_error"
        )
    return LLMProviderRejected(
        "El proveedor de lenguaje ha rechazado la petición.", code="llm_bad_request"
    )


def _normalize(response: Any, *, latency_ms: int) -> LLMResponse:
    try:
        output = list(response.output)
        status = response.status
        model_returned = str(response.model)
        usage = _usage(response.usage)
        incomplete = getattr(response.incomplete_details, "reason", None)
        failure = getattr(response.error, "code", None)
    except AttributeError, TypeError:
        raise _invalid_response() from None
    if status == "failed":
        raise _failed_response(failure)
    tool_calls: list[ToolCallRequest] = []
    texts: list[str] = []
    for item in output:
        kind = getattr(item, "type", None)
        if kind == "function_call":
            tool_calls.append(ToolCallRequest(item.call_id, item.name, item.arguments))
        elif kind == "message":
            texts.append(_message_text(item))
    return LLMResponse(
        tool_calls=tool_calls,
        output_text="".join(texts) if texts and not tool_calls else None,
        continuation=[_opaque(item) for item in output],
        usage=usage,
        model_returned=model_returned,
        latency_ms=latency_ms,
        incomplete_reason=str(incomplete) if incomplete else None,
    )


def _message_text(message: Any) -> str:
    parts: list[str] = []
    for part in message.content:
        if getattr(part, "type", None) == "refusal":
            raise LLMProviderRejected(
                "El proveedor de lenguaje ha rechazado generar la respuesta.", code="llm_refusal"
            )
        if getattr(part, "type", None) == "output_text":
            parts.append(part.text)
    return "".join(parts)


def _opaque(item: Any) -> LLMItem:
    dumped: LLMItem = item.model_dump(mode="json", exclude_none=True)
    return dumped


def _usage(usage: Any) -> LLMUsage:
    if usage is None:
        return LLMUsage(0, 0, 0, 0)
    cached = getattr(usage.input_tokens_details, "cached_tokens", 0)
    reasoning = getattr(usage.output_tokens_details, "reasoning_tokens", 0)
    return LLMUsage(
        input_tokens=int(usage.input_tokens or 0),
        cached_input_tokens=int(cached or 0),
        output_tokens=int(usage.output_tokens or 0),
        reasoning_tokens=int(reasoning or 0),
    )


def _failed_response(error_code: object) -> LLMProviderError:
    transient = TRANSIENT_RESPONSE_ERRORS.get(str(error_code))
    if transient is not None:
        return LLMProviderUnavailable(
            "El proveedor de lenguaje no ha podido responder.", code=transient
        )
    return LLMProviderRejected(
        "El proveedor de lenguaje no ha podido generar la respuesta.", code="llm_response_failed"
    )


def _invalid_response() -> LLMProviderRejected:
    return LLMProviderRejected(
        "Respuesta del proveedor de lenguaje no válida.", code="llm_invalid_response"
    )


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _log_call(
    request: LLMRequest,
    started: float,
    *,
    outcome: str,
    usage: LLMUsage | None = None,
    error_code: str | None = None,
) -> None:
    """Evento `llm_call`: modelo, recuentos y resultado, nunca prompts, argumentos ni respuestas."""
    logger.info(
        LLM_CALL_EVENT,
        extra={
            "model": request.model,
            "outcome": outcome,
            "error_code": error_code,
            "duration_ms": _elapsed_ms(started),
            "input_tokens": usage.input_tokens if usage else None,
            "cached_input_tokens": usage.cached_input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "reasoning_tokens": usage.reasoning_tokens if usage else None,
        },
    )
