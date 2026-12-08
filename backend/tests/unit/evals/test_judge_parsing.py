"""Juez de fundamentación (T051; D-08): parsing, petición, fallos y resumen.

Proveedor de lenguaje simulado (solo tests unitarios): no es evidencia de calidad del juez.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from evals.assistant.judge import (
    JUDGE_REASONING_EFFORT,
    Claim,
    InvalidJudgment,
    judge_block,
    judge_claim,
    judge_prompt,
    parse_judgment,
    summarize,
)
from pydantic import SecretStr

from incident_assistant.agents.prompts import VersionedPrompt
from incident_assistant.config import Settings
from incident_assistant.llm.base import (
    LLMProviderUnavailable,
    LLMRequest,
    LLMResponse,
    LLMUsage,
)

pytestmark = pytest.mark.req("FR-045", "RA-05")

FAKE_SECRET = "sk-proj-FICTICIA0000000000000000000000000000"


@dataclass
class FakeJudgeLLM:
    outputs: list[object]
    requests: list[LLMRequest] = field(default_factory=list)

    @property
    def provider_id(self) -> str:
        return "fake"

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return LLMResponse(
            tool_calls=[],
            output_text=str(output),
            continuation=[],
            usage=LLMUsage(100, 0, 20, 5),
            model_returned="gpt-6.1-terra-2026",
            latency_ms=300,
            incomplete_reason=None,
        )


def settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        database_url=SecretStr("postgresql+psycopg://u:p@db:5432/x"),
        eval_judge_model="gpt-6.1-terra",
    )


def claim(claim_id: str = "7:step:0", situation: str = "relevant_with_resolutions") -> Claim:
    return Claim(
        claim_id=claim_id,
        case_id="std-001",
        analysis_id=7,
        agent="investigator",
        element="step",
        index=0,
        situation=situation,
        text=f"Relanzar el lote pendiente con la clave {FAKE_SECRET}.",
        evidence=("1) Relanzar únicamente el lote pendiente desde la consola de integración.",),
    )


def verdict(value: str) -> str:
    return json.dumps({"verdict": value, "reason": "motivo breve"})


@pytest.mark.parametrize("value", ["supported", "not_supported"])
def test_parse_valid_judgment(value: str) -> None:
    assert parse_judgment(verdict(value)) == value


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "no es json",
        json.dumps({"verdict": "maybe", "reason": "x"}),
        json.dumps({"reason": "sin veredicto"}),
        json.dumps(["supported"]),
    ],
)
def test_parse_rejects_invalid_judgments(raw: str | None) -> None:
    with pytest.raises(InvalidJudgment):
        parse_judgment(raw)


def test_request_uses_the_judge_model_without_tools_and_with_protected_text() -> None:
    llm = FakeJudgeLLM([verdict("supported")])

    result = judge_claim(llm, claim(), settings())

    request = llm.requests[0]
    assert request.model == "gpt-6.1-terra"
    assert request.reasoning_effort == JUDGE_REASONING_EFFORT
    assert request.tools == [] and request.tool_choice == "none"
    assert request.instructions == judge_prompt().text
    sent = json.dumps(list(request.items), ensure_ascii=False)
    assert FAKE_SECRET not in sent
    assert "Relanzar únicamente el lote pendiente" in sent
    assert result.status == "judged" and result.verdict == "supported"
    assert result.model_returned == "gpt-6.1-terra-2026"


def test_provider_failures_and_invalid_responses_are_counted_not_hidden() -> None:
    llm = FakeJudgeLLM([LLMProviderUnavailable("caído"), "basura", verdict("not_supported")])

    failed = judge_claim(llm, claim("1:step:0"), settings())
    invalid = judge_claim(llm, claim("1:step:1"), settings())
    unsupported = judge_claim(llm, claim("1:cause:0"), settings())

    assert (failed.status, failed.verdict, failed.error_code) == ("failed", None, "llm_unavailable")
    assert (invalid.status, invalid.verdict) == ("invalid_response", None)
    assert unsupported.verdict == "not_supported"

    summary = summarize([failed, invalid, unsupported])
    assert summary["claims_total"] == 3
    assert summary["judged_claims"] == 1
    assert summary["supported"] == 0
    assert summary["judge_failures"] == 1
    assert summary["invalid_responses"] == 1
    assert summary["by_stratum"] == {
        "investigator|relevant_with_resolutions": {"claims": 3, "judged": 1, "supported": 0}
    }
    assert summary["claims"][0] == {
        "claim_id": "1:step:0",
        "case_id": "std-001",
        "agent": "investigator",
        "situation": "relevant_with_resolutions",
        "status": "failed",
        "verdict": None,
    }


def test_judge_prompt_is_versioned_like_the_agent_prompts() -> None:
    prompt = judge_prompt()
    path = Path(__file__).resolve().parents[3] / "evals" / "assistant" / "prompts" / "judge.md"

    assert (
        prompt.prompt_version
        == VersionedPrompt.from_text("judge", path.read_text(encoding="utf-8")).prompt_version
    )
    assert len(prompt.prompt_version) == 12
    assert "respaldada" in prompt.text


def test_judge_block_records_model_effort_and_prompt_version() -> None:
    assert judge_block(settings()) == {
        "model": "gpt-6.1-terra",
        "reasoning_effort": JUDGE_REASONING_EFFORT,
        "prompt_version": judge_prompt().prompt_version,
        "rubric": "binary_per_claim",
    }
