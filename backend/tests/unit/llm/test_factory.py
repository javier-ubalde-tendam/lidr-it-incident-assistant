"""Factoría perezosa del proveedor de lenguaje (T016; contracts/agents-and-tools.md §1)."""

import socket
from typing import Any

import pytest
from pydantic import SecretStr

from incident_assistant.config import Settings
from incident_assistant.llm.base import (
    LLMProviderNotConfigured,
    LLMRequest,
    OutputSchema,
    message_item,
)
from incident_assistant.llm.factory import LazyLLMProvider, build_llm_provider
from incident_assistant.llm.openai_responses import OpenAIResponsesProvider

pytestmark = pytest.mark.req("002:FR-044", "MVP-12")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def settings(**values: Any) -> Settings:
    return Settings(database_url=DATABASE_URL, **values)


def a_request() -> LLMRequest:
    return LLMRequest(
        model="gpt-6-luna",
        reasoning_effort="low",
        instructions="x",
        items=[message_item("user", "x")],
        tools=[],
        tool_choice="auto",
        output_schema=OutputSchema(name="out", schema={"type": "object"}),
        max_output_tokens=10,
        timeout_seconds=1,
    )


def test_none_builds_no_provider() -> None:
    assert build_llm_provider(settings(llm_provider="none")) is None


def test_openai_builds_a_lazy_provider_with_the_approved_identity() -> None:
    provider = build_llm_provider(settings(openai_api_key=SecretStr("sk-no-real")))

    assert isinstance(provider, LazyLLMProvider)
    assert provider.provider_id == "openai"
    assert not provider.instantiated


def test_building_the_provider_needs_neither_a_key_nor_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("no debe abrirse ninguna conexión al construir el proveedor")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)

    provider = build_llm_provider(settings(openai_api_key=None))

    assert provider is not None and not provider.instantiated


def test_the_real_provider_is_built_on_first_use_with_the_configured_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = build_llm_provider(settings(openai_api_key=SecretStr("sk-no-real")))
    assert isinstance(provider, LazyLLMProvider)
    built: list[object] = []

    class Recorder(OpenAIResponsesProvider):
        def __init__(self, *, api_key: str, **kwargs: Any) -> None:
            built.append(api_key)
            super().__init__(api_key=api_key, **kwargs)

        def generate(self, request: LLMRequest) -> Any:
            return "generated"

    monkeypatch.setattr("incident_assistant.llm.factory.OpenAIResponsesProvider", Recorder)

    assert provider.generate(a_request()) == "generated"
    assert provider.generate(a_request()) == "generated"
    assert built == ["sk-no-real"] and provider.instantiated


def test_missing_key_fails_on_first_use_with_a_fixed_code_and_no_values() -> None:
    provider = build_llm_provider(settings(openai_api_key=None))
    assert provider is not None

    with pytest.raises(LLMProviderNotConfigured) as raised:
        provider.generate(a_request())

    assert raised.value.code == "llm_not_configured"
    assert "OPENAI_API_KEY" in str(raised.value)
