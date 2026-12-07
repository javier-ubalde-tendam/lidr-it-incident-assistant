"""Esquemas de análisis y trazas (contracts/api-rest.md §5).

`result` del Triage y del Investigador son los resultados **validados** que persistió el
orquestador (JSON ya estructurado); se publican tal cual. Los textos de las versiones citadas son
resultados de IA para la UI (FR-040). `origin` y `changed_parts` son campos aditivos del contrato:
identifican las resoluciones sintéticas y qué parte del ticket cambió.
"""

from typing import Any, Literal

from incident_assistant.api.schemas.common import ApiModel, UserRefOut, UtcDatetime
from incident_assistant.api.schemas.decisions import DecisionOut


class AnalysisSummaryOut(ApiModel):
    id: int
    ticket_id: int
    status: str
    status_reason: str | None
    requested_by: UserRefOut | None
    requested_at: UtcDatetime
    finished_at: UtcDatetime | None
    duration_ms: int | None
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    has_valid_team_proposal: bool
    ticket_changed_since_analysis: bool
    changed_parts: list[str]


class TriageOut(ApiModel):
    status: str
    reason: str | None
    result: dict[str, Any] | None
    has_valid_team_proposal: bool


class InvestigationOut(ApiModel):
    status: str
    reason: str | None
    result: dict[str, Any] | None
    evidence_situation: str | None
    evidence_level: str | None


class ResolutionVersionOut(ApiModel):
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    created_at: UtcDatetime


class SourceOut(ApiModel):
    source_kind: Literal["precedent", "resolution"]
    ticket_id: int
    source_key: str
    cited: bool
    delivered_to: list[str]
    similarity: float | None = None
    matched_unit_type: str | None = None
    excerpt: str | None = None
    relevance: str | None = None
    resolution_id: int | None = None
    version_no: int | None = None
    provenance: str | None = None
    validation_status: str | None = None
    origin: Literal["technician_confirmed", "imported", "synthetic_unreviewed"] | None = None
    is_current_version: bool | None = None
    version: ResolutionVersionOut | None = None


class UsageOut(ApiModel):
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


class AnalysisDetailOut(ApiModel):
    id: int
    ticket_id: int
    status: str
    status_reason: str | None
    requested_by: UserRefOut | None
    requested_at: UtcDatetime
    finished_at: UtcDatetime | None
    duration_ms: int | None
    ticket_changed_since_analysis: bool
    changed_parts: list[str]
    triage: TriageOut
    investigation: InvestigationOut
    sources: list[SourceOut]
    decision: DecisionOut | None = None
    usage: UsageOut


class TraceStageOut(ApiModel):
    agent: str
    status: str
    reason: str | None
    duration_ms: int | None
    iterations: int
    repair_attempts: int
    model_requested: str
    model_returned: str | None
    reasoning_effort: str
    context_composition: list[dict[str, Any]]
    llm_calls: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    validation_summary: dict[str, Any] | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


class TraceConfigOut(ApiModel):
    agents: dict[str, dict[str, Any]]
    prompt_versions: dict[str, str | None]
    embedding_model: str | None
    app_version: str | None


class AnalysisTraceOut(ApiModel):
    analysis_id: int
    status: str
    config: TraceConfigOut
    stages: list[TraceStageOut]
