"""Sesión y proveedor de embeddings sustituidos para probar `RetrievalService` sin base de datos.

Solo para pruebas unitarias: la sesión registra las sentencias y devuelve el texto del ticket
configurado; el proveedor registra exactamente el texto que recibiría el proveedor externo.
"""

from types import TracebackType
from typing import Any

from incident_assistant.db.base import EMBEDDING_VECTOR_DIMENSIONS


class FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def one_or_none(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return self._rows


class FakeSession:
    def __init__(self, log: list[str], description: str = "Texto") -> None:
        self._log = log
        self._description = description

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None

    def execute(self, statement: Any) -> FakeResult:
        text = str(statement)
        if "statement_timeout" in text:
            self._log.append(text)
            return FakeResult([])
        self._log.append("query")
        if "tickets.summary" in text:
            row = type("Row", (), {"summary": None, "description": self._description})()
            return FakeResult([row])
        return FakeResult([])


class RecordingEmbeddingProvider:
    model_id = "fake:test@1536"
    dimensions = EMBEDDING_VECTOR_DIMENSIONS

    def __init__(self) -> None:
        self.texts: list[str] = []

    @property
    def queries(self) -> int:
        return len(self.texts)

    def embed_query(self, text: str) -> list[float]:
        self.texts.append(text)
        return [0.0] * EMBEDDING_VECTOR_DIMENSIONS
