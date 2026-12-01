"""Proveedor de embeddings determinista para tests.

Vive solo en `tests/`, no es seleccionable por configuración y **no es evidencia de RAG real**
(Constitution IV). Cumple estructuralmente el contrato `EmbeddingProvider`; los errores
inyectables son instancias de `EmbeddingProviderUnavailable`/`EmbeddingProviderRejected`
(definidas en A3, T044), que el test pasa a `fail_with`.
"""

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Literal

_TOKEN = re.compile(r"\w+")


@dataclass(frozen=True)
class FakeEmbeddingBatch:
    vectors: list[list[float]]
    input_tokens: int | None
    requests: int


@dataclass(frozen=True)
class ProviderCall:
    kind: Literal["documents", "query"]
    texts: tuple[str, ...]
    failed: bool


class FakeEmbeddingProvider:
    instantiations: ClassVar[int] = 0

    def __init__(
        self, *, dimensions: int = 1536, batch_size: int = 64, name: str = "deterministic"
    ) -> None:
        type(self).instantiations += 1
        self._dimensions = dimensions
        self._batch_size = batch_size
        self._name = name
        self.calls: list[ProviderCall] = []
        self._error: Exception | None = None
        self._fail_after = 0
        self._fail_times: int | None = None

    @classmethod
    def reset_instantiations(cls) -> None:
        cls.instantiations = 0

    @property
    def model_id(self) -> str:
        return f"fake:{self._name}@{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def texts_received(self) -> list[str]:
        return [text for call in self.calls for text in call.texts]

    @property
    def batch_sizes(self) -> list[int]:
        return [len(call.texts) for call in self.calls if call.kind == "documents"]

    def fail_with(
        self, error: Exception, *, after_calls: int = 0, times: int | None = None
    ) -> None:
        """Hace fallar las llamadas con `error` a partir de la `after_calls`+1 (`times` veces)."""
        self._error = error
        self._fail_after = after_calls
        self._fail_times = times

    def clear_failure(self) -> None:
        self._error = None

    def embed_documents(self, texts: Sequence[str]) -> FakeEmbeddingBatch:
        self._record("documents", texts)
        vectors = [self._vector(text) for text in texts]
        requests = math.ceil(len(texts) / self._batch_size) if texts else 0
        tokens = sum(len(_TOKEN.findall(text)) for text in texts)
        return FakeEmbeddingBatch(vectors=vectors, input_tokens=tokens, requests=requests)

    def embed_query(self, text: str) -> list[float]:
        self._record("query", [text])
        return self._vector(text)

    def _record(self, kind: Literal["documents", "query"], texts: Sequence[str]) -> None:
        attempt = len(self.calls)
        failing = (
            self._error is not None
            and attempt >= self._fail_after
            and (self._fail_times is None or attempt < self._fail_after + self._fail_times)
        )
        self.calls.append(ProviderCall(kind, tuple(texts), failed=failing))
        if failing:
            assert self._error is not None
            raise self._error

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        for token in _TOKEN.findall(text.lower()) or [""]:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimensions
            vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            vector[0], norm = 1.0, 1.0
        return [value / norm for value in vector]
