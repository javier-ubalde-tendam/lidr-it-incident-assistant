"""Proveedor de construcción perezosa (FR-004, FR-032).

Conoce el modelo y las dimensiones sin instanciar el proveedor real: el dry-run, `--no-index` y las
importaciones sin nada que indexar nunca lo construyen ni exigen sus credenciales. Se construye en
la primera llamada.
"""

from collections.abc import Callable, Sequence

from incident_assistant.config import ConfigurationError
from incident_assistant.embeddings.providers.base import (
    EmbeddingBatch,
    EmbeddingProvider,
    EmbeddingProviderError,
)


class EmbeddingProviderNotConfigured(EmbeddingProviderError):
    """Falta configuración (p. ej. la clave): no se intenta nada más en la ejecución."""

    code = "embedding_provider_not_configured"


class LazyEmbeddingProvider:
    def __init__(
        self,
        *,
        model_id: str,
        dimensions: int,
        factory: Callable[[], EmbeddingProvider | None],
    ) -> None:
        self._model_id = model_id
        self._dimensions = dimensions
        self._factory = factory
        self._provider: EmbeddingProvider | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def instantiated(self) -> bool:
        return self._provider is not None

    def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        return self._resolve().embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._resolve().embed_query(text)

    def _resolve(self) -> EmbeddingProvider:
        if self._provider is None:
            try:
                provider = self._factory()
            except ConfigurationError:
                raise EmbeddingProviderNotConfigured(
                    "El proveedor de embeddings no está configurado."
                ) from None
            if provider is None:
                raise EmbeddingProviderNotConfigured(
                    "El proveedor de embeddings no está configurado."
                )
            self._provider = provider
        return self._provider
