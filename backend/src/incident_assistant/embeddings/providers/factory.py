"""Factoría del proveedor de embeddings (FR-032, MVP-12): `none` persiste sin indexar."""

from incident_assistant.config import Settings
from incident_assistant.embeddings.providers.base import EmbeddingProvider
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider


def configured_model_id(settings: Settings) -> str | None:
    """Identificador del modelo configurado, sin construir el proveedor (dry-run, planificación)."""
    if settings.embedding_provider == "none":
        return None
    return f"openai:{settings.embedding_model}@{settings.embedding_dimensions}"


def build_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    """`None` con `EMBEDDING_PROVIDER=none`; `ConfigurationError` sin valores si falta la clave."""
    api_key = settings.require_openai_api_key()
    if api_key is None:
        return None
    return OpenAIEmbeddingProvider(
        api_key=api_key.get_secret_value(),
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.embedding_timeout_seconds,
        max_retries=settings.embedding_max_retries,
    )
