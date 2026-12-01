import pytest
from pydantic import ValidationError

from incident_assistant.config import ConfigurationError, Settings

DB_URL = "postgresql+psycopg://incidents:S3cretPwd@db:5432/incidents"

SETTINGS_ENV_VARS = (
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST_PORT",
    "DATABASE_URL",
    "TEST_DATABASE_ADMIN_URL",
    "EMBEDDING_PROVIDER",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIMENSIONS",
    "EMBEDDING_BATCH_SIZE",
    "EMBEDDING_TIMEOUT_SECONDS",
    "EMBEDDING_MAX_RETRIES",
    "OPENAI_API_KEY",
    "CHUNK_MAX_CHARS",
    "CHUNK_OVERLAP_CHARS",
    "IMPORT_MAX_RECORDS",
    "IMPORT_MAX_FILE_MB",
    "IMPORT_DEFAULT_TIMEZONE",
    "SEARCH_DEFAULT_TOP_K",
    "SEARCH_MAX_TOP_K",
    "SEARCH_MIN_SIMILARITY",
    "SEARCH_EXCERPT_CHARS",
    "LOG_LEVEL",
    "LOG_FORMAT",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", DB_URL)


def load() -> Settings:
    return Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.req("FR-032", "FR-033", "FR-042")
def test_defaults_match_contract() -> None:
    settings = load()

    assert settings.search_default_top_k == 5
    assert settings.search_max_top_k == 50
    assert settings.search_min_similarity is None
    assert settings.search_excerpt_chars == 300
    assert settings.import_max_records == 10_000
    assert settings.import_max_file_mb == 50
    assert settings.import_default_timezone == "UTC"
    assert settings.embedding_provider == "openai"
    assert settings.embedding_model == "text-embedding-3-small"
    assert settings.embedding_dimensions == 1536
    assert settings.embedding_batch_size == 64
    assert settings.embedding_timeout_seconds == 30
    assert settings.embedding_max_retries == 3
    assert settings.chunk_max_chars == 2000
    assert settings.chunk_overlap_chars == 200
    assert settings.log_level == "INFO"
    assert settings.log_format == "json"


@pytest.mark.req("FR-032")
def test_environment_overrides_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_DEFAULT_TOP_K", "8")
    monkeypatch.setenv("IMPORT_MAX_RECORDS", "250")
    monkeypatch.setenv("IMPORT_DEFAULT_TIMEZONE", "Europe/Madrid")
    monkeypatch.setenv("SEARCH_MIN_SIMILARITY", "0.35")

    settings = load()

    assert settings.search_default_top_k == 8
    assert settings.import_max_records == 250
    assert settings.import_default_timezone == "Europe/Madrid"
    assert settings.search_min_similarity == pytest.approx(0.35)


@pytest.mark.req("FR-032")
def test_empty_environment_values_are_treated_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_MIN_SIMILARITY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")

    settings = load()

    assert settings.search_min_similarity is None
    assert settings.openai_api_key is None


@pytest.mark.req("FR-032")
def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL")

    with pytest.raises(ValidationError):
        load()


@pytest.mark.req("FR-042")
def test_missing_openai_key_is_not_an_error_until_credentials_are_required() -> None:
    settings = load()

    assert settings.openai_api_key is None
    with pytest.raises(ConfigurationError) as error:
        settings.require_openai_api_key()
    assert "OPENAI_API_KEY" in str(error.value)


@pytest.mark.req("FR-042")
def test_openai_key_is_not_required_when_provider_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")

    assert load().require_openai_api_key() is None


@pytest.mark.req("FR-042")
def test_openai_key_is_returned_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")

    key = load().require_openai_api_key()

    assert key is not None
    assert key.get_secret_value() == "sk-test-not-a-real-key"


@pytest.mark.req("FR-033", "FR-042")
def test_inconsistent_embedding_dimensions_fail_without_exposing_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "987")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")

    with pytest.raises(ValidationError) as error:
        load()

    message = str(error.value)
    assert "EMBEDDING_DIMENSIONS" in message
    assert "987" not in message
    assert "sk-test-not-a-real-key" not in message
    assert "S3cretPwd" not in message


@pytest.mark.req("FR-042")
def test_secrets_are_not_exposed_by_repr_or_str(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("POSTGRES_PASSWORD", "PgPassw0rd-local")

    settings = load()
    rendered = f"{settings!r} {settings!s} {settings.model_dump()}"

    for secret in ("sk-test-not-a-real-key", "PgPassw0rd-local", "S3cretPwd"):
        assert secret not in rendered
    assert settings.database_url.get_secret_value() == DB_URL


@pytest.mark.req("FR-033")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("IMPORT_DEFAULT_TIMEZONE", "Mars/Olympus_Mons"),
        ("CHUNK_OVERLAP_CHARS", "2000"),
        ("SEARCH_MIN_SIMILARITY", "1.5"),
        ("SEARCH_DEFAULT_TOP_K", "51"),
        ("IMPORT_MAX_RECORDS", "-7"),
        ("EMBEDDING_PROVIDER", "azure"),
    ],
)
def test_invalid_values_are_rejected_without_echoing_them(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError) as error:
        load()

    assert value not in str(error.value)


@pytest.mark.req("FR-032")
def test_test_database_admin_url_is_derived_from_database_url() -> None:
    admin_url = load().test_database_admin_url

    assert (
        admin_url.get_secret_value() == "postgresql+psycopg://incidents:S3cretPwd@db:5432/postgres"
    )


@pytest.mark.req("FR-032")
def test_test_database_admin_url_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    override = "postgresql+psycopg://admin:Adm1n@db:5432/template1"
    monkeypatch.setenv("TEST_DATABASE_ADMIN_URL", override)

    assert load().test_database_admin_url.get_secret_value() == override
