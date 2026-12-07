"""Configuración del proveedor de lenguaje, límites y plazos (T016, T017; configuration.md).

Valores por defecto aprobados, validaciones de arranque y ausencia de valores en los errores.
"""

import pytest
from pydantic import SecretStr, ValidationError

from incident_assistant.config import ConfigurationError, Settings

DB_URL = "postgresql+psycopg://incidents:S3cretPwd@db:5432/incidents"
LLM_ENV_VARS = (
    "LLM_PROVIDER",
    "TRIAGE_LLM_MODEL",
    "INVESTIGATOR_LLM_MODEL",
    "TRIAGE_LLM_REASONING_EFFORT",
    "INVESTIGATOR_LLM_REASONING_EFFORT",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_ATTEMPTS",
    "LLM_PRICING_JSON",
    "TRIAGE_MAX_ITERATIONS",
    "INVESTIGATOR_MAX_ITERATIONS",
    "TRIAGE_MAX_TOOL_CALLS",
    "INVESTIGATOR_MAX_TOOL_CALLS",
    "TRIAGE_TIMEOUT_SECONDS",
    "INVESTIGATOR_TIMEOUT_SECONDS",
    "TRIAGE_MAX_OUTPUT_TOKENS",
    "INVESTIGATOR_MAX_OUTPUT_TOKENS",
    "ANALYSIS_TIMEOUT_SECONDS",
    "ANALYSIS_STALE_GRACE_SECONDS",
    "CONTEXT_MAX_CHARS",
    "TRIAGE_STAGE_MAX_INPUT_CHARS",
    "INVESTIGATOR_STAGE_MAX_INPUT_CHARS",
    "TOOL_RESULT_MAX_CHARS",
    "AGENT_SEARCH_MAX_TOP_K",
    "AGENT_EMBEDDING_TIMEOUT_SECONDS",
    "TOOL_DB_TIMEOUT_SECONDS",
    "EVAL_JUDGE_MODEL",
    "OPENAI_API_KEY",
    "SEARCH_MAX_TOP_K",
    "SEARCH_DEFAULT_TOP_K",
)

pytestmark = pytest.mark.req("002:FR-044", "002:FR-009", "002:FR-043", "002:FR-045")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LLM_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", DB_URL)


def load() -> Settings:
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_defaults_match_the_approved_contract() -> None:
    settings = load()

    assert settings.llm_provider == "openai"
    assert (settings.triage_llm_model, settings.investigator_llm_model) == (
        "gpt-6-luna",
        "gpt-6-luna",
    )
    assert settings.triage_llm_reasoning_effort == "low"
    assert settings.investigator_llm_reasoning_effort == "low"
    assert (settings.llm_timeout_seconds, settings.llm_max_attempts) == (30, 2)
    assert settings.llm_pricing == {}
    assert (settings.triage_max_iterations, settings.investigator_max_iterations) == (4, 12)
    assert (settings.triage_max_tool_calls, settings.investigator_max_tool_calls) == (4, 14)
    assert (settings.triage_timeout_seconds, settings.investigator_timeout_seconds) == (45, 75)
    assert (settings.triage_max_output_tokens, settings.investigator_max_output_tokens) == (
        2000,
        3000,
    )
    assert settings.analysis_timeout_seconds == 120
    assert settings.analysis_stale_grace_seconds == 30
    assert settings.context_max_chars == 16_000
    assert settings.triage_stage_max_input_chars == 48_000
    assert settings.investigator_stage_max_input_chars == 64_000
    assert settings.tool_result_max_chars == 6_000
    assert settings.agent_search_max_top_k == 10
    assert settings.agent_embedding_timeout_seconds == 10
    assert settings.tool_db_timeout_seconds == 5
    assert settings.eval_judge_model == "gpt-6.1-terra"


def test_agent_models_and_reasoning_are_configured_independently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRIAGE_LLM_MODEL", "gpt-6.1-terra")
    monkeypatch.setenv("INVESTIGATOR_LLM_REASONING_EFFORT", "high")

    settings = load()

    assert settings.triage_llm_model == "gpt-6.1-terra"
    assert settings.investigator_llm_model == "gpt-6-luna"
    assert settings.triage_llm_reasoning_effort == "low"
    assert settings.investigator_llm_reasoning_effort == "high"


def test_empty_values_fall_back_to_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LLM_ENV_VARS:
        monkeypatch.setenv(name, "")

    settings = load()

    assert settings.triage_llm_model == "gpt-6-luna"
    assert settings.analysis_timeout_seconds == 120
    assert settings.llm_pricing == {}
    assert settings.openai_api_key is None


def test_llm_provider_none_is_accepted_and_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "none")

    settings = load()

    assert settings.llm_provider == "none"
    assert settings.require_llm_api_key() is None


def test_openai_without_key_starts_but_the_key_requirement_fails_without_values() -> None:
    settings = load()

    with pytest.raises(ConfigurationError) as raised:
        settings.require_llm_api_key()

    assert "OPENAI_API_KEY" in str(raised.value)


def test_openai_with_key_returns_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value")

    key = load().require_llm_api_key()

    assert isinstance(key, SecretStr) and key.get_secret_value() == "sk-test-value"


@pytest.mark.parametrize(
    "name",
    [
        "LLM_TIMEOUT_SECONDS",
        "LLM_MAX_ATTEMPTS",
        "TRIAGE_MAX_ITERATIONS",
        "INVESTIGATOR_MAX_ITERATIONS",
        "TRIAGE_MAX_TOOL_CALLS",
        "INVESTIGATOR_MAX_TOOL_CALLS",
        "TRIAGE_TIMEOUT_SECONDS",
        "INVESTIGATOR_TIMEOUT_SECONDS",
        "TRIAGE_MAX_OUTPUT_TOKENS",
        "INVESTIGATOR_MAX_OUTPUT_TOKENS",
        "ANALYSIS_TIMEOUT_SECONDS",
        "ANALYSIS_STALE_GRACE_SECONDS",
        "CONTEXT_MAX_CHARS",
        "TRIAGE_STAGE_MAX_INPUT_CHARS",
        "INVESTIGATOR_STAGE_MAX_INPUT_CHARS",
        "TOOL_RESULT_MAX_CHARS",
        "AGENT_SEARCH_MAX_TOP_K",
        "AGENT_EMBEDDING_TIMEOUT_SECONDS",
        "TOOL_DB_TIMEOUT_SECONDS",
    ],
)
@pytest.mark.parametrize("value", ["0", "-1"])
def test_limits_and_deadlines_must_be_positive(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        load()


@pytest.mark.parametrize(
    "variable", ["TRIAGE_LLM_REASONING_EFFORT", "INVESTIGATOR_LLM_REASONING_EFFORT"]
)
def test_reasoning_effort_is_a_closed_catalog(
    monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    for value in ("none", "low", "medium", "high"):
        monkeypatch.setenv(variable, value)
        assert load() is not None
    monkeypatch.setenv(variable, "extreme")

    with pytest.raises(ValidationError):
        load()


def test_llm_provider_is_a_closed_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")

    with pytest.raises(ValidationError):
        load()


@pytest.mark.parametrize(
    ("stage", "value"),
    [("TRIAGE_TIMEOUT_SECONDS", "121"), ("INVESTIGATOR_TIMEOUT_SECONDS", "121")],
)
def test_stage_deadlines_cannot_exceed_the_global_deadline(
    monkeypatch: pytest.MonkeyPatch, stage: str, value: str
) -> None:
    monkeypatch.setenv(stage, value)

    with pytest.raises(ValidationError):
        load()
    monkeypatch.setenv(stage, "120")
    assert load() is not None


@pytest.mark.parametrize("variable", ["AGENT_EMBEDDING_TIMEOUT_SECONDS", "TOOL_DB_TIMEOUT_SECONDS"])
def test_embedding_and_sql_timeouts_must_be_below_every_stage_deadline(
    monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    monkeypatch.setenv("TRIAGE_TIMEOUT_SECONDS", "20")
    monkeypatch.setenv(variable, "20")

    with pytest.raises(ValidationError):
        load()
    monkeypatch.setenv(variable, "19")
    assert load() is not None


def test_agent_search_top_k_must_leave_room_for_the_ticket_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SEARCH_MAX_TOP_K", "11")
    monkeypatch.setenv("AGENT_SEARCH_MAX_TOP_K", "11")

    with pytest.raises(ValidationError):
        load()
    monkeypatch.setenv("AGENT_SEARCH_MAX_TOP_K", "10")
    assert load().agent_search_max_top_k == 10


def test_unset_agent_top_k_adapts_to_a_small_search_limit_of_001(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # La configuración de 001 con SEARCH_MAX_TOP_K bajo sigue siendo válida si no se fija el valor.
    monkeypatch.setenv("SEARCH_MAX_TOP_K", "3")
    monkeypatch.setenv("SEARCH_DEFAULT_TOP_K", "2")

    assert load().agent_search_max_top_k == 2


def test_a_search_limit_of_one_leaves_no_room_for_agents(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_MAX_TOP_K", "1")
    monkeypatch.setenv("SEARCH_DEFAULT_TOP_K", "1")

    with pytest.raises(ValidationError):
        load()


def test_pricing_json_is_parsed_per_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "LLM_PRICING_JSON",
        '{"gpt-6-luna": {"input": 0.1, "cached_input": 0.01, "output": 0.5},'
        ' "gpt-6.1-terra": {"input": 1, "cached_input": 0.05, "output": 5}}',
    )

    pricing = load().llm_pricing

    assert set(pricing) == {"gpt-6-luna", "gpt-6.1-terra"}
    assert str(pricing["gpt-6-luna"].cached_input) == "0.01"


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"gpt-6-luna": 1}',
        '{"gpt-6-luna": {"input": 0.1, "output": 0.5}}',
        '{"gpt-6-luna": {"input": -1, "cached_input": 0, "output": 0}}',
        '{"gpt-6-luna": {"input": "x", "cached_input": 0, "output": 0}}',
        '{"gpt-6-luna": {"input": true, "cached_input": 0, "output": 0}}',
        '{"": {"input": 1, "cached_input": 0, "output": 0}}',
    ],
)
def test_invalid_pricing_json_is_rejected_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("LLM_PRICING_JSON", raw)

    with pytest.raises(ValidationError) as raised:
        load()

    assert raw not in str(raised.value)


def test_secrets_never_appear_in_validation_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-super-secret-value")
    monkeypatch.setenv("TRIAGE_MAX_ITERATIONS", "0")

    with pytest.raises(ValidationError) as raised:
        load()

    assert "sk-super-secret-value" not in str(raised.value)
