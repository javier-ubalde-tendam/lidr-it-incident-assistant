"""`FakeLLMProvider`: proveedor guionizado, solo para pruebas unitarias (T021; aplazado de T016).

No es seleccionable por configuración ni lo devuelve la factoría del producto, y no acredita
requisitos de IA real.
"""

import pathlib

import pytest

from incident_assistant.config import Settings
from incident_assistant.llm.base import (
    LLMProvider,
    LLMProviderRejected,
    LLMProviderUnavailable,
    LLMRequest,
    OutputSchema,
    message_item,
)
from incident_assistant.llm.factory import build_llm_provider
from tests.support.fake_llm_provider import (
    FakeLLMProvider,
    ScriptExhausted,
    failure,
    final_output,
    tool_call,
)

pytestmark = pytest.mark.req("002:FR-044", "MVP-12", "002:R-19")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
SRC = pathlib.Path(__file__).resolve().parents[3] / "src" / "incident_assistant"


def a_request(text: str = "hola") -> LLMRequest:
    return LLMRequest(
        model="gpt-6-luna",
        reasoning_effort="low",
        instructions="instrucciones",
        items=[message_item("user", text)],
        tools=[],
        tool_choice="required",
        output_schema=OutputSchema(name="out", schema={"type": "object"}),
        max_output_tokens=100,
        timeout_seconds=5,
    )


def test_it_satisfies_the_provider_contract_and_replays_the_script_in_order() -> None:
    provider: LLMProvider = FakeLLMProvider(
        [tool_call("get_catalog", call_id="c1"), final_output({"summary": "ok"})]
    )

    first = provider.generate(a_request())
    second = provider.generate(a_request())

    assert provider.provider_id == "fake"
    assert [c.name for c in first.tool_calls] == ["get_catalog"]
    assert first.output_text is None
    assert first.continuation[-1]["type"] == "function_call"
    assert second.tool_calls == []
    assert second.output_text == '{"summary": "ok"}'
    assert second.model_returned == "gpt-6-luna-fake"


def test_a_scripted_error_is_raised_and_a_call_without_script_fails_loudly() -> None:
    provider = FakeLLMProvider([failure(LLMProviderUnavailable("x", code="llm_timeout"))])

    with pytest.raises(LLMProviderUnavailable):
        provider.generate(a_request())
    with pytest.raises(ScriptExhausted):
        provider.generate(a_request())
    assert provider.calls == 2 and provider.remaining == 0


def test_every_request_is_recorded_for_inspection() -> None:
    provider = FakeLLMProvider([final_output({}), failure(LLMProviderRejected("x"))])
    provider.generate(a_request("primera"))
    with pytest.raises(LLMProviderRejected):
        provider.generate(a_request("segunda"))

    assert [r.items[0]["content"] for r in provider.requests] == ["primera", "segunda"]
    assert "primera" in provider.sent_text() and "segunda" in provider.sent_text()


def test_simulated_time_advances_the_test_clock() -> None:
    elapsed: list[float] = []
    provider = FakeLLMProvider([final_output({}, elapse=7.5)], tick=elapsed.append)

    provider.generate(a_request())

    assert elapsed == [7.5]


def test_the_product_factory_never_returns_the_simulated_provider() -> None:
    settings = Settings(database_url=DATABASE_URL, llm_provider="openai")  # type: ignore[call-arg]

    provider = build_llm_provider(settings)

    assert provider is not None
    assert not isinstance(provider, FakeLLMProvider)
    with pytest.raises(ValueError):
        Settings(database_url=DATABASE_URL, llm_provider="fake")  # type: ignore[call-arg]


def test_no_product_module_imports_or_names_the_simulated_provider() -> None:
    offenders = [
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if "fake_llm_provider" in path.read_text(encoding="utf-8")
        or "FakeLLMProvider" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []
