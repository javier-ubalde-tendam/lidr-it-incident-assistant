"""`AnalysisOrchestrator`: workflow determinista Triage → Investigador (T026; R-05, FR-008–FR-012).

El flujo de etapas lo controla **Python**, no el modelo: cada etapa es un `AgentRunner` con su
`AgentSpec`, contexto y validador, bajo un único `Deadline` global.

1. Alta del análisis `running` con `execution_token`, versiones del ticket y del historial y
   configuración por agente (`AnalysisStore.create_analysis`); un solo `running` por ticket.
2. Triage: catálogo, contexto, etapa, validación y persistencia del resultado **validado** antes de
   investigar. Si el Triage falla o agota su presupuesto, el Investigador se ejecuta igualmente, sin
   resultado de Triage (un resultado inválido o no validado nunca se le entrega).
3. Investigador (`skipped` si el ticket no tiene texto útil tras la protección): fuentes entregadas,
   situación de evidencia y citas validadas.
4. Estado global (data-model §6.1), totales de tokens y coste, y cierre.

Persistencia progresiva en transacciones cortas (el almacén las abre y cierra en cada llamada:
ninguna
queda abierta durante una llamada al LLM o a embeddings). Si la ejecución deja de ser la propietaria
(`StaleExecution`: recuperada como `interrupted` o ya terminada) se aborta sin escribir ni llamar al
modelo y la excepción se propaga. Un fallo de base de datos cierra el análisis `failed` con
`database_error` conservando lo ya validado; un error inesperado, con `internal_error`.

Este módulo no conoce la base de datos ni escribe datos originales del ticket: solo usa los puertos
`AnalysisStore` y `AuditStore`. Los endpoints y la recuperación al arrancar son de T028.
"""

import logging
import re
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.agents.investigator import (
    build_investigator_spec,
    investigator_limits,
)
from incident_assistant.agents.prompts import load_prompt
from incident_assistant.agents.runner import AgentRunner
from incident_assistant.agents.spec import AgentName, AgentSpec, StageOutcome
from incident_assistant.agents.triage import (
    TRIAGE_PROMPT,
    TriageOutput,
    build_triage_spec,
    triage_limits,
)
from incident_assistant.config import Settings
from incident_assistant.db.session import StatementBudget, StatementBudgetExhausted
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.logging_setup import unexpected_error_fields
from incident_assistant.orchestration.audit import AuditSink, SourceOutcome, StaleExecution
from incident_assistant.orchestration.context import AgentContext, ContextService, TriageContext
from incident_assistant.orchestration.deadline import Clock, Deadline
from incident_assistant.orchestration.detail import AnalysisDetail, SourceDetail, StageDetail
from incident_assistant.orchestration.evidence_registry import (
    EvidenceRegistry,
    PrecedentSource,
    ResolutionSource,
)
from incident_assistant.orchestration.repository import (
    AnalysisFinal,
    AnalysisHandle,
    StageRecord,
    StageStart,
)
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.orchestration.validation import (
    InvestigationValidation,
    TriageValidation,
    ValidationService,
)
from incident_assistant.protection.protector import DataProtector
from incident_assistant.resolutions.views import resolution_origin
from incident_assistant.tickets.catalog import Catalog, without_sensitive_values
from incident_assistant.tickets.views import TicketSnapshot, UserRef

logger = logging.getLogger(__name__)

ANALYSIS_STARTED_EVENT = "analysis_started"
ANALYSIS_FINISHED_EVENT = "analysis_finished"
ANALYSIS_SUPERSEDED_EVENT = "analysis_superseded"
ANALYSIS_ABORTED_EVENT = "analysis_aborted"
TRIAGE: AgentName = "triage"
INVESTIGATOR: AgentName = "investigator"
# Marcadores de la protección de datos: un texto que solo los contiene no tiene contenido útil.
_MASK = re.compile(r"\[(?:EMAIL|PHONE|NATIONAL_ID|IBAN|CARD|SECRET:[^\]]*)\]")


class AnalysisStore(Protocol):
    """Persistencia del ciclo de vida del análisis (`AnalysisRepository`)."""

    def create_analysis(
        self,
        ticket_id: int,
        requested_by_user_id: int,
        *,
        requested_at: datetime,
        config_snapshot: dict[str, Any],
    ) -> AnalysisHandle: ...

    def start_stage(self, handle: AnalysisHandle, start: StageStart) -> None: ...

    def finish_stage(self, handle: AnalysisHandle, record: StageRecord) -> None: ...

    def mark_stage(
        self, handle: AnalysisHandle, agent: str, status: str, reason: str | None
    ) -> None: ...

    def finish_analysis(self, handle: AnalysisHandle, final: AnalysisFinal) -> None: ...

    def recover_interrupted(self, ticket_id: int | None = None) -> int: ...


class AuditStore(AuditSink, Protocol):
    """Trazas y fuentes (`AuditRepository`)."""

    def record_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[PrecedentSource]
    ) -> None: ...

    def record_resolution_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[ResolutionSource]
    ) -> None: ...

    def apply_validation_outcome(
        self, analysis_id: int, execution_token: uuid.UUID, outcome: SourceOutcome
    ) -> None: ...


class SnapshotReader(Protocol):
    def get_snapshot(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> TicketSnapshot: ...


class CatalogReader(Protocol):
    def current(self, *, statement_budget: StatementBudget | None = None) -> Catalog: ...


def has_useful_text(snapshot: TicketSnapshot, protector: DataProtector) -> bool:
    """¿Queda texto del ticket, tras la protección, que no sea solo marcadores o signos?"""
    for text in (snapshot.short_description, snapshot.description, snapshot.summary):
        if text and any(
            c.isalnum() for c in _MASK.sub(" ", protector.anonymize_for_external(text).text)
        ):
            return True
    return False


def build_config_snapshot(
    settings: Settings, *, app_version: str, embedding_model: str | None
) -> dict[str, Any]:
    """Configuración del análisis por agente y versiones relevantes (FR-045; `config_snapshot`)."""
    return {
        "triage": {
            "model": settings.triage_llm_model,
            "reasoning_effort": settings.triage_llm_reasoning_effort,
            "prompt_version": load_prompt(TRIAGE_PROMPT).prompt_version,
            "limits": asdict(triage_limits(settings)),
        },
        "investigator": {
            "model": settings.investigator_llm_model,
            "reasoning_effort": settings.investigator_llm_reasoning_effort,
            "prompt_version": build_investigator_spec(settings).prompt.prompt_version,
            "limits": asdict(investigator_limits(settings)),
        },
        "llm_timeout_seconds": settings.llm_timeout_seconds,
        "llm_max_attempts": settings.llm_max_attempts,
        "analysis_timeout_seconds": settings.analysis_timeout_seconds,
        "top_k": {
            "default": min(settings.search_default_top_k, settings.agent_search_max_top_k),
            "max": settings.agent_search_max_top_k,
        },
        "embedding_model": embedding_model,
        "app_version": app_version,
    }


@dataclass
class _Stage:
    status: str = "pending"
    reason: str | None = None
    outcome: StageOutcome | None = None
    result: dict[str, Any] | None = None
    output: BaseModel | None = None  # salida validada y saneada
    has_valid_team_proposal: bool = False
    evidence_situation: str | None = None

    def detail(self) -> StageDetail:
        outcome = self.outcome
        if outcome is None:
            return StageDetail(self.status, self.reason)
        return StageDetail(
            self.status,
            self.reason,
            outcome.iterations,
            outcome.tool_calls,
            outcome.repair_attempts,
            outcome.model_returned,
            outcome.input_tokens,
            outcome.output_tokens,
            outcome.estimated_cost_usd,
        )


@dataclass
class _Flow:
    """Estado mutable de una ejecución de análisis."""

    handle: AnalysisHandle
    run: AnalysisRun
    deadline: Deadline
    started: float
    snapshot: TicketSnapshot | None = None
    catalog_sha256: str | None = None
    triage: _Stage = field(default_factory=_Stage)
    investigation: _Stage = field(default_factory=_Stage)
    outcome: SourceOutcome | None = None

    def set_stage(self, agent: str, stage: _Stage) -> None:
        if agent == TRIAGE:
            self.triage = stage
        else:
            self.investigation = stage

    def stage(self, agent: str) -> _Stage:
        return self.triage if agent == TRIAGE else self.investigation


class AnalysisOrchestrator:
    def __init__(
        self,
        *,
        settings: Settings,
        store: AnalysisStore,
        audit: AuditStore,
        tickets: SnapshotReader,
        catalog: CatalogReader,
        context: ContextService,
        runner: AgentRunner,
        validation: ValidationService,
        protector: DataProtector,
        app_version: str,
        embedding_model: str | None,
        monotonic: Clock = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._store = store
        self._audit = audit
        self._tickets = tickets
        self._catalog = catalog
        self._context = context
        self._runner = runner
        self._validation = validation
        self._protector = protector
        self._monotonic = monotonic
        self._now = now
        self._config_snapshot = build_config_snapshot(
            settings, app_version=app_version, embedding_model=embedding_model
        )

    def recover_interrupted(self) -> int:
        """Cierra como `failed`/`interrupted` los análisis `running` caducados (arranque API)."""
        return self._store.recover_interrupted()

    # --- Análisis -----------------------------------------------------------------------------

    def analyze(self, ticket_id: int, requested_by: UserRef) -> AnalysisDetail:
        """Ejecuta el análisis completo y devuelve su detalle.

        Raises `TicketNotFound` (nada se crea), `AnalysisInProgress` (sin llamadas al modelo) y
        `StaleExecution` (la ejecución perdió la propiedad: se aborta sin escribir más).
        """
        started = self._monotonic()
        deadline = Deadline.start(self._settings.analysis_timeout_seconds, clock=self._monotonic)
        handle = self._store.create_analysis(
            ticket_id,
            requested_by.id,
            requested_at=self._now(),
            config_snapshot=self._config_snapshot,
        )
        run = AnalysisRun(
            analysis_id=handle.analysis_id,
            ticket_id=ticket_id,
            execution_token=handle.execution_token,
            registry=EvidenceRegistry(ticket_id),
            audit=self._audit,
        )
        flow = _Flow(handle, run, deadline, started)
        logger.info(
            ANALYSIS_STARTED_EVENT,
            extra={"analysis_id": handle.analysis_id, "ticket_id": ticket_id},
        )
        try:
            self._execute(flow)
            return self._finish(flow)
        except StaleExecution as stale:
            stale.analysis_id = handle.analysis_id
            logger.warning(ANALYSIS_SUPERSEDED_EVENT, extra={"analysis_id": handle.analysis_id})
            raise
        except TicketNotFound:
            return self._abort(flow, "ticket_not_found")
        except SQLAlchemyError, StatementBudgetExhausted:
            return self._abort(flow, "database_error")
        except Exception as error:
            logger.error(
                ANALYSIS_ABORTED_EVENT,
                extra={"analysis_id": handle.analysis_id, **unexpected_error_fields(error)},
            )
            self._abort_quietly(flow, "internal_error")
            raise

    def _execute(self, flow: _Flow) -> None:
        flow.snapshot = self._tickets.get_snapshot(
            flow.run.ticket_id, statement_budget=self._budget(flow.deadline)
        )
        self._triage(flow, flow.snapshot)
        self._investigate(flow, flow.snapshot)

    def _budget(self, deadline: Deadline) -> StatementBudget:
        return lambda: deadline.bound(self._settings.tool_db_timeout_seconds)

    # --- Triage -------------------------------------------------------------------------------

    def _triage(self, flow: _Flow, snapshot: TicketSnapshot) -> None:
        try:
            catalog = self._catalog.current(statement_budget=self._budget(flow.deadline))
        except StatementBudgetExhausted:
            self._not_started(flow, TRIAGE, "limit_reached", "analysis_timeout")
            return
        except SQLAlchemyError:
            self._not_started(flow, TRIAGE, "failed", "database_error")
            return
        spec = build_triage_spec(self._settings, catalog)
        context = self._context.build(TRIAGE, snapshot, catalog, None, spec)
        transmissible = without_sensitive_values(catalog, self._protector)
        flow.catalog_sha256 = transmissible.sha256
        stage_deadline = flow.deadline.stage(spec.limits.timeout_seconds)
        self._begin(flow, spec, context, catalog_sha256=transmissible.sha256)
        validator = self._validation.triage_validator(catalog, flow.run)
        started = self._monotonic()
        outcome = self._runner.run(spec, context, flow.run, stage_deadline, validator)
        stage = _Stage(outcome.status, outcome.reason, outcome)
        validation = outcome.validation
        if (
            outcome.status == "completed"
            and isinstance(validation, TriageValidation)
            and isinstance(validation.output, TriageOutput)
        ):
            stage.output = validation.output
            stage.result = validation.output.model_dump(mode="json")
            stage.has_valid_team_proposal = validation.has_valid_team_proposal
        self._persist_sources(flow)
        self._end(flow, TRIAGE, stage, started)

    # --- Investigador -------------------------------------------------------------------------

    def _investigate(self, flow: _Flow, snapshot: TicketSnapshot) -> None:
        if not has_useful_text(snapshot, self._protector):
            self._not_started(flow, INVESTIGATOR, "skipped", "insufficient_ticket_text")
            return
        spec = build_investigator_spec(self._settings)
        context = self._context.build(
            INVESTIGATOR, snapshot, None, self._triage_context(flow.triage), spec
        )
        stage_deadline = flow.deadline.stage(spec.limits.timeout_seconds)
        self._begin(flow, spec, context)
        validator = self._validation.investigator_validator(
            flow.run,
            max_repair_attempts=spec.limits.max_repair_attempts,
            statement_budget=self._budget(stage_deadline),
        )
        started = self._monotonic()
        outcome = self._runner.run(spec, context, flow.run, stage_deadline, validator)
        stage = _Stage(outcome.status, outcome.reason, outcome)
        validation = outcome.validation
        self._persist_sources(flow)
        if (
            outcome.status == "completed"
            and isinstance(validation, InvestigationValidation)
            and validation.output is not None
        ):
            flow.outcome = SourceOutcome(
                validation.relevance,
                validation.cited_ticket_ids,
                validation.cited_resolution_version_ids,
            )
            self._audit.apply_validation_outcome(
                flow.handle.analysis_id, flow.handle.execution_token, flow.outcome
            )
            stage.output = validation.output
            stage.result = validation.output.model_dump(mode="json")
            stage.evidence_situation = validation.evidence_situation
        self._end(flow, INVESTIGATOR, stage, started)

    @staticmethod
    def _triage_context(triage: _Stage) -> TriageContext | None:
        """Solo un Triage `completed` y validado llega al Investigador (resumen y categoría)."""
        output = triage.output
        if triage.status != "completed" or not isinstance(output, TriageOutput):
            return None
        return TriageContext(summary=output.summary, category=output.category.value)

    # --- Persistencia de etapas ------------------------------------------------------------------

    def _begin(
        self,
        flow: _Flow,
        spec: AgentSpec,
        context: AgentContext,
        *,
        catalog_sha256: str | None = None,
    ) -> None:
        self._store.start_stage(
            flow.handle,
            StageStart(
                agent=spec.name,
                model_requested=spec.model,
                reasoning_effort=spec.reasoning_effort,
                prompt_version=spec.prompt.prompt_version,
                limits=asdict(spec.limits),
                context_composition=[section.as_dict() for section in context.composition],
                started_at=self._now(),
                catalog_sha256=catalog_sha256,
            ),
        )
        flow.stage(spec.name).status = "running"

    def _end(self, flow: _Flow, agent: AgentName, stage: _Stage, started: float) -> None:
        outcome = stage.outcome
        assert outcome is not None
        validation = outcome.validation
        self._store.finish_stage(
            flow.handle,
            StageRecord(
                agent=agent,
                status=stage.status,
                reason=stage.reason,
                finished_at=self._now(),
                duration_ms=round((self._monotonic() - started) * 1000),
                iterations=outcome.iterations,
                tool_calls_count=outcome.tool_calls,
                repair_attempts=outcome.repair_attempts,
                model_returned=outcome.model_returned,
                llm_calls=[call.as_dict() for call in outcome.llm_calls],
                validation_summary=dict(validation.summary) if validation is not None else None,
                input_tokens=outcome.input_tokens,
                output_tokens=outcome.output_tokens,
                estimated_cost_usd=outcome.estimated_cost_usd,
                result=stage.result,
                has_valid_team_proposal=stage.has_valid_team_proposal,
                evidence_situation=stage.evidence_situation,
            ),
        )
        # Solo tras persistirla la etapa pasa a su estado final en memoria.
        flow.set_stage(agent, stage)

    def _not_started(self, flow: _Flow, agent: AgentName, status: str, reason: str) -> None:
        """Etapa que no llegó a ejecutarse (`skipped`, o fallo previo al agente)."""
        self._store.mark_stage(flow.handle, agent, status, reason)
        flow.set_stage(agent, _Stage(status, reason))

    def _persist_sources(self, flow: _Flow) -> None:
        handle, registry = flow.handle, flow.run.registry
        precedents = registry.precedent_sources()
        if precedents:
            self._audit.record_sources(handle.analysis_id, handle.execution_token, precedents)
        resolutions = registry.resolution_sources()
        if resolutions:
            self._audit.record_resolution_sources(
                handle.analysis_id, handle.execution_token, resolutions
            )

    # --- Estado global y cierre -------------------------------------------------------------------

    def _finish(self, flow: _Flow) -> AnalysisDetail:
        stages = (flow.triage, flow.investigation)
        completed = sum(1 for stage in stages if stage.status == "completed")
        reasons = [s.reason for s in stages if s.status != "completed" and s.reason is not None]
        first_reason = reasons[0] if reasons else "stage_failed"
        if completed == len(stages):
            status, reason = "completed", None
        elif completed == 1:
            status, reason = "partially_completed", first_reason
        elif "analysis_timeout" in reasons:
            status, reason = "limit_reached", "analysis_timeout"
        else:
            status, reason = "failed", first_reason
        return self._close(flow, status, reason)

    def _abort(self, flow: _Flow, reason: str) -> AnalysisDetail:
        """Cierra el análisis `failed` conservando lo ya validado; las etapas en curso fallan."""
        for stage in (flow.triage, flow.investigation):
            if stage.status == "running":
                stage.status, stage.reason = "failed", reason
        logger.error(
            ANALYSIS_ABORTED_EVENT, extra={"analysis_id": flow.handle.analysis_id, "code": reason}
        )
        return self._close(flow, "failed", reason)

    def _abort_quietly(self, flow: _Flow, reason: str) -> None:
        try:
            self._abort(flow, reason)
        except Exception:  # el análisis queda `running` hasta su recuperación
            logger.error(ANALYSIS_ABORTED_EVENT, extra={"analysis_id": flow.handle.analysis_id})

    def _close(self, flow: _Flow, status: str, reason: str | None) -> AnalysisDetail:
        outcomes = [s.outcome for s in (flow.triage, flow.investigation) if s.outcome is not None]
        input_tokens = sum(o.input_tokens for o in outcomes)
        output_tokens = sum(o.output_tokens for o in outcomes)
        costs = [c for o in outcomes if (c := o.estimated_cost_usd) is not None]
        cost = sum(costs, Decimal(0)) if costs else None
        duration_ms = round((self._monotonic() - flow.started) * 1000)
        self._store.finish_analysis(
            flow.handle,
            AnalysisFinal(
                status=status,
                reason=reason,
                finished_at=self._now(),
                duration_ms=duration_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_usd=cost,
            ),
        )
        logger.info(
            ANALYSIS_FINISHED_EVENT,
            extra={
                "analysis_id": flow.handle.analysis_id,
                "status": status,
                "code": reason,
                "duration_ms": duration_ms,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            },
        )
        return self._detail(flow, status, reason, input_tokens, output_tokens, cost, duration_ms)

    def _detail(
        self,
        flow: _Flow,
        status: str,
        reason: str | None,
        input_tokens: int,
        output_tokens: int,
        cost: Decimal | None,
        duration_ms: int,
    ) -> AnalysisDetail:
        triage, investigation = flow.triage, flow.investigation
        return AnalysisDetail(
            analysis_id=flow.handle.analysis_id,
            ticket_id=flow.run.ticket_id,
            status=status,
            status_reason=reason,
            ticket_fingerprint=flow.handle.ticket_fingerprint,
            history_fingerprint=flow.handle.history_fingerprint,
            catalog_sha256=flow.catalog_sha256,
            triage=triage.detail(),
            triage_result=triage.result,
            has_valid_team_proposal=triage.has_valid_team_proposal,
            investigation=investigation.detail(),
            investigation_result=investigation.result,
            evidence_situation=investigation.evidence_situation,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=cost,
            duration_ms=duration_ms,
            sources=self._sources(flow),
        )

    @staticmethod
    def _sources(flow: _Flow) -> list[SourceDetail]:
        relevance = dict(flow.outcome.relevance) if flow.outcome is not None else {}
        cited_tickets = flow.outcome.cited_ticket_ids if flow.outcome is not None else frozenset()
        cited_versions = (
            flow.outcome.cited_resolution_version_ids if flow.outcome is not None else frozenset()
        )
        registry = flow.run.registry
        sources = [
            _precedent_detail(source, relevance.get(source.ticket_id), cited_tickets)
            for source in registry.precedent_sources()
        ]
        sources.extend(
            _resolution_detail(source, source.resolution_version_id in cited_versions)
            for source in registry.resolution_sources()
        )
        return sources


def _precedent_detail(
    source: PrecedentSource, relevance: str | None, cited: frozenset[int]
) -> SourceDetail:
    return SourceDetail(
        source_kind="precedent",
        ticket_id=source.ticket_id,
        delivered_to=source.delivered_to,
        delivered_truncated=source.delivered_truncated,
        cited=source.ticket_id in cited,
        relevance=relevance,
        similarity=source.similarity,
        matched_unit_type=source.matched_unit_type,
        excerpt=source.excerpt,
        historical_team=source.historical_team,
        historical_category=source.historical_category,
        historical_priority=source.historical_priority,
    )


def _resolution_detail(source: ResolutionSource, cited: bool) -> SourceDetail:
    return SourceDetail(
        source_kind="resolution",
        ticket_id=source.ticket_id,
        delivered_to=source.delivered_to,
        delivered_truncated=source.delivered_truncated,
        cited=cited,
        resolution_id=source.resolution_id,
        version_no=source.version_no,
        provenance=source.provenance,
        validation_status=source.validation_status,
        source_validation_status=source.source_validation_status,
        origin=resolution_origin(source.provenance, source.source_validation_status),
    )
