"""Fallo real del proveedor de embeddings de agentes, aislado del LLM (T017; R-05, R-19, R-23).

Un cliente `OpenAI` **real** con `base_url` hacia un puerto local sin servicio se inyecta solo en el
proveedor de agentes: el fallo es de conexión real (no hay simulaciones), queda acotado al timeout,
no se reintenta y no afecta al LLM (no se usa `OPENAI_BASE_URL` de proceso). Sin llamadas a OpenAI.
"""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from openai import OpenAI
from pydantic import SecretStr

from incident_assistant.config import Settings
from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.embeddings.providers.factory import build_agent_embedding_provider
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from incident_assistant.llm.openai_responses import OpenAIResponsesProvider

pytestmark = pytest.mark.req("002:FR-009", "002:FR-043", "002:R-05", "002:R-19", "002:R-23")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def silent_server() -> Iterator[tuple[int, list[socket.socket]]]:
    """Servidor local real que acepta conexiones y nunca responde (cuenta los intentos)."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    accepted: list[socket.socket] = []

    def accept_forever() -> None:
        while True:
            try:
                accepted.append(listener.accept()[0])
            except OSError:
                return

    thread = threading.Thread(target=accept_forever, daemon=True)
    thread.start()
    try:
        yield int(listener.getsockname()[1]), accepted
    finally:
        listener.close()
        thread.join(timeout=2)
        for connection in accepted:
            connection.close()


def agent_provider_against(port: int, timeout_seconds: float) -> OpenAIEmbeddingProvider:
    settings = Settings(
        database_url=DATABASE_URL,
        openai_api_key=SecretStr("sk-no-real"),
        agent_embedding_timeout_seconds=timeout_seconds,
    )
    client = OpenAI(api_key="sk-no-real", base_url=f"http://127.0.0.1:{port}/v1")
    provider = build_agent_embedding_provider(settings, client=client)
    assert isinstance(provider, OpenAIEmbeddingProvider)
    return provider


def test_an_unreachable_endpoint_fails_immediately_and_is_not_retried() -> None:
    provider = agent_provider_against(closed_port(), timeout_seconds=5)
    started = time.monotonic()

    with pytest.raises(EmbeddingProviderUnavailable) as raised:
        provider.embed_query("consulta protegida")

    # Con los reintentos por defecto del SDK habría esperas de ≥ 0,2 s entre intentos.
    assert time.monotonic() - started < 0.2
    assert raised.value.code == "embedding_provider_unavailable"


def test_an_unresponsive_endpoint_is_bounded_by_the_agent_timeout_and_tried_once() -> None:
    with silent_server() as (port, accepted):
        provider = agent_provider_against(port, timeout_seconds=0.5)
        started = time.monotonic()

        with pytest.raises(EmbeddingProviderUnavailable):
            provider.embed_query("consulta protegida")
        elapsed = time.monotonic() - started

    assert 0.4 <= elapsed < 2.0
    assert len(accepted) == 1


def test_the_failure_is_isolated_from_the_language_model_client() -> None:
    closed = closed_port()
    agent = agent_provider_against(closed, timeout_seconds=5)

    llm = OpenAIResponsesProvider(api_key="sk-no-real")

    assert str(agent.client.base_url) != str(llm.client.base_url)
    assert f":{closed}/" in str(agent.client.base_url)
    assert f":{closed}/" not in str(llm.client.base_url)
