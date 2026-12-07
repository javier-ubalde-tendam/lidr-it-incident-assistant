from typing import Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from incident_assistant.db.base import EMBEDDING_VECTOR_DIMENSIONS
from incident_assistant.llm.base import ReasoningEffort
from incident_assistant.llm.pricing import ModelPricing, PricingFormatError, parse_pricing

ADMIN_DATABASE_NAME = "postgres"
AUTH_SCRYPT_MIN_N = 2**17


class ConfigurationError(Exception):
    """Configuración incoherente para la operación solicitada; nunca incluye valores."""


class Settings(BaseSettings):
    """Configuración por variables de entorno (contracts/configuration.md).

    Los errores de validación no reproducen los valores recibidos (FR-042).
    """

    model_config = SettingsConfigDict(
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    postgres_db: str = "incidents"
    postgres_user: str = "incidents"
    postgres_password: SecretStr | None = None
    postgres_host_port: int = Field(default=5432, gt=0, le=65535)
    database_url: SecretStr
    test_database_admin_url_override: SecretStr | None = Field(
        default=None, validation_alias="TEST_DATABASE_ADMIN_URL"
    )

    embedding_provider: Literal["openai", "none"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = EMBEDDING_VECTOR_DIMENSIONS
    embedding_batch_size: int = Field(default=64, gt=0)
    embedding_timeout_seconds: float = Field(default=30, gt=0)
    embedding_max_retries: int = Field(default=3, ge=0)
    openai_api_key: SecretStr | None = None

    chunk_max_chars: int = Field(default=2000, gt=0)
    chunk_overlap_chars: int = Field(default=200, ge=0)

    import_max_records: int = Field(default=10_000, gt=0)
    import_max_file_mb: int = Field(default=50, gt=0)
    import_default_timezone: str = "UTC"

    search_default_top_k: int = Field(default=5, gt=0)
    search_max_top_k: int = Field(default=50, gt=0)
    search_min_similarity: float | None = Field(default=None, ge=0, le=1)
    search_excerpt_chars: int = Field(default=300, gt=0)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    auth_session_ttl_minutes: int = Field(default=480, gt=0)
    auth_scrypt_n: int = AUTH_SCRYPT_MIN_N
    auth_scrypt_r: int = Field(default=8, gt=0)
    auth_scrypt_p: int = Field(default=1, gt=0)
    api_host_port: int = Field(default=8000, gt=0, le=65535)

    llm_provider: Literal["openai", "none"] = "openai"
    triage_llm_model: str = "gpt-6-luna"
    investigator_llm_model: str = "gpt-6-luna"
    triage_llm_reasoning_effort: ReasoningEffort = "low"
    investigator_llm_reasoning_effort: ReasoningEffort = "low"
    llm_timeout_seconds: float = Field(default=30, gt=0)
    llm_max_attempts: int = Field(default=2, gt=0)
    llm_pricing_json: str | None = None
    triage_max_iterations: int = Field(default=4, gt=0)
    investigator_max_iterations: int = Field(default=12, gt=0)
    triage_max_tool_calls: int = Field(default=4, gt=0)
    investigator_max_tool_calls: int = Field(default=14, gt=0)
    triage_timeout_seconds: float = Field(default=45, gt=0)
    investigator_timeout_seconds: float = Field(default=75, gt=0)
    triage_max_output_tokens: int = Field(default=2000, gt=0)
    investigator_max_output_tokens: int = Field(default=3000, gt=0)
    analysis_timeout_seconds: float = Field(default=120, gt=0)
    analysis_stale_grace_seconds: float = Field(default=30, gt=0)
    context_max_chars: int = Field(default=16_000, gt=0)
    triage_stage_max_input_chars: int = Field(default=48_000, gt=0)
    investigator_stage_max_input_chars: int = Field(default=64_000, gt=0)
    tool_result_max_chars: int = Field(default=6_000, gt=0)
    agent_search_max_top_k: int = Field(default=10, gt=0)
    agent_embedding_timeout_seconds: float = Field(default=10, gt=0)
    tool_db_timeout_seconds: float = Field(default=5, gt=0)
    eval_judge_model: str = "gpt-6.1-terra"

    @field_validator("llm_pricing_json")
    @classmethod
    def _valid_pricing(cls, value: str | None) -> str | None:
        try:
            parse_pricing(value)
        except PricingFormatError as error:
            raise ValueError(str(error)) from None
        return value

    @field_validator("auth_scrypt_n")
    @classmethod
    def _valid_scrypt_cost(cls, value: int) -> int:
        if value < AUTH_SCRYPT_MIN_N or value & (value - 1):
            raise ValueError(
                f"AUTH_SCRYPT_N debe ser una potencia de 2 igual o superior a {AUTH_SCRYPT_MIN_N}"
            )
        return value

    @field_validator("database_url", "test_database_admin_url_override")
    @classmethod
    def _valid_postgresql_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError:
            raise ValueError("debe ser una URL de SQLAlchemy válida") from None
        if not url.drivername.startswith("postgresql"):
            raise ValueError("debe ser una URL de PostgreSQL")
        return value

    @field_validator("import_default_timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError, ValueError:
            raise ValueError("debe ser un identificador de zona horaria IANA") from None
        return value

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.embedding_dimensions != EMBEDDING_VECTOR_DIMENSIONS:
            raise ValueError(
                "EMBEDDING_DIMENSIONS debe coincidir con la dimensión VECTOR(n) del esquema"
            )
        if self.chunk_overlap_chars >= self.chunk_max_chars:
            raise ValueError("CHUNK_OVERLAP_CHARS debe ser menor que CHUNK_MAX_CHARS")
        if self.search_default_top_k > self.search_max_top_k:
            raise ValueError("SEARCH_DEFAULT_TOP_K no puede superar SEARCH_MAX_TOP_K")
        self._check_agent_limits()
        return self

    def _check_agent_limits(self) -> None:
        stage_deadlines = (self.triage_timeout_seconds, self.investigator_timeout_seconds)
        if max(stage_deadlines) > self.analysis_timeout_seconds:
            raise ValueError(
                "TRIAGE_TIMEOUT_SECONDS e INVESTIGATOR_TIMEOUT_SECONDS no pueden superar "
                "ANALYSIS_TIMEOUT_SECONDS"
            )
        if max(self.agent_embedding_timeout_seconds, self.tool_db_timeout_seconds) >= min(
            stage_deadlines
        ):
            raise ValueError(
                "AGENT_EMBEDDING_TIMEOUT_SECONDS y TOOL_DB_TIMEOUT_SECONDS deben ser menores "
                "que los plazos de etapa"
            )
        if "agent_search_max_top_k" not in self.model_fields_set:
            # El defecto se ajusta a un SEARCH_MAX_TOP_K bajo de 001; un valor explícito se valida.
            self.agent_search_max_top_k = min(
                self.agent_search_max_top_k, self.search_max_top_k - 1
            )
        if not 1 <= self.agent_search_max_top_k <= self.search_max_top_k - 1:
            raise ValueError(
                "AGENT_SEARCH_MAX_TOP_K + 1 no puede superar SEARCH_MAX_TOP_K (y debe ser ≥ 1)"
            )

    @property
    def llm_pricing(self) -> dict[str, ModelPricing]:
        """Precios USD/MTok por modelo; vacío si `LLM_PRICING_JSON` no está definido."""
        return parse_pricing(self.llm_pricing_json)

    def require_llm_api_key(self) -> SecretStr | None:
        """Devuelve la clave si el proveedor es `openai`; `None` con `LLM_PROVIDER=none`."""
        if self.llm_provider != "openai":
            return None
        if self.openai_api_key is None:
            raise ConfigurationError("OPENAI_API_KEY es obligatoria con LLM_PROVIDER=openai")
        return self.openai_api_key

    @property
    def test_database_admin_url(self) -> SecretStr:
        """Conexión con permiso CREATEDB para las bases temporales de test."""
        if self.test_database_admin_url_override is not None:
            return self.test_database_admin_url_override
        url = make_url(self.database_url.get_secret_value()).set(database=ADMIN_DATABASE_NAME)
        return SecretStr(url.render_as_string(hide_password=False))

    def require_openai_api_key(self) -> SecretStr | None:
        """Devuelve la clave si el proveedor es `openai`; `None` si no se indexa ni busca."""
        if self.embedding_provider != "openai":
            return None
        if self.openai_api_key is None:
            raise ConfigurationError(
                "OPENAI_API_KEY es obligatoria con EMBEDDING_PROVIDER=openai "
                "cuando la ejecución indexa o busca"
            )
        return self.openai_api_key
