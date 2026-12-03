"""Factoría del proveedor de embeddings (FR-032, MVP-12): `none` persiste sin indexar."""

from openai import OpenAI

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


def build_agent_embedding_provider(
    settings: Settings, *, client: OpenAI | None = None
) -> EmbeddingProvider | None:
    """Proveedor de embeddings dedicado a las herramientas de los agentes (R-05).

    Mismo modelo y dimensiones que el de importación, pero con `AGENT_EMBEDDING_TIMEOUT_SECONDS` y
    sin reintentos del SDK: cada fallo se acota al plazo y lo gestiona la herramienta. Un `client`
    real inyectado (p. ej. con `base_url` hacia un puerto cerrado) aísla el fallo de embeddings sin
    afectar al LLM; se usa una copia con el timeout y los reintentos de agentes. El proveedor de
    importación no cambia.
    """
    if settings.embedding_provider == "none":
        return None
    api_key = ""
    agent_client = None
    if client is None:
        key = settings.require_openai_api_key()
        api_key = key.get_secret_value() if key is not None else ""
    else:
        agent_client = client.with_options(
            timeout=settings.agent_embedding_timeout_seconds, max_retries=0
        )
    return OpenAIEmbeddingProvider(
        api_key=api_key,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.agent_embedding_timeout_seconds,
        max_retries=0,
        client=agent_client,
    )
