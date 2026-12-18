"""Juez de fundamentación por afirmación (T051; D-08; contracts/evaluation.md §2).

Rúbrica **binaria por afirmación** (`supported` / `not_supported`) sobre las causas y pasos
**mostrados** (ya validados) del Investigador frente a las evidencias que citó. No confunde la
validez de una cita (FR-022, métrica `citations`) con la fundamentación de la afirmación.

- Modelo: `EVAL_JUDGE_MODEL` (por defecto `gpt-6.1-terra`), independiente de los agentes;
  razonamiento fijo `low` (constante registrada). Prompt versionado `prompts/judge.md` (SHA-256 de
  12 caracteres, mismo criterio que los prompts de agentes).
- El texto enviado se protege antes (`DataProtector.anonymize_for_external`, FR-044).
- Los fallos del proveedor y las respuestas inválidas se **contabilizan** (nunca se descartan en
  silencio) y no se reintentan.
- Los textos de afirmaciones y evidencias solo viven en memoria; los resultados guardan IDs.
- Procedencia (T055): junto a cada evidencia citada el juez recibe su procedencia persistida
  (`origin`, `provenance`, `validation_status`, `source_validation_status`), nunca derivada del
  texto libre del agente, para no penalizar la cláusula de procedencia exigida al Investigador.

"""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

from evals.assistant.observations import CaseObservation
from evals.common.database import ScenarioWorld
from incident_assistant.agents.prompts import VersionedPrompt
from incident_assistant.config import Settings
from incident_assistant.llm.base import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    OutputSchema,
    message_item,
)
from incident_assistant.llm.schema import strict_json_schema
from incident_assistant.protection.protector import DataProtector

PROMPT_PATH = Path(__file__).parent / "prompts" / "judge.md"
JUDGE_REASONING_EFFORT: Literal["low"] = "low"
JUDGE_MAX_OUTPUT_TOKENS = 800
JUDGE_TIMEOUT_SECONDS = 60.0
AGENT = "investigator"
Verdict = Literal["supported", "not_supported"]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Verdict
    reason: str = Field(max_length=300)


class InvalidJudgment(ValueError):
    """Respuesta del juez fuera del esquema."""


@dataclass(frozen=True)
class EvidenceProvenance:
    """Procedencia persistida de una evidencia citada (resolución o ticket)."""

    kind: str  # resolution | ticket
    origin: str | None = None
    provenance: str | None = None
    validation_status: str | None = None
    source_validation_status: str | None = None

    def as_payload(self, number: int) -> dict[str, Any]:
        entry: dict[str, Any] = {"evidencia": number, "tipo": self.kind}
        for key in ("origin", "provenance", "validation_status", "source_validation_status"):
            value = getattr(self, key)
            if value is not None:
                entry[key] = value
        return entry


@dataclass(frozen=True)
class Claim:
    claim_id: str  # "<analysis_id>:<cause|step>:<índice>"
    case_id: str
    analysis_id: int
    agent: str
    element: str
    index: int
    situation: str
    text: str  # solo en memoria
    evidence: tuple[str, ...]  # solo en memoria
    # Paralela a `evidence` (misma longitud); vacía si no hay procedencia disponible.
    evidence_provenance: tuple[EvidenceProvenance, ...] = ()

    @property
    def provenance_available(self) -> bool:
        return len(self.evidence_provenance) == len(self.evidence)


@dataclass(frozen=True)
class JudgeResult:
    claim_id: str
    case_id: str
    agent: str
    situation: str
    status: str  # judged | invalid_response | failed
    verdict: Verdict | None = None
    error_code: str | None = None
    model_returned: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    provenance_available: bool = True


@cache
def judge_prompt() -> VersionedPrompt:
    return VersionedPrompt.from_text("judge", PROMPT_PATH.read_text(encoding="utf-8"))


def judge_block(settings: Settings) -> dict[str, Any]:
    return {
        "model": settings.eval_judge_model,
        "reasoning_effort": JUDGE_REASONING_EFFORT,
        "prompt_version": judge_prompt().prompt_version,
        "rubric": "binary_per_claim",
    }


def parse_judgment(raw: str | None) -> Verdict:
    if not raw:
        raise InvalidJudgment("respuesta vacía")
    try:
        return Judgment.model_validate_json(raw).verdict
    except ValidationError:
        raise InvalidJudgment("respuesta fuera del esquema") from None


def build_request(claim: Claim, settings: Settings, protector: DataProtector) -> LLMRequest:
    payload = {
        "DATOS_NO_CONFIABLES": {
            "afirmacion": protector.anonymize_for_external(claim.text).text,
            "evidencias_citadas": [
                protector.anonymize_for_external(item).text for item in claim.evidence
            ],
            "procedencia_evidencias": [
                item.as_payload(number)
                for number, item in enumerate(claim.evidence_provenance, start=1)
            ]
            if claim.provenance_available
            else [],
        }
    }
    return LLMRequest(
        model=settings.eval_judge_model,
        reasoning_effort=JUDGE_REASONING_EFFORT,
        instructions=judge_prompt().text,
        items=[message_item("user", json.dumps(payload, ensure_ascii=False))],
        tools=[],
        tool_choice="none",
        output_schema=OutputSchema(name="judgment", schema=strict_json_schema(Judgment)),
        max_output_tokens=JUDGE_MAX_OUTPUT_TOKENS,
        timeout_seconds=JUDGE_TIMEOUT_SECONDS,
    )


def judge_claim(
    provider: LLMProvider,
    claim: Claim,
    settings: Settings,
    protector: DataProtector | None = None,
) -> JudgeResult:
    request = build_request(claim, settings, protector or DataProtector())
    try:
        response = provider.generate(request)
    except LLMProviderError as error:
        return _result(claim, "failed", error_code=error.code)
    try:
        verdict: Verdict | None = parse_judgment(response.output_text)
        status, code = "judged", None
    except InvalidJudgment:
        verdict, status, code = None, "invalid_response", "invalid_judgment"
    return _result(
        claim,
        status,
        verdict=verdict,
        error_code=code,
        model_returned=response.model_returned,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )


def _result(
    claim: Claim,
    status: str,
    *,
    verdict: Verdict | None = None,
    error_code: str | None = None,
    model_returned: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> JudgeResult:
    return JudgeResult(
        claim_id=claim.claim_id,
        case_id=claim.case_id,
        agent=claim.agent,
        situation=claim.situation,
        status=status,
        verdict=verdict,
        error_code=error_code,
        model_returned=model_returned,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        provenance_available=claim.provenance_available,
    )


def summarize(results: Sequence[JudgeResult]) -> dict[str, Any]:
    statuses = Counter(r.status for r in results)
    strata: dict[str, Counter[str]] = defaultdict(Counter)
    for r in results:
        stratum = strata[f"{r.agent}|{r.situation}"]
        stratum["claims"] += 1
        stratum["judged"] += r.status == "judged"
        stratum["supported"] += r.verdict == "supported"
    return {
        "claims_total": len(results),
        "judged_claims": statuses["judged"],
        "supported": sum(1 for r in results if r.verdict == "supported"),
        "claims_without_provenance": sum(1 for r in results if not r.provenance_available),
        "judge_failures": statuses["failed"],
        "invalid_responses": statuses["invalid_response"],
        "failure_codes": dict(Counter(r.error_code for r in results if r.status == "failed")),
        "by_stratum": {k: dict(v) for k, v in sorted(strata.items())},
        "models_returned": sorted({r.model_returned for r in results if r.model_returned}),
        "tokens": {
            "input": sum(r.input_tokens for r in results),
            "output": sum(r.output_tokens for r in results),
        },
        "claims": [
            {
                "claim_id": r.claim_id,
                "case_id": r.case_id,
                "agent": r.agent,
                "situation": r.situation,
                "status": r.status,
                "verdict": r.verdict,
            }
            for r in results
        ],
        "human_review": None,
    }


# --- Afirmaciones desde la BD aislada --------------------------------------------------------


def _ticket_text(world: ScenarioWorld, ticket_id: int) -> str:
    with world.engine.connect() as connection:
        row = connection.execute(
            text("SELECT short_description, description FROM tickets WHERE id = :t"),
            {"t": ticket_id},
        ).one_or_none()
    return "" if row is None else f"{row.short_description}\n{row.description}"


def _source_validation_status(
    world: ScenarioWorld, resolution_id: int, version_no: int
) -> str | None:
    with world.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT source_validation_status FROM ticket_resolution_versions "
                "WHERE resolution_id = :r AND version_no = :v"
            ),
            {"r": resolution_id, "v": version_no},
        ).one_or_none()
    return None if row is None else row.source_validation_status


def collect_claims(world: ScenarioWorld, observation: CaseObservation) -> list[Claim]:
    """Causas y pasos mostrados de un análisis, con el texto de las evidencias que citan.

    Evidencia de una cita a resolución: la versión citada (solución, diagnóstico, pasos y
    referencias). Evidencia de una cita a ticket: su título y descripción almacenados.
    """
    if observation.analysis_id is None:
        return []
    view = world.deps.analysis_query_service.get_detail(observation.analysis_id)
    result = view.investigation.result or {}
    sources = {
        (s.resolution_id, s.version_no): s
        for s in view.sources
        if s.source_kind == "resolution" and s.version is not None
    }
    claims: list[Claim] = []
    for element, key in (("cause", "possible_causes"), ("step", "steps")):
        for index, entry in enumerate(result.get(key) or []):
            evidence: list[str] = []
            provenance: list[EvidenceProvenance] = []
            for citation in entry.get("citations") or []:
                if citation.get("kind") == "resolution":
                    source = sources.get(
                        (citation.get("resolution_id"), citation.get("version_no"))
                    )
                    v = None if source is None else source.version
                    if source is not None and v is not None:
                        provenance.append(
                            EvidenceProvenance(
                                kind="resolution",
                                origin=source.origin,
                                provenance=source.provenance,
                                validation_status=source.validation_status,
                                source_validation_status=_source_validation_status(
                                    world,
                                    int(source.resolution_id or 0),
                                    int(source.version_no or 0),
                                ),
                            )
                        )
                        evidence.append(
                            "\n".join(
                                part
                                for part in (
                                    v.solution_text,
                                    v.diagnosis,
                                    v.steps_text,
                                    v.references_text,
                                )
                                if part
                            )
                        )
                else:
                    provenance.append(EvidenceProvenance(kind="ticket"))
                    evidence.append(_ticket_text(world, int(citation.get("ticket_id") or 0)))
            claims.append(
                Claim(
                    claim_id=f"{observation.analysis_id}:{element}:{index}",
                    case_id=observation.case_id,
                    analysis_id=observation.analysis_id,
                    agent=AGENT,
                    element=element,
                    index=index,
                    situation=observation.evidence_situation or "none",
                    text=str(entry.get("description") or ""),
                    evidence=tuple(e for e in evidence if e),
                    evidence_provenance=tuple(
                        p for p, e in zip(provenance, evidence, strict=True) if e
                    ),
                )
            )
    return claims


def judge_all(
    provider: LLMProvider, claims: Iterable[Claim], settings: Settings
) -> list[JudgeResult]:
    protector = DataProtector()
    return [judge_claim(provider, claim, settings, protector) for claim in claims]


def claims_index(results: Sequence[JudgeResult]) -> Mapping[str, Verdict | None]:
    return {r.claim_id: r.verdict for r in results}
