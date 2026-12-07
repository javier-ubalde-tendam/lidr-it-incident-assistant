"""`AnalysisQueryService`: lectura de análisis y trazas (T028; api-rest.md §5; FR-010, FR-042).

Solo lectura, sin LLM ni proveedores: proyecta lo que ya persistió el orquestador. El detalle
incluye las fuentes entregadas; para cada resolución citada devuelve el texto de **esa versión
concreta** (`ResolutionService.get_resolution_version`), vigente o histórica, junto con su
procedencia y origen. La traza expone configuración, etapas, intentos y herramientas sin textos
libres, prompts ni respuestas del proveedor (FR-029): cada elemento JSON se filtra por claves fijas.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, get_args

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.agents.spec import STAGE_REASONS
from incident_assistant.approvals.views import DecisionView, decision_for_analysis
from incident_assistant.db.models import AgentRun, Analysis, AnalysisSource, Ticket, ToolCall, User
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.llm.base import ReasoningEffort
from incident_assistant.resolutions.service import ResolutionService
from incident_assistant.resolutions.views import ResolutionOrigin, resolution_origin
from incident_assistant.tickets.versions import changed_parts
from incident_assistant.tickets.views import UserRef
from incident_assistant.tools.contracts import KNOWN_TOOLS, UNKNOWN_TOOL
from incident_assistant.tools.executor import ERROR_CODES, ToolOutcome

AGENT_ORDER = ("triage", "investigator")
LLM_CALL_KEYS = (
    "seq",
    "attempt",
    "model_returned",
    "status",
    "latency_ms",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "error_code",
)
CONTEXT_KEYS = ("section", "chars", "items", "truncated")
ARGUMENT_KEYS = ("query_source", "top_k", "ticket_id", "history_limit", "limit")
VALIDATION_KEYS = ("invalid_citations", "out_of_catalog")


class AnalysisNotFound(LookupError):
    def __init__(self, analysis_id: int) -> None:
        super().__init__(f"Análisis {analysis_id} inexistente")
        self.analysis_id = analysis_id


@dataclass(frozen=True)
class AnalysisSummaryView:
    id: int
    ticket_id: int
    status: str
    status_reason: str | None
    requested_by: UserRef | None
    requested_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    has_valid_team_proposal: bool
    ticket_changed_since_analysis: bool
    changed_parts: list[str]


@dataclass(frozen=True)
class TriageStageView:
    status: str
    reason: str | None
    result: dict[str, Any] | None
    has_valid_team_proposal: bool


@dataclass(frozen=True)
class InvestigationStageView:
    status: str
    reason: str | None
    result: dict[str, Any] | None
    evidence_situation: str | None
    evidence_level: str | None


@dataclass(frozen=True)
class ResolutionVersionText:
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    created_at: datetime


@dataclass(frozen=True)
class SourceView:
    source_kind: str
    ticket_id: int
    source_key: str
    cited: bool
    delivered_to: list[str]
    # Antecedentes
    similarity: float | None = None
    matched_unit_type: str | None = None
    excerpt: str | None = None
    relevance: str | None = None
    # Resoluciones
    resolution_id: int | None = None
    version_no: int | None = None
    provenance: str | None = None
    validation_status: str | None = None
    origin: ResolutionOrigin | None = None
    is_current_version: bool | None = None
    version: ResolutionVersionText | None = None


@dataclass(frozen=True)
class UsageView:
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal | None


@dataclass(frozen=True)
class AnalysisDetailView:
    summary: AnalysisSummaryView
    triage: TriageStageView
    investigation: InvestigationStageView
    sources: list[SourceView]
    usage: UsageView
    decision: DecisionView | None = None


@dataclass(frozen=True)
class TraceStageView:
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
    estimated_cost_usd: Decimal | None


@dataclass(frozen=True)
class TraceConfigView:
    agents: dict[str, dict[str, Any]]
    prompt_versions: dict[str, str | None]
    embedding_model: str | None
    app_version: str | None


@dataclass(frozen=True)
class AnalysisTraceView:
    analysis_id: int
    status: str
    config: TraceConfigView
    stages: list[TraceStageView] = field(default_factory=list)


SAFE_CODE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}(@[0-9]{1,5})?$")

# Conjuntos autorizados por campo (FR-029): un código corto sin espacios no basta, porque un
# secreto ficticio o real podría tener esa forma. Los identificadores abiertos de configuración
# (modelos, versiones de prompt) no son enumerables y solo exigen la forma de código.
_LLM_ERROR_CODES = frozenset(
    {
        "llm_unavailable",
        "llm_rejected",
        "llm_not_configured",
        "llm_timeout",
        "llm_connection_error",
        "llm_quota_exceeded",
        "llm_rate_limited",
        "llm_server_error",
        "llm_auth_error",
        "llm_bad_request",
        "llm_refusal",
        "llm_response_failed",
        "llm_invalid_response",
    }
)
_EMBEDDING_ERROR_CODES = frozenset(
    {
        "embedding_provider_unavailable",
        "embedding_provider_rejected",
        "embedding_provider_not_configured",
        "embedding_invalid_response",
    }
)
AUTHORIZED_CODES: dict[str, frozenset[str]] = {
    "reason": STAGE_REASONS,
    "error_code": ERROR_CODES | _LLM_ERROR_CODES | _EMBEDDING_ERROR_CODES,
    "outcome": frozenset(get_args(ToolOutcome)),
    "result_status": frozenset(
        {"found", "results", "no_results", "no_resolutions", "not_found", "unavailable"}
    ),
    "tool_name": KNOWN_TOOLS | {UNKNOWN_TOOL},
    "status": frozenset({"ok", "error", "completed", "limit_reached", "failed"}),
    "reasoning_effort": frozenset(get_args(ReasoningEffort)),
    "section": frozenset(
        {"instrucciones", "herramientas_y_limites", "ticket", "catalogo", "triage"}
    ),
    "query_source": frozenset({"analyzed_ticket", "text"}),
}
CODE_SHAPED_FIELDS = frozenset(
    {
        "model",
        "model_requested",
        "model_returned",
        "embedding_model",
        "prompt_version",
        "app_version",
    }
)
NUMERIC_FIELDS = frozenset(
    {
        "top_k",
        "ticket_id",
        "history_limit",
        "limit",
        "truncated",
        "seq",
        "attempt",
        "chars",
        "items",
        "latency_ms",
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "invalid_citations",
        "out_of_catalog",
    }
)


def safe_value(value: Any) -> Any:
    """Valor genérico: números, booleanos o un código corto sin espacios.

    Solo para identificadores abiertos; los campos con catálogo cerrado usan `trace_value`.
    """
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str) and SAFE_CODE.match(value):
        return value
    return None


def trace_value(field_name: str, value: Any) -> Any:
    """Valor de traza publicable según el campo: catálogo cerrado, código o número.

    Un campo desconocido o un valor fuera de su conjunto autorizado se sustituye por `None`: la
    traza no depende de que el valor almacenado fuese inocuo (FR-029, SC-010).
    """
    if value is None:
        return None
    if field_name in NUMERIC_FIELDS:
        return value if isinstance(value, bool | int | float) else None
    if not isinstance(value, str):
        return None
    allowed = AUTHORIZED_CODES.get(field_name)
    if allowed is not None:
        return value if value in allowed else None
    if field_name in CODE_SHAPED_FIELDS and SAFE_CODE.match(value):
        return value
    return None


def _only(source: dict[str, Any] | None, keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: trace_value(key, (source or {}).get(key)) for key in keys}


class AnalysisQueryService:
    def __init__(
        self, session_factory: sessionmaker[Session], resolutions: ResolutionService
    ) -> None:
        self._session_factory = session_factory
        self._resolutions = resolutions

    # --- Consultas ------------------------------------------------------------------------------

    def ensure_ticket(self, ticket_id: int) -> None:
        with self._session_factory() as session:
            if session.get(Ticket, ticket_id) is None:
                raise TicketNotFound(ticket_id)

    def latest_analysis_id(self, ticket_id: int) -> int | None:
        with self._session_factory() as session:
            return session.execute(
                select(Analysis.id)
                .where(Analysis.ticket_id == ticket_id)
                .order_by(Analysis.requested_at.desc(), Analysis.id.desc())
                .limit(1)
            ).scalar_one_or_none()

    def list_for_ticket(self, ticket_id: int, *, latest: bool = False) -> list[AnalysisSummaryView]:
        statement = (
            select(Analysis)
            .where(Analysis.ticket_id == ticket_id)
            .order_by(Analysis.requested_at.desc(), Analysis.id.desc())
        )
        if latest:
            statement = statement.limit(1)
        with self._session_factory() as session:
            if session.get(Ticket, ticket_id) is None:
                raise TicketNotFound(ticket_id)
            rows = list(session.execute(statement).scalars())
            users = self._users(session, {row.requested_by_user_id for row in rows})
            return [self._summary(session, row, users) for row in rows]

    def get_detail(self, analysis_id: int) -> AnalysisDetailView:
        with self._session_factory() as session:
            analysis = session.get(Analysis, analysis_id)
            if analysis is None:
                raise AnalysisNotFound(analysis_id)
            users = self._users(session, {analysis.requested_by_user_id})
            summary = self._summary(session, analysis, users)
            rows = list(
                session.execute(
                    select(AnalysisSource)
                    .where(AnalysisSource.analysis_id == analysis_id)
                    .order_by(AnalysisSource.id)
                ).scalars()
            )
            keys = self._source_keys(session, {row.ticket_id for row in rows})
            result = analysis.investigation_result or {}
            triage = TriageStageView(
                status=analysis.triage_status,
                reason=analysis.triage_reason,
                result=analysis.triage_result,
                has_valid_team_proposal=analysis.has_valid_team_proposal,
            )
            investigation = InvestigationStageView(
                status=analysis.investigation_status,
                reason=analysis.investigation_reason,
                result=analysis.investigation_result,
                evidence_situation=analysis.evidence_situation,
                evidence_level=result.get("evidence_level"),
            )
            usage = UsageView(
                analysis.input_tokens, analysis.output_tokens, analysis.estimated_cost_usd
            )
            decision = decision_for_analysis(session, analysis_id)
        sources = self._sources(rows, keys)
        return AnalysisDetailView(summary, triage, investigation, sources, usage, decision)

    def get_trace(self, analysis_id: int) -> AnalysisTraceView:
        with self._session_factory() as session:
            analysis = session.get(Analysis, analysis_id)
            if analysis is None:
                raise AnalysisNotFound(analysis_id)
            runs = list(
                session.execute(select(AgentRun).where(AgentRun.analysis_id == analysis_id))
                .scalars()
                .all()
            )
            calls: dict[int, list[ToolCall]] = {}
            for call in session.execute(
                select(ToolCall)
                .where(ToolCall.agent_run_id.in_([run.id for run in runs]))
                .order_by(ToolCall.agent_run_id, ToolCall.seq)
            ).scalars():
                calls.setdefault(call.agent_run_id, []).append(call)
            runs.sort(key=lambda run: AGENT_ORDER.index(run.agent))
            stages = [self._stage(run, calls.get(run.id, [])) for run in runs]
            return AnalysisTraceView(
                analysis_id=analysis.id,
                status=analysis.status,
                config=self._config(analysis.config_snapshot),
                stages=stages,
            )

    # --- Proyecciones ---------------------------------------------------------------------------

    @staticmethod
    def _users(session: Session, user_ids: set[int]) -> dict[int, UserRef]:
        if not user_ids:
            return {}
        rows = session.execute(
            select(User.id, User.display_name).where(User.id.in_(user_ids))
        ).all()
        return {row.id: UserRef(row.id, row.display_name) for row in rows}

    @staticmethod
    def _source_keys(session: Session, ticket_ids: set[int]) -> dict[int, str]:
        if not ticket_ids:
            return {}
        rows = session.execute(
            select(Ticket.id, Ticket.source_system, Ticket.external_id).where(
                Ticket.id.in_(ticket_ids)
            )
        ).all()
        return {row.id: f"{row.source_system}:{row.external_id}" for row in rows}

    @staticmethod
    def _summary(
        session: Session, analysis: Analysis, users: dict[int, UserRef]
    ) -> AnalysisSummaryView:
        parts = changed_parts(
            session, analysis.ticket_id, analysis.ticket_fingerprint, analysis.history_fingerprint
        )
        return AnalysisSummaryView(
            id=analysis.id,
            ticket_id=analysis.ticket_id,
            status=analysis.status,
            status_reason=analysis.status_reason,
            requested_by=users.get(analysis.requested_by_user_id),
            requested_at=analysis.requested_at,
            finished_at=analysis.finished_at,
            duration_ms=analysis.duration_ms,
            triage_status=analysis.triage_status,
            investigation_status=analysis.investigation_status,
            evidence_situation=analysis.evidence_situation,
            has_valid_team_proposal=analysis.has_valid_team_proposal,
            ticket_changed_since_analysis=bool(parts),
            changed_parts=parts,
        )

    def _sources(self, rows: list[AnalysisSource], keys: dict[int, str]) -> list[SourceView]:
        precedents = sorted(
            (row for row in rows if row.source_kind == "precedent"),
            key=lambda row: (-(row.similarity or 0), row.id),
        )
        resolutions = [row for row in rows if row.source_kind == "resolution"]
        views = [self._precedent(row, keys) for row in precedents]
        views.extend(self._resolution(row, keys) for row in resolutions)
        return views

    @staticmethod
    def _precedent(row: AnalysisSource, keys: dict[int, str]) -> SourceView:
        return SourceView(
            source_kind="precedent",
            ticket_id=row.ticket_id,
            source_key=keys.get(row.ticket_id, ""),
            cited=row.cited,
            delivered_to=list(row.delivered_to),
            similarity=None if row.similarity is None else float(row.similarity),
            matched_unit_type=row.matched_unit_type,
            excerpt=row.excerpt,
            relevance=row.relevance,
        )

    def _resolution(self, row: AnalysisSource, keys: dict[int, str]) -> SourceView:
        assert row.resolution_id is not None and row.version_no is not None
        version = self._resolutions.get_resolution_version(row.resolution_id, row.version_no)
        provenance = row.provenance or "imported"
        origin = resolution_origin(
            provenance, None if version is None else version.source_validation_status
        )
        return SourceView(
            source_kind="resolution",
            ticket_id=row.ticket_id,
            source_key=keys.get(row.ticket_id, ""),
            cited=row.cited,
            delivered_to=list(row.delivered_to),
            resolution_id=row.resolution_id,
            version_no=row.version_no,
            provenance=provenance,
            validation_status=row.validation_status,
            origin=origin,
            is_current_version=None if version is None else version.is_current,
            version=None
            if version is None
            else ResolutionVersionText(
                solution_text=version.solution_text,
                diagnosis=version.diagnosis,
                steps_text=version.steps_text,
                references_text=version.references_text,
                created_at=version.created_at,
            ),
        )

    @staticmethod
    def _config(snapshot: dict[str, Any]) -> TraceConfigView:
        agents: dict[str, dict[str, Any]] = {}
        prompt_versions: dict[str, str | None] = {}
        for agent in AGENT_ORDER:
            entry = snapshot.get(agent) or {}
            agents[agent] = {
                "model": trace_value("model", entry.get("model")),
                "reasoning_effort": trace_value("reasoning_effort", entry.get("reasoning_effort")),
                "limits": entry.get("limits") or {},
            }
            prompt_versions[agent] = trace_value("prompt_version", entry.get("prompt_version"))
        return TraceConfigView(
            agents=agents,
            prompt_versions=prompt_versions,
            embedding_model=trace_value("embedding_model", snapshot.get("embedding_model")),
            app_version=trace_value("app_version", snapshot.get("app_version")),
        )

    @staticmethod
    def _stage(run: AgentRun, calls: list[ToolCall]) -> TraceStageView:
        return TraceStageView(
            agent=run.agent,
            status=run.status,
            reason=trace_value("reason", run.reason),
            duration_ms=run.duration_ms,
            iterations=run.iterations,
            repair_attempts=run.repair_attempts,
            model_requested=trace_value("model_requested", run.model_requested) or "",
            model_returned=trace_value("model_returned", run.model_returned),
            reasoning_effort=trace_value("reasoning_effort", run.reasoning_effort) or "",
            context_composition=[_only(item, CONTEXT_KEYS) for item in run.context_composition],
            llm_calls=[_only(item, LLM_CALL_KEYS) for item in run.llm_calls],
            tool_calls=[
                {
                    "seq": call.seq,
                    "tool_name": trace_value("tool_name", call.tool_name),
                    "outcome": trace_value("outcome", call.outcome),
                    "result_status": trace_value("result_status", call.result_status),
                    "arguments": {
                        key: trace_value(key, value)
                        for key, value in (call.arguments or {}).items()
                        if key in ARGUMENT_KEYS
                    },
                    "result_count": call.result_count,
                    "cache_hit": call.cache_hit,
                    "embedding_requests": call.embedding_requests,
                    "duration_ms": call.duration_ms,
                    "error_code": trace_value("error_code", call.error_code),
                }
                for call in calls
            ],
            validation_summary=(
                None
                if run.validation_summary is None
                else _only(run.validation_summary, VALIDATION_KEYS)
            ),
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            estimated_cost_usd=run.estimated_cost_usd,
        )
