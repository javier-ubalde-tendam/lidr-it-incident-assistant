"""Almacén de análisis en memoria con la semántica de guarda del repositorio real (T026).

Implementa `AnalysisStore` y `AuditStore` solo para pruebas **unitarias** del orquestador y de la
regresión dorada (sin red ni base de datos): una ejecución solo escribe mientras sea la propietaria
(`execution_token` igual y análisis `running`), un solo análisis `running` por ticket y los fallos
inyectables. La persistencia real se prueba con PostgreSQL en `tests/integration`.
"""

import json
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.orchestration.audit import StaleExecution, ToolCallTrace
from incident_assistant.orchestration.evidence_registry import PrecedentSource, ResolutionSource
from incident_assistant.orchestration.repository import (
    AnalysisFinal,
    AnalysisHandle,
    AnalysisInProgress,
    SourceOutcome,
    StageRecord,
    StageStart,
)

FINGERPRINT = "f" * 64
HISTORY_FINGERPRINT = "h" * 64


@dataclass
class MemoryStage:
    start: StageStart
    record: StageRecord | None = None


@dataclass
class MemoryAnalysis:
    analysis_id: int
    ticket_id: int
    requested_by_user_id: int
    token: uuid.UUID
    config_snapshot: dict[str, Any]
    ticket_fingerprint: str
    history_fingerprint: str
    status: str = "running"
    status_reason: str | None = None
    triage_status: str = "pending"
    triage_reason: str | None = None
    triage_result: dict[str, Any] | None = None
    has_valid_team_proposal: bool = False
    investigation_status: str = "pending"
    investigation_reason: str | None = None
    investigation_result: dict[str, Any] | None = None
    evidence_situation: str | None = None
    catalog_sha256: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: Decimal | None = None
    duration_ms: int | None = None
    stages: dict[str, MemoryStage] = field(default_factory=dict)
    tool_calls: list[tuple[str, ToolCallTrace]] = field(default_factory=list)
    precedent_sources: dict[int, PrecedentSource] = field(default_factory=dict)
    resolution_sources: dict[int, ResolutionSource] = field(default_factory=dict)
    outcome: SourceOutcome | None = None


class MemoryAnalysisStore:
    def __init__(self) -> None:
        self.analyses: dict[int, MemoryAnalysis] = {}
        self.events: list[str] = []
        self.failures: dict[str, Exception] = {}
        self.missing_tickets: set[int] = set()
        self._next_id = 1

    # --- Inyección de fallos y de concurrencia -----------------------------------------------

    def fail_on(self, operation: str, error: Exception) -> None:
        """La siguiente llamada a `operation` lanza `error` (y no escribe)."""
        self.failures[operation] = error

    def interrupt(self, analysis_id: int) -> None:
        """Simula la recuperación de un análisis caducado: deja de ser propietaria la ejecución."""
        analysis = self.analyses[analysis_id]
        analysis.status, analysis.status_reason = "failed", "interrupted"

    def _enter(self, operation: str) -> None:
        self.events.append(operation)
        error = self.failures.pop(operation, None)
        if error is not None:
            raise error

    def _owned(self, handle: AnalysisHandle) -> MemoryAnalysis:
        analysis = self.analyses[handle.analysis_id]
        if analysis.token != handle.execution_token or analysis.status != "running":
            raise StaleExecution
        return analysis

    # --- AnalysisStore ---------------------------------------------------------------------------

    def create_analysis(
        self,
        ticket_id: int,
        requested_by_user_id: int,
        *,
        requested_at: datetime,
        config_snapshot: dict[str, Any],
    ) -> AnalysisHandle:
        self._enter("create_analysis")
        if ticket_id in self.missing_tickets:
            raise TicketNotFound(ticket_id)
        for analysis in self.analyses.values():
            if analysis.ticket_id == ticket_id and analysis.status == "running":
                raise AnalysisInProgress(analysis.analysis_id)
        token = uuid.uuid4()
        analysis = MemoryAnalysis(
            self._next_id,
            ticket_id,
            requested_by_user_id,
            token,
            config_snapshot,
            FINGERPRINT,
            HISTORY_FINGERPRINT,
        )
        self.analyses[analysis.analysis_id] = analysis
        self._next_id += 1
        return AnalysisHandle(
            analysis.analysis_id, token, requested_at, FINGERPRINT, HISTORY_FINGERPRINT
        )

    def start_stage(self, handle: AnalysisHandle, start: StageStart) -> None:
        self._enter(f"start_stage:{start.agent}")
        analysis = self._owned(handle)
        analysis.stages[start.agent] = MemoryStage(start)
        _set(analysis, start.agent, "running", None)
        if start.catalog_sha256 is not None:
            analysis.catalog_sha256 = start.catalog_sha256

    def finish_stage(self, handle: AnalysisHandle, record: StageRecord) -> None:
        self._enter(f"finish_stage:{record.agent}")
        analysis = self._owned(handle)
        analysis.stages[record.agent].record = record
        _set(analysis, record.agent, record.status, record.reason)
        if record.agent == "triage":
            analysis.triage_result = record.result
            analysis.has_valid_team_proposal = record.has_valid_team_proposal
        else:
            analysis.investigation_result = record.result
            analysis.evidence_situation = record.evidence_situation

    def mark_stage(
        self, handle: AnalysisHandle, agent: str, status: str, reason: str | None
    ) -> None:
        self._enter(f"mark_stage:{agent}")
        _set(self._owned(handle), agent, status, reason)

    def finish_analysis(self, handle: AnalysisHandle, final: AnalysisFinal) -> None:
        self._enter("finish_analysis")
        analysis = self._owned(handle)
        analysis.status, analysis.status_reason = final.status, final.reason
        analysis.duration_ms = final.duration_ms
        analysis.input_tokens, analysis.output_tokens = final.input_tokens, final.output_tokens
        analysis.estimated_cost_usd = final.estimated_cost_usd
        for agent in (
            "triage",
            "investigator",
        ):  # ninguna etapa queda `running` en un análisis cerrado
            status = analysis.triage_status if agent == "triage" else analysis.investigation_status
            if status == "running":
                _set(analysis, agent, "failed", final.reason)

    def recover_interrupted(self, ticket_id: int | None = None) -> int:
        self._enter("recover_interrupted")
        return 0

    # --- AuditStore ------------------------------------------------------------------------------

    def record_tool_call(
        self, analysis_id: int, execution_token: uuid.UUID, agent: str, trace: ToolCallTrace
    ) -> None:
        self._enter("record_tool_call")
        analysis = self.analyses[analysis_id]
        if analysis.token != execution_token or analysis.status != "running":
            raise StaleExecution
        analysis.tool_calls.append((agent, trace))

    def record_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[PrecedentSource]
    ) -> None:
        self._enter("record_sources")
        analysis = self._owned_by(analysis_id, execution_token)
        for source in sources:
            analysis.precedent_sources[source.ticket_id] = source

    def record_resolution_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[ResolutionSource]
    ) -> None:
        self._enter("record_resolution_sources")
        analysis = self._owned_by(analysis_id, execution_token)
        for source in sources:
            analysis.resolution_sources[source.resolution_version_id] = source

    def apply_validation_outcome(
        self, analysis_id: int, execution_token: uuid.UUID, outcome: SourceOutcome
    ) -> None:
        self._enter("apply_validation_outcome")
        self._owned_by(analysis_id, execution_token).outcome = outcome

    def _owned_by(self, analysis_id: int, token: uuid.UUID) -> MemoryAnalysis:
        analysis = self.analyses[analysis_id]
        if analysis.token != token or analysis.status != "running":
            raise StaleExecution
        return analysis

    # --- Inspección ------------------------------------------------------------------------------

    def only(self) -> MemoryAnalysis:
        (analysis,) = self.analyses.values()
        return analysis

    def trace_dump(self) -> str:
        """Solo lo que es traza operativa (etapas y herramientas), sin resultados ni fuentes."""
        traces: list[dict[str, Any]] = []
        for analysis in self.analyses.values():
            for agent, stage in analysis.stages.items():
                record = asdict(stage.record) if stage.record is not None else {}
                record.pop("result", None)
                traces.append({"agent": agent, "start": asdict(stage.start), "record": record})
            traces.extend({"agent": a, "tool_call": asdict(t)} for a, t in analysis.tool_calls)
        return json.dumps(traces, ensure_ascii=False, default=str)

    def dump(self) -> str:
        """Todo lo persistido, serializado."""
        return json.dumps(
            [asdict(a) for a in self.analyses.values()], ensure_ascii=False, default=str
        )


def _set(analysis: MemoryAnalysis, agent: str, status: str, reason: str | None) -> None:
    if agent == "triage":
        analysis.triage_status, analysis.triage_reason = status, reason
    else:
        analysis.investigation_status, analysis.investigation_reason = status, reason
