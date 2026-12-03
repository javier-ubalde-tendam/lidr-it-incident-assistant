"""Propagación de las variables de análisis al servicio `test` de Compose (T016, T017; CO2).

Las variables se declaran en `docker-compose.yml` con la forma `${VAR:-}`: dentro del contenedor
existen siempre (vacías si no se definen en `.env`) y `Settings` las trata como no definidas.
`OPENAI_API_KEY` no se propaga a `test`: las pruebas reales de proveedor son opt-in con `-e`.
"""

import os

import pytest

from incident_assistant.config import Settings

STARTUP_ENVIRONMENT = frozenset(os.environ)

ANALYSIS_VARIABLES = (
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
)

pytestmark = pytest.mark.req("002:FR-044", "002:FR-009", "002:FR-043", "002:CO2")


@pytest.mark.parametrize("variable", ANALYSIS_VARIABLES)
def test_every_contract_variable_is_a_setting_and_reaches_the_test_container(
    variable: str,
) -> None:
    assert variable.lower() in Settings.model_fields
    assert variable in STARTUP_ENVIRONMENT, (
        f"{variable} no llega al contenedor: declárala en x-analysis-environment (Compose)"
    )


def test_the_api_key_is_not_propagated_to_the_test_service() -> None:
    assert "OPENAI_API_KEY" not in STARTUP_ENVIRONMENT
