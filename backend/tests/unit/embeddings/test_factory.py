import pytest
from pydantic import SecretStr

from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.embeddings.providers.factory import (
    build_embedding_provider,
    configured_model_id,
)
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider

pytestmark = pytest.mark.req("FR-032", "MVP-12")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def settings(**values: object) -> Settings:
    return Settings(database_url=DATABASE_URL, **values)  # type: ignore[call-arg, arg-type]


def test_none_builds_no_provider() -> None:
    config = settings(embedding_provider="none")

    assert build_embedding_provider(config) is None
    assert configured_model_id(config) is None


def test_openai_builds_the_approved_provider() -> None:
    config = settings(embedding_provider="openai", openai_api_key=SecretStr("sk-no-real"))

    provider = build_embedding_provider(config)

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert provider.model_id == configured_model_id(config)
    assert provider.model_id == "openai:text-embedding-3-small@1536"


def test_openai_without_api_key_fails_without_exposing_values() -> None:
    config = settings(embedding_provider="openai", openai_api_key=None)

    with pytest.raises(ConfigurationError) as raised:
        build_embedding_provider(config)

    assert "OPENAI_API_KEY" in str(raised.value)
    assert DATABASE_URL not in str(raised.value)


def test_provider_uses_the_configured_limits() -> None:
    config = settings(
        embedding_provider="openai",
        openai_api_key=SecretStr("sk-no-real"),
        embedding_batch_size=8,
        embedding_timeout_seconds=7,
        embedding_max_retries=1,
    )

    provider = build_embedding_provider(config)

    assert isinstance(provider, OpenAIEmbeddingProvider)
    assert (provider.batch_size, provider.client.timeout, provider.client.max_retries) == (8, 7, 1)
