import json
import logging
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx2
import openai
import pytest
from openai import OpenAI

from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from incident_assistant.logging_setup import (
    ALLOWED_FIELDS,
    EMBEDDING_CALL_EVENT,
    LLM_CALL_EVENT,
    JsonFormatter,
)

pytestmark = pytest.mark.req("002:FR-029", "002:FR-043", "AC-05")

FREE_TEXT = "El usuario Ana no puede entrar, su clave es Hunter2"
REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/embeddings")
EXTENDED_FIELDS = {
    "route",
    "http_status",
    "user_id",
    "analysis_id",
    "agent",
    "stage",
    "tool",
    "model",
    "outcome",
    "error_code",
    "count",
    "counts",
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cached_input_tokens",
}


def format_record(**extra: object) -> dict[str, Any]:
    record = logging.LogRecord(
        "incident_assistant.test", logging.INFO, __file__, 1, "evt", (), None
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return cast(dict[str, Any], json.loads(JsonFormatter().format(record)))


def test_the_allowed_fields_include_the_extended_identifiers_codes_counts_and_tokens() -> None:
    assert EXTENDED_FIELDS <= ALLOWED_FIELDS


def test_extended_fields_are_emitted_and_free_text_is_still_dropped() -> None:
    payload = format_record(
        route="/api/v1/tickets/{ticket_id}",
        http_status=200,
        user_id=3,
        analysis_id=12,
        agent="triage",
        stage="investigation",
        tool="search_resolutions",
        model="gpt-6-luna",
        outcome="ok",
        error_code="llm_timeout",
        output_tokens=120,
        reasoning_tokens=64,
        cached_input_tokens=10,
        prompt=FREE_TEXT,
        message=FREE_TEXT,
        comment=FREE_TEXT,
    )

    assert payload["route"] == "/api/v1/tickets/{ticket_id}"
    assert payload["http_status"] == 200
    assert (payload["user_id"], payload["analysis_id"]) == (3, 12)
    assert (payload["agent"], payload["stage"], payload["tool"]) == (
        "triage",
        "investigation",
        "search_resolutions",
    )
    assert (payload["model"], payload["outcome"], payload["error_code"]) == (
        "gpt-6-luna",
        "ok",
        "llm_timeout",
    )
    assert payload["output_tokens"] == 120
    assert FREE_TEXT not in json.dumps(payload)
    assert not {"prompt", "message", "comment"} & payload.keys()


def test_llm_and_embedding_calls_are_distinct_events() -> None:
    assert LLM_CALL_EVENT == "llm_call"
    assert EMBEDDING_CALL_EVENT == "embedding_call"
    assert LLM_CALL_EVENT != EMBEDDING_CALL_EVENT


# --- Evento `embedding_call` del proveedor de OpenAI ----------------------------------------


def stub_client(handler: Callable[[dict[str, Any]], Any]) -> OpenAI:
    return cast(
        OpenAI, SimpleNamespace(embeddings=SimpleNamespace(create=lambda **kw: handler(kw)))
    )


def embedding_response(texts: list[str]) -> Any:
    data = [SimpleNamespace(index=i, embedding=[1.0] * 1536) for i in range(len(texts))]
    return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=7, total_tokens=7))


def embedding_events(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == EMBEDDING_CALL_EVENT]


def test_each_embedding_request_emits_an_embedding_call_without_the_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = OpenAIEmbeddingProvider(
        api_key="sk-no-real",
        batch_size=2,
        client=stub_client(lambda kw: embedding_response(kw["input"])),
    )
    caplog.set_level(logging.INFO)

    provider.embed_documents([FREE_TEXT, "segundo", "tercero"])

    events = embedding_events(caplog)
    assert [(e.requests, e.count, e.input_tokens, e.outcome) for e in events] == [  # type: ignore[attr-defined]
        (1, 2, 7, "ok"),
        (1, 1, 7, "ok"),
    ]
    assert all(e.model == "text-embedding-3-small" for e in events)  # type: ignore[attr-defined]
    assert all(isinstance(e.duration_ms, int) for e in events)  # type: ignore[attr-defined]
    rendered = " ".join(JsonFormatter().format(e) for e in events)
    assert FREE_TEXT not in rendered and "llm_call" not in rendered


def test_a_failed_embedding_request_logs_its_error_code_without_the_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(_kwargs: dict[str, Any]) -> Any:
        raise openai.APIConnectionError(request=REQUEST)

    provider = OpenAIEmbeddingProvider(api_key="sk-no-real", client=stub_client(fail))
    caplog.set_level(logging.INFO)

    with pytest.raises(EmbeddingProviderUnavailable):
        provider.embed_query(FREE_TEXT)

    (event,) = embedding_events(caplog)
    assert event.outcome == "error"  # type: ignore[attr-defined]
    assert event.error_code == "embedding_provider_unavailable"  # type: ignore[attr-defined]
    assert FREE_TEXT not in JsonFormatter().format(event)
    assert FREE_TEXT not in caplog.text
