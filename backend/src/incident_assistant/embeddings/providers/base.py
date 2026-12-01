"""Contrato del proveedor de embeddings (contracts/service-interfaces.md §1; FR-032, MVP-12).

Solo define el contrato: recibe exclusivamente texto ya protegido (sin secretos ni datos
personales),
la protección la aplica el llamador. Las implementaciones no deben registrar textos en logs ni
incluirlos en los mensajes de error.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class EmbeddingProviderError(Exception):
    """Error del proveedor con un código estable para informes y registros."""

    code: str = "embedding_provider_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class EmbeddingProviderUnavailable(EmbeddingProviderError):
    """Red, timeout, 5xx o límite de tasa agotado: reintentable en otra ejecución."""

    code = "embedding_provider_unavailable"


class EmbeddingProviderRejected(EmbeddingProviderError):
    """Autenticación o validación (4xx): no reintentar en esta ejecución."""

    code = "embedding_provider_rejected"


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]  # mismo orden y longitud que los textos recibidos
    input_tokens: int | None  # uso informado por el proveedor (coste, AC-05)
    requests: int


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str:
        """`<proveedor>:<modelo>@<dimensiones>`, p. ej. `openai:text-embedding-3-small@1536`."""
        ...

    @property
    def dimensions(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch: ...

    def embed_query(self, text: str) -> list[float]: ...
