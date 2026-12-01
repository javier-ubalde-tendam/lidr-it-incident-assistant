import logging
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx2
import openai
import pytest
from openai import OpenAI

from incident_assistant.embeddings.providers.base import (
    EmbeddingProviderRejected,
    EmbeddingProviderUnavailable,
)
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider

pytestmark = pytest.mark.req("FR-032", "FR-020", "MVP-12")

DIMENSIONS = 1536
SECRET_TEXT = "texto-privado-del-ticket-que-no-debe-aparecer"
REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/embeddings")


def vector(seed: float = 1.0) -> list[float]:
    return [seed] + [0.0] * (DIMENSIONS - 1)


def ok_response(texts: list[str], *, vectors: list[list[float]] | None = None) -> Any:
    produced = vectors or [vector(index + 1.0) for index, _ in enumerate(texts)]
    data = [
        SimpleNamespace(index=index, embedding=embedding)
        for index, embedding in reversed(list(enumerate(produced)))
    ]
    tokens = sum(len(text.split()) for text in texts)
    return SimpleNamespace(
        data=data, usage=SimpleNamespace(prompt_tokens=tokens, total_tokens=tokens)
    )


class StubClient:
    def __init__(self, handler: Callable[[dict[str, Any]], Any] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._handler = handler or (lambda kwargs: ok_response(kwargs["input"]))
        self.embeddings = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._handler(kwargs)


def provider_with(client: StubClient, **overrides: Any) -> OpenAIEmbeddingProvider:
    return OpenAIEmbeddingProvider(api_key="sk-no-real", client=cast(OpenAI, client), **overrides)


def status_error(status: int) -> openai.APIStatusError:
    response = httpx2.Response(status, request=REQUEST)
    return openai.APIStatusError(f"error {status}: {SECRET_TEXT}", response=response, body=None)


def test_model_identity_and_dimensions() -> None:
    provider = provider_with(StubClient())

    assert provider.model_id == "openai:text-embedding-3-small@1536"
    assert provider.dimensions == DIMENSIONS


def test_documents_are_sent_in_batches_of_64_preserving_order() -> None:
    client = StubClient(
        lambda kwargs: ok_response(
            kwargs["input"], vectors=[vector(float(text)) for text in kwargs["input"]]
        )
    )
    texts = [str(number) for number in range(1, 131)]

    batch = provider_with(client).embed_documents(texts)

    assert [len(call["input"]) for call in client.calls] == [64, 64, 2]
    assert batch.requests == 3
    assert [vec[0] for vec in batch.vectors] == [float(number) for number in range(1, 131)]


def test_request_parameters_follow_the_approved_model() -> None:
    client = StubClient()

    provider_with(client).embed_documents(["hola mundo"])

    call = client.calls[0]
    assert call["model"] == "text-embedding-3-small"
    assert call["dimensions"] == DIMENSIONS
    assert call["encoding_format"] == "float"


def test_batch_size_comes_from_configuration() -> None:
    client = StubClient()

    provider_with(client, batch_size=2).embed_documents(["a", "b", "c"])

    assert [len(call["input"]) for call in client.calls] == [2, 1]


def test_reports_the_tokens_used_by_the_provider() -> None:
    batch = provider_with(StubClient()).embed_documents(["uno dos tres", "cuatro cinco"])

    assert batch.input_tokens == 5


def test_empty_input_makes_no_request() -> None:
    client = StubClient()

    batch = provider_with(client).embed_documents([])

    assert (batch.vectors, batch.requests, client.calls) == ([], 0, [])


def test_query_embedding_uses_a_single_request() -> None:
    client = StubClient()

    result = provider_with(client).embed_query("consulta")

    assert len(result) == DIMENSIONS
    assert client.calls[0]["input"] == ["consulta"]


@pytest.mark.parametrize(
    "bad_vectors",
    [
        [[1.0] * 10],
        [[0.0] * DIMENSIONS],
        [[]],
    ],
    ids=["wrong-dimension", "null-vector", "empty-vector"],
)
def test_invalid_vectors_are_rejected(bad_vectors: list[list[float]]) -> None:
    client = StubClient(lambda kwargs: ok_response(kwargs["input"], vectors=bad_vectors))

    with pytest.raises(EmbeddingProviderRejected):
        provider_with(client).embed_documents(["texto"])


def test_response_with_a_different_number_of_vectors_is_rejected() -> None:
    client = StubClient(lambda kwargs: ok_response(["x"], vectors=[vector()]))

    with pytest.raises(EmbeddingProviderRejected):
        provider_with(client).embed_documents(["a", "b"])


@pytest.mark.parametrize(
    "error",
    [
        openai.APIConnectionError(request=REQUEST),
        openai.APITimeoutError(request=REQUEST),
        openai.RateLimitError("limite", response=httpx2.Response(429, request=REQUEST), body=None),
        status_error(500),
        status_error(503),
    ],
    ids=["connection", "timeout", "rate-limit", "http-500", "http-503"],
)
def test_transient_failures_map_to_unavailable(error: Exception) -> None:
    def fail(_kwargs: dict[str, Any]) -> Any:
        raise error

    with pytest.raises(EmbeddingProviderUnavailable) as raised:
        provider_with(StubClient(fail)).embed_documents(["texto"])

    assert raised.value.code == "embedding_provider_unavailable"


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_client_errors_map_to_rejected(status: int) -> None:
    def fail(_kwargs: dict[str, Any]) -> Any:
        raise status_error(status)

    with pytest.raises(EmbeddingProviderRejected):
        provider_with(StubClient(fail)).embed_documents(["texto"])


def test_failure_does_not_retry_by_itself_nor_leak_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(_kwargs: dict[str, Any]) -> Any:
        raise status_error(400)

    client = StubClient(fail)
    caplog.set_level(logging.DEBUG)

    with pytest.raises(EmbeddingProviderRejected) as raised:
        provider_with(client).embed_documents([SECRET_TEXT])

    assert len(client.calls) == 1
    assert SECRET_TEXT not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert SECRET_TEXT not in caplog.text


def test_successful_calls_do_not_log_texts(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    provider_with(StubClient()).embed_documents([SECRET_TEXT])

    assert SECRET_TEXT not in caplog.text


def test_sdk_client_is_configured_with_timeout_and_retries() -> None:
    provider = OpenAIEmbeddingProvider(api_key="sk-no-real", timeout_seconds=12.5, max_retries=3)

    client = provider.client

    assert client.timeout == 12.5
    assert client.max_retries == 3
