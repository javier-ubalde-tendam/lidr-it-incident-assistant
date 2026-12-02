"""Proveedor de embeddings de OpenAI mediante el SDK oficial (FR-032, MVP-12; P-01, P-02).

Recibe exclusivamente texto ya protegido. No registra textos ni respuestas del proveedor, y los
errores del SDK (cuyo mensaje puede incluir fragmentos de la petición) se traducen a errores del
contrato con un mensaje fijo y sin encadenar la causa.
"""

import logging
import time
from collections.abc import Sequence
from typing import Any

import openai
from openai import OpenAI

from incident_assistant.embeddings.providers.base import (
    EmbeddingBatch,
    EmbeddingProviderError,
    EmbeddingProviderRejected,
    EmbeddingProviderUnavailable,
)
from incident_assistant.logging_setup import EMBEDDING_CALL_EVENT

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "text-embedding-3-small"
DEFAULT_DIMENSIONS = 1536
SERVER_ERROR_STATUS = 500


class OpenAIEmbeddingProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_MODEL,
        dimensions: int = DEFAULT_DIMENSIONS,
        batch_size: int = 64,
        timeout_seconds: float = 30,
        max_retries: int = 3,
        client: OpenAI | None = None,
    ) -> None:
        self._model = model
        self._dimensions = dimensions
        self._batch_size = batch_size
        self.client = client or OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )

    @property
    def model_id(self) -> str:
        return f"openai:{self._model}@{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def batch_size(self) -> int:
        return self._batch_size

    def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        vectors: list[list[float]] = []
        tokens = 0
        requests = 0
        for start in range(0, len(texts), self._batch_size):
            batch_vectors, batch_tokens = self._request(texts[start : start + self._batch_size])
            vectors.extend(batch_vectors)
            tokens += batch_tokens
            requests += 1
        return EmbeddingBatch(
            vectors=vectors, input_tokens=tokens if requests else 0, requests=requests
        )

    def embed_query(self, text: str) -> list[float]:
        return self._request([text])[0][0]

    def _request(self, texts: Sequence[str]) -> tuple[list[list[float]], int]:
        started = time.monotonic()
        try:
            vectors, tokens = self._call(texts)
        except EmbeddingProviderError as error:
            self._log_call(len(texts), started, outcome="error", error_code=error.code)
            raise
        self._log_call(len(texts), started, outcome="ok", input_tokens=tokens)
        return vectors, tokens

    def _log_call(
        self,
        count: int,
        started: float,
        *,
        outcome: str,
        input_tokens: int | None = None,
        error_code: str | None = None,
    ) -> None:
        """Evento `embedding_call`: modelo, recuentos y resultado, nunca los textos."""
        logger.info(
            EMBEDDING_CALL_EVENT,
            extra={
                "model": self._model,
                "requests": 1,
                "count": count,
                "input_tokens": input_tokens,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "outcome": outcome,
                "error_code": error_code,
            },
        )

    def _call(self, texts: Sequence[str]) -> tuple[list[list[float]], int]:
        try:
            response = self.client.embeddings.create(
                model=self._model,
                input=list(texts),
                dimensions=self._dimensions,
                encoding_format="float",
            )
        except openai.APIConnectionError, openai.RateLimitError:
            raise EmbeddingProviderUnavailable("Proveedor de embeddings no disponible.") from None
        except openai.APIStatusError as error:
            if error.status_code >= SERVER_ERROR_STATUS:
                raise EmbeddingProviderUnavailable(
                    "Proveedor de embeddings no disponible."
                ) from None
            raise EmbeddingProviderRejected(
                "El proveedor de embeddings ha rechazado la petición."
            ) from None
        except openai.OpenAIError:
            raise EmbeddingProviderRejected(
                "El proveedor de embeddings ha rechazado la petición."
            ) from None
        return self._vectors(response, expected=len(texts)), _tokens(response)

    def _vectors(self, response: Any, *, expected: int) -> list[list[float]]:
        items = sorted(response.data, key=lambda item: item.index)
        if len(items) != expected:
            raise _invalid_response()
        vectors = [list(item.embedding) for item in items]
        for vector in vectors:
            if len(vector) != self._dimensions or not any(vector):
                raise _invalid_response()
        return vectors


def _tokens(response: Any) -> int:
    usage = getattr(response, "usage", None)
    tokens = getattr(usage, "prompt_tokens", None) or getattr(usage, "total_tokens", None)
    return int(tokens or 0)


def _invalid_response() -> EmbeddingProviderRejected:
    return EmbeddingProviderRejected(
        "Respuesta de embeddings no válida.", code="embedding_invalid_response"
    )
