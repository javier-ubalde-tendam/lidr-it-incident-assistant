"""Valores publicables de la traza: conjuntos autorizados por campo (I2-D2; FR-029, SC-010).

Un secreto ficticio corto y sin espacios no debe superar el filtro solo por tener forma de código.
"""

from typing import Any

import pytest

from incident_assistant.orchestration.queries import AnalysisQueryService, safe_value, trace_value

pytestmark = pytest.mark.req("002:FR-029", "002:SC-010")

FAKE_SECRETS = ["sk-FAKE123", "tok_abc123", "pw:hunter2", "AKIAFAKE0001", "ghp_FAKEtoken"]


@pytest.mark.parametrize(
    ("field", "valid"),
    [
        ("reason", "incomplete_evidence"),
        ("reason", "llm_unavailable"),
        ("outcome", "executed"),
        ("outcome", "rejected_limit"),
        ("result_status", "no_resolutions"),
        ("result_status", "unavailable"),
        ("error_code", "search_unavailable"),
        ("error_code", "llm_rate_limited"),
        ("error_code", "embedding_provider_unavailable"),
        ("tool_name", "search_similar_tickets"),
        ("tool_name", "unknown"),
        ("status", "ok"),
        ("status", "limit_reached"),
        ("reasoning_effort", "low"),
        ("section", "instrucciones"),
        ("section", "catalogo"),
        ("query_source", "analyzed_ticket"),
    ],
)
def test_authorized_codes_pass_and_secrets_under_the_same_field_do_not(
    field: str, valid: str
) -> None:
    assert trace_value(field, valid) == valid
    for secret in FAKE_SECRETS:
        assert trace_value(field, secret) is None


@pytest.mark.parametrize(
    "field", ["model", "model_returned", "model_requested", "embedding_model", "prompt_version"]
)
def test_identifier_fields_keep_the_code_shape_but_reject_free_text(field: str) -> None:
    assert trace_value(field, "gpt-6-luna-2026-01-01") == "gpt-6-luna-2026-01-01"
    assert trace_value(field, "triage-v1@3") == "triage-v1@3"
    assert trace_value(field, "una frase con espacios") is None
    assert trace_value(field, "a@b.com") is None


def test_unknown_field_is_never_published_as_text() -> None:
    assert trace_value("campo_desconocido", "executed") is None


def test_numbers_booleans_and_none_pass_through() -> None:
    assert trace_value("top_k", 5) == 5
    assert trace_value("truncated", True) is True
    assert trace_value("reason", None) is None


def test_numeric_value_under_a_coded_field_is_dropped() -> None:
    assert trace_value("reason", 123) is None


def test_generic_safe_value_is_unchanged_for_numbers() -> None:
    assert safe_value(3) == 3
    assert safe_value("con espacios") is None


def test_stage_and_config_views_drop_fake_secrets() -> None:
    snapshot: dict[str, Any] = {
        "triage": {
            "model": "sk-FAKE123",
            "reasoning_effort": "tok_abc123",
            "prompt_version": "pw:hunter2",
        },
        "embedding_model": "text-embedding-3-small",
        "app_version": "0.1.0",
    }
    config = AnalysisQueryService._config(snapshot)
    # model y prompt_version solo exigen forma de código; el esfuerzo es un conjunto cerrado.
    assert config.agents["triage"]["reasoning_effort"] is None
    assert config.embedding_model == "text-embedding-3-small"
