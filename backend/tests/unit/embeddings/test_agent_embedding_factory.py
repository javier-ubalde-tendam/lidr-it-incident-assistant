"""Proveedor de embeddings dedicado a agentes (T017; contracts/agents-and-tools.md §1, R-05).

Reutiliza `OpenAIEmbeddingProvider` de 001 (mismo modelo y dimensiones) con `max_retries=0` y
`AGENT_EMBEDDING_TIMEOUT_SECONDS`, sin alterar el proveedor de importación.
"""

from typing import Any, cast

import pytest
from openai import OpenAI
from pydantic import SecretStr

from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.embeddings.providers.factory import (
    build_agent_embedding_provider,
    build_embedding_provider,
)
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider

pytestmark = pytest.mark.req("002:FR-009", "002:FR-043", "002:R-05", "MVP-12")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def settings(**values: Any) -> Settings:
    values.setdefault("openai_api_key", SecretStr("sk-no-real"))
    return Settings(database_url=DATABASE_URL, **values)


def openai_client(provider: object) -> OpenAI:
    assert isinstance(provider, OpenAIEmbeddingProvider)
    return cast(OpenAI, provider.client)


def test_the_agent_provider_uses_the_agent_timeout_and_never_retries() -> None:
    provider = build_agent_embedding_provider(settings(agent_embedding_timeout_seconds=7))

    client = openai_client(provider)
    assert (client.timeout, client.max_retries) == (7, 0)


def test_the_agent_provider_keeps_the_model_and_dimensions_of_001() -> None:
    config = settings()

    agent = build_agent_embedding_provider(config)
    imported = build_embedding_provider(config)

    assert agent is not None and imported is not None
    assert agent.model_id == imported.model_id == "openai:text-embedding-3-small@1536"
    assert agent.dimensions == imported.dimensions


def test_the_import_provider_keeps_its_own_timeout_and_retries() -> None:
    config = settings(
        embedding_timeout_seconds=31, embedding_max_retries=4, agent_embedding_timeout_seconds=7
    )

    imported = openai_client(build_embedding_provider(config))
    agent = openai_client(build_agent_embedding_provider(config))

    assert (imported.timeout, imported.max_retries) == (31, 4)
    assert (agent.timeout, agent.max_retries) == (7, 0)


def test_none_builds_no_agent_provider() -> None:
    assert build_agent_embedding_provider(settings(embedding_provider="none")) is None


def test_without_key_it_fails_without_exposing_values() -> None:
    with pytest.raises(ConfigurationError) as raised:
        build_agent_embedding_provider(settings(openai_api_key=None))

    assert "OPENAI_API_KEY" in str(raised.value)


def test_an_injected_client_is_used_with_the_agent_timeout_and_without_retries() -> None:
    injected = OpenAI(api_key="sk-injected", base_url="http://127.0.0.1:9/v1", max_retries=5)

    provider = build_agent_embedding_provider(
        settings(openai_api_key=None, agent_embedding_timeout_seconds=3), client=injected
    )

    client = openai_client(provider)
    assert str(client.base_url).startswith("http://127.0.0.1:9")
    assert (client.timeout, client.max_retries) == (3, 0)
    assert injected.max_retries == 5  # el cliente recibido no se modifica


def test_an_injected_client_does_not_change_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")
    injected = OpenAI(api_key="sk-injected", base_url="http://127.0.0.1:1/v1")

    build_agent_embedding_provider(settings(), client=injected)

    import os

    assert os.environ["OPENAI_BASE_URL"] == "http://127.0.0.1:9/v1"
