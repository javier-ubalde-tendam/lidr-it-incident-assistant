"""`OpenAIResponsesProvider` con el cliente del SDK sustituido (T016; agents-and-tools.md §1).

El cliente simulado solo existe en esta capa unitaria (D-10): comprueba los parámetros enviados, la
normalización de respuestas y la traducción de errores. **No** acredita funcionamiento real de la
IA ni realiza llamadas a OpenAI.
"""

import logging
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx2
import openai
import pytest
from openai import OpenAI
from openai.types.responses import (
    Response,
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputRefusal,
    ResponseOutputText,
    ResponseReasoningItem,
    ResponseUsage,
)
from openai.types.responses.response import IncompleteDetails
from openai.types.responses.response_error import ResponseError
from openai.types.responses.response_usage import InputTokensDetails, OutputTokensDetails

from incident_assistant.llm.base import (
    LLMProviderError,
    LLMProviderRejected,
    LLMProviderUnavailable,
    LLMRequest,
    OutputSchema,
    ToolDefinition,
    message_item,
    tool_output_item,
)
from incident_assistant.llm.openai_responses import OpenAIResponsesProvider

pytestmark = pytest.mark.req("002:FR-044", "MVP-12", "002:R-01", "002:R-02")

SECRET_TEXT = "texto-privado-del-ticket-que-no-debe-aparecer"
REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/responses")
SCHEMA = OutputSchema(
    name="triage_output",
    schema={
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
        "additionalProperties": False,
    },
)
TOOL = ToolDefinition(
    name="get_ticket",
    description="Devuelve el ticket.",
    parameters={
        "type": "object",
        "properties": {"ticket_id": {"type": "integer"}},
        "required": ["ticket_id"],
        "additionalProperties": False,
    },
)


def llm_request(**overrides: Any) -> LLMRequest:
    values: dict[str, Any] = {
        "model": "gpt-6-luna",
        "reasoning_effort": "low",
        "instructions": "Instrucciones del agente.",
        "items": [message_item("user", "Contexto inicial protegido.")],
        "tools": [TOOL],
        "tool_choice": "required",
        "output_schema": SCHEMA,
        "max_output_tokens": 2000,
        "timeout_seconds": 12.5,
    }
    return LLMRequest(**(values | overrides))


def usage(
    input_tokens: int = 100, cached: int = 40, output: int = 30, reasoning: int = 10
) -> ResponseUsage:
    return ResponseUsage(
        input_tokens=input_tokens,
        input_tokens_details=InputTokensDetails(cached_tokens=cached, cache_write_tokens=0),
        output_tokens=output,
        output_tokens_details=OutputTokensDetails(reasoning_tokens=reasoning),
        total_tokens=input_tokens + output,
    )


def reasoning_item() -> ResponseReasoningItem:
    return ResponseReasoningItem(
        id="rs_1", summary=[], type="reasoning", encrypted_content="cifrado-opaco"
    )


def call_item(call_id: str = "call_1", arguments: str = '{"ticket_id": 7}') -> Any:
    return ResponseFunctionToolCall(
        id="fc_1", call_id=call_id, name="get_ticket", arguments=arguments, type="function_call"
    )


def message(text: str) -> ResponseOutputMessage:
    return ResponseOutputMessage(
        id="msg_1",
        role="assistant",
        status="completed",
        type="message",
        content=[ResponseOutputText(annotations=[], text=text, type="output_text")],
    )


def response(output: list[Any], **fields: Any) -> Response:
    values: dict[str, Any] = {
        "id": "resp_1",
        "created_at": 0.0,
        "model": "gpt-6-luna-returned",
        "object": "response",
        "output": output,
        "parallel_tool_calls": False,
        "tool_choice": "auto",
        "tools": [],
        "status": "completed",
        "usage": usage(),
    }
    return Response(**(values | fields))


class StubClient:
    def __init__(self, handler: Callable[[dict[str, Any]], Any]) -> None:
        self.calls: list[dict[str, Any]] = []
        self._handler = handler
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._handler(kwargs)


def serving(result: Any) -> StubClient:
    return StubClient(lambda kwargs: result)


def failing(error: Exception) -> StubClient:
    def raise_error(kwargs: dict[str, Any]) -> Any:
        raise error

    return StubClient(raise_error)


def provider_with(client: StubClient) -> OpenAIResponsesProvider:
    return OpenAIResponsesProvider(api_key="sk-no-real", client=cast(OpenAI, client))


def status_error(status: int, *, code: str | None = None) -> openai.APIStatusError:
    http_response = httpx2.Response(status, request=REQUEST)
    body = {"code": code, "message": SECRET_TEXT} if code else None
    error_class = {
        400: openai.BadRequestError,
        401: openai.AuthenticationError,
        429: openai.RateLimitError,
        500: openai.InternalServerError,
    }.get(status, openai.APIStatusError)
    return error_class(f"error {status}: {SECRET_TEXT}", response=http_response, body=body)


# --- Parámetros enviados -------------------------------------------------------------------


def test_provider_identity() -> None:
    assert provider_with(serving(response([message("{}")]))).provider_id == "openai"


def test_request_follows_the_approved_responses_contract() -> None:
    client = serving(response([message('{"summary": "x"}')]))

    provider_with(client).generate(llm_request())

    call = client.calls[0]
    assert call["model"] == "gpt-6-luna"
    assert call["reasoning"] == {"effort": "low"}
    assert call["store"] is False
    assert call["include"] == ["reasoning.encrypted_content"]
    assert call["parallel_tool_calls"] is False
    assert call["tool_choice"] == "required"
    assert call["max_output_tokens"] == 2000
    assert call["timeout"] == 12.5
    assert call["text"] == {
        "format": {
            "type": "json_schema",
            "name": "triage_output",
            "schema": SCHEMA.schema,
            "strict": True,
        }
    }
    assert call["tools"] == [
        {
            "type": "function",
            "name": "get_ticket",
            "description": "Devuelve el ticket.",
            "parameters": TOOL.parameters,
            "strict": True,
        }
    ]


def test_instructions_are_the_first_developer_item_followed_by_the_stage_items() -> None:
    client = serving(response([message("{}")]))
    items = [
        message_item("user", "Contexto."),
        {"type": "function_call", "call_id": "c1", "name": "get_ticket", "arguments": "{}"},
        tool_output_item("c1", '{"status": "found"}'),
    ]

    provider_with(client).generate(llm_request(items=items))

    sent = client.calls[0]["input"]
    assert sent[0] == {"role": "developer", "content": "Instrucciones del agente."}
    assert sent[1:] == items


@pytest.mark.parametrize("effort", ["none", "low", "medium", "high"])
def test_reasoning_effort_and_model_come_from_each_request(effort: str) -> None:
    client = serving(response([message("{}")]))

    provider_with(client).generate(llm_request(model="gpt-6.1-terra", reasoning_effort=effort))

    assert client.calls[0]["model"] == "gpt-6.1-terra"
    assert client.calls[0]["reasoning"] == {"effort": effort}


@pytest.mark.parametrize("choice", ["auto", "required", "none"])
def test_tool_choice_is_forwarded(choice: str) -> None:
    client = serving(response([message("{}")]))

    provider_with(client).generate(llm_request(tool_choice=choice))

    assert client.calls[0]["tool_choice"] == choice


def test_without_tools_neither_tools_nor_tool_choice_are_sent() -> None:
    client = serving(response([message("{}")]))

    provider_with(client).generate(llm_request(tools=[], tool_choice="auto"))

    assert "tools" not in client.calls[0]
    assert "tool_choice" not in client.calls[0]


def test_no_server_side_state_temperature_or_model_routing_is_requested() -> None:
    client = serving(response([message("{}")]))

    provider_with(client).generate(llm_request())

    call = client.calls[0]
    assert not {"previous_response_id", "conversation", "temperature", "service_tier"} & set(call)


def test_the_sdk_client_is_built_without_automatic_retries() -> None:
    provider = OpenAIResponsesProvider(api_key="sk-no-real")

    client = cast(OpenAI, provider.client)
    assert client.max_retries == 0


def test_the_api_key_is_not_exposed_by_the_provider_representation() -> None:
    provider = OpenAIResponsesProvider(api_key="sk-secret-value")

    assert "sk-secret-value" not in repr(provider) and "sk-secret-value" not in str(provider)


# --- Normalización de respuestas -----------------------------------------------------------


def test_a_tool_call_response_exposes_the_unvalidated_call_and_the_continuation() -> None:
    reasoning = reasoning_item()
    call = call_item(arguments='{"ticket_id": "no-validado"}')
    client = serving(response([reasoning, call]))

    result = provider_with(client).generate(llm_request())

    assert [(c.call_id, c.name, c.arguments_json) for c in result.tool_calls] == [
        ("call_1", "get_ticket", '{"ticket_id": "no-validado"}')
    ]
    assert result.output_text is None
    assert result.incomplete_reason is None
    assert [item["type"] for item in result.continuation] == ["reasoning", "function_call"]
    assert result.continuation[0]["encrypted_content"] == "cifrado-opaco"
    assert result.continuation[1]["call_id"] == "call_1"


def test_the_continuation_can_be_sent_back_as_input_items() -> None:
    client = serving(response([reasoning_item(), call_item()]))
    result = provider_with(client).generate(llm_request())

    items = [*llm_request().items, *result.continuation, tool_output_item("call_1", "{}")]
    follow_up = serving(response([message('{"summary": "listo"}')]))
    provider_with(follow_up).generate(llm_request(items=items, tool_choice="auto"))

    sent = follow_up.calls[0]["input"]
    assert [item.get("type", item.get("role")) for item in sent] == [
        "developer",
        "user",
        "reasoning",
        "function_call",
        "function_call_output",
    ]
    assert sent[-1] == {"type": "function_call_output", "call_id": "call_1", "output": "{}"}


def test_a_final_response_exposes_the_output_text_and_no_calls() -> None:
    client = serving(response([reasoning_item(), message('{"summary": "resuelto"}')]))

    result = provider_with(client).generate(llm_request())

    assert result.output_text == '{"summary": "resuelto"}'
    assert result.tool_calls == []


def test_multiple_calls_keep_the_model_order() -> None:
    first, second = call_item("call_a"), call_item("call_b")
    client = serving(response([first, second]))

    result = provider_with(client).generate(llm_request())

    assert [c.call_id for c in result.tool_calls] == ["call_a", "call_b"]


def test_usage_and_models_are_reported() -> None:
    client = serving(response([message("{}")], usage=usage(1200, 800, 300, 120)))

    result = provider_with(client).generate(llm_request())

    assert (
        result.usage.input_tokens,
        result.usage.cached_input_tokens,
        result.usage.output_tokens,
        result.usage.reasoning_tokens,
    ) == (1200, 800, 300, 120)
    assert result.model_returned == "gpt-6-luna-returned"
    assert result.latency_ms >= 0


def test_a_response_without_usage_reports_zero_tokens() -> None:
    client = serving(response([message("{}")], usage=None))

    result = provider_with(client).generate(llm_request())

    assert (result.usage.input_tokens, result.usage.output_tokens) == (0, 0)


def test_an_incomplete_response_reports_the_reason() -> None:
    client = serving(
        response(
            [reasoning_item()],
            status="incomplete",
            incomplete_details=IncompleteDetails(reason="max_output_tokens"),
        )
    )

    result = provider_with(client).generate(llm_request())

    assert result.incomplete_reason == "max_output_tokens"
    assert result.output_text is None and result.tool_calls == []


def test_a_refusal_is_a_rejection_without_the_refusal_text() -> None:
    refusal = ResponseOutputMessage(
        id="msg_1",
        role="assistant",
        status="completed",
        type="message",
        content=[ResponseOutputRefusal(refusal=SECRET_TEXT, type="refusal")],
    )

    with pytest.raises(LLMProviderRejected) as raised:
        provider_with(serving(response([refusal]))).generate(llm_request())

    assert raised.value.code == "llm_refusal"
    assert SECRET_TEXT not in str(raised.value)


@pytest.mark.parametrize(
    ("error_code", "expected_type", "expected_code"),
    [
        ("server_error", LLMProviderUnavailable, "llm_server_error"),
        ("rate_limit_exceeded", LLMProviderUnavailable, "llm_rate_limited"),
        ("invalid_prompt", LLMProviderRejected, "llm_response_failed"),
    ],
)
def test_a_failed_response_is_translated_to_a_fixed_code(
    error_code: str, expected_type: type[LLMProviderError], expected_code: str
) -> None:
    failed = response(
        [], status="failed", error=ResponseError(code=error_code, message=SECRET_TEXT)
    )

    with pytest.raises(expected_type) as raised:
        provider_with(serving(failed)).generate(llm_request())

    assert raised.value.code == expected_code
    assert SECRET_TEXT not in str(raised.value)


def test_a_response_that_is_not_a_response_is_an_invalid_response() -> None:
    with pytest.raises(LLMProviderRejected) as raised:
        provider_with(serving(SimpleNamespace(unexpected=True))).generate(llm_request())

    assert raised.value.code == "llm_invalid_response"


# --- Errores ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "expected_type", "expected_code"),
    [
        (openai.APITimeoutError(request=REQUEST), LLMProviderUnavailable, "llm_timeout"),
        (
            openai.APIConnectionError(message=SECRET_TEXT, request=REQUEST),
            LLMProviderUnavailable,
            "llm_connection_error",
        ),
        (status_error(429), LLMProviderUnavailable, "llm_rate_limited"),
        (status_error(429, code="insufficient_quota"), LLMProviderRejected, "llm_quota_exceeded"),
        (status_error(500), LLMProviderUnavailable, "llm_server_error"),
        (status_error(503), LLMProviderUnavailable, "llm_server_error"),
        (status_error(408), LLMProviderUnavailable, "llm_timeout"),
        (status_error(401), LLMProviderRejected, "llm_auth_error"),
        (status_error(403), LLMProviderRejected, "llm_auth_error"),
        (status_error(400), LLMProviderRejected, "llm_bad_request"),
        (status_error(422), LLMProviderRejected, "llm_bad_request"),
        (openai.OpenAIError(SECRET_TEXT), LLMProviderRejected, "llm_rejected"),
    ],
    ids=[
        "timeout",
        "connection",
        "rate-limit",
        "quota",
        "500",
        "503",
        "408",
        "401",
        "403",
        "400",
        "422",
        "generic",
    ],
)
def test_sdk_errors_are_translated_to_fixed_codes_without_chaining_the_cause(
    error: Exception, expected_type: type[LLMProviderError], expected_code: str
) -> None:
    client = failing(error)

    with pytest.raises(expected_type) as raised:
        provider_with(client).generate(llm_request())

    assert raised.value.code == expected_code
    assert SECRET_TEXT not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert len(client.calls) == 1


def test_there_are_no_retries_inside_generate() -> None:
    client = failing(openai.APIConnectionError(request=REQUEST))

    with pytest.raises(LLMProviderUnavailable):
        provider_with(client).generate(llm_request())

    assert len(client.calls) == 1


def test_only_unavailable_errors_are_retryable_by_class() -> None:
    assert issubclass(LLMProviderUnavailable, LLMProviderError)
    assert issubclass(LLMProviderRejected, LLMProviderError)
    assert not issubclass(LLMProviderRejected, LLMProviderUnavailable)


# --- Registros -----------------------------------------------------------------------------


def llm_call_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.msg == "llm_call"]


def test_a_successful_call_logs_counts_and_never_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    client = serving(response([message(f'{{"summary": "{SECRET_TEXT}"}}')], usage=usage(50, 10, 5)))

    provider_with(client).generate(
        llm_request(
            instructions=f"instrucciones {SECRET_TEXT}",
            items=[message_item("user", SECRET_TEXT)],
        )
    )

    (record,) = llm_call_records(caplog)
    assert record.__dict__["model"] == "gpt-6-luna"
    assert record.__dict__["outcome"] == "ok"
    assert (record.__dict__["input_tokens"], record.__dict__["output_tokens"]) == (50, 5)
    assert record.__dict__["cached_input_tokens"] == 10
    assert SECRET_TEXT not in caplog.text
    assert all(SECRET_TEXT not in str(value) for value in record.__dict__.values())


def test_a_failed_call_logs_only_the_fixed_error_code(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    with pytest.raises(LLMProviderUnavailable):
        provider_with(failing(status_error(500))).generate(llm_request())

    (record,) = llm_call_records(caplog)
    assert (record.__dict__["outcome"], record.__dict__["error_code"]) == (
        "error",
        "llm_server_error",
    )
    assert SECRET_TEXT not in caplog.text
