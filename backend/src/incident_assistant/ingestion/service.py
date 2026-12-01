"""`IngestionService`: lee → valida → planifica → aplica → indexa → informe (FR-003, FR-039).

Los errores de datos se reflejan en el informe (`status`, `fatal_error`, `issues`), no se propagan
como excepciones: `run` solo propaga errores de programación. No expone la importación como tool
de agente ni como endpoint (FR-005). El dry-run (FR-004) ejecuta las mismas etapas de lectura,
validación y planificación que la importación real, pero no aplica el plan, no registra ningún job,
no construye ni llama al proveedor de embeddings y solo emite lecturas.

La indexación (FR-031; P-05, P-10) se ejecuta tras aplicar el lote: sincroniza los tickets
creados o actualizados y completa las indexaciones pendientes de ejecuciones anteriores, aunque
sus tickets no estén en el lote. Un fallo del proveedor nunca revierte un ticket ya persistido: se
informa como incidencia de error (estado `completed_with_errors`, código de salida 3) y la unidad
queda pendiente.
"""

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.models import EmbeddingSyncOutcome
from incident_assistant.embeddings.service import CODE_NOT_CONFIGURED, EmbeddingService
from incident_assistant.ingestion.applier import ApplyAborted, ApplyResult, ImportApplier
from incident_assistant.ingestion.issues import (
    Entity,
    ImportIssue,
    StructuralError,
    error_issue,
    warning_issue,
)
from incident_assistant.ingestion.jobs import JobRecorder
from incident_assistant.ingestion.limits import ImportLimits
from incident_assistant.ingestion.planner import (
    ImportPlan,
    ImportPlanner,
    PlanCounts,
    StoredStateReader,
)
from incident_assistant.ingestion.readers import describe_inputs, select_reader
from incident_assistant.ingestion.readers.base import BatchInput, ReadRequest, RequestedFormat
from incident_assistant.ingestion.report import (
    EmbeddingUsage,
    ImportReport,
    IndexingCounts,
    ReportMode,
    build_report,
)
from incident_assistant.ingestion.validation import BatchValidator, EntityCounts, ValidatedBatch
from incident_assistant.protection.protector import DataProtector

logger = logging.getLogger(__name__)


class TicketEligibility(Protocol):
    """Recalcula y persiste la elegibilidad de un ticket almacenado."""

    def refresh_eligibility(self, ticket_id: int, policy: EligibilityPolicy) -> bool | None: ...


@dataclass(frozen=True)
class ImportRequest:
    """Petición de importación (contracts/service-interfaces.md §4)."""

    tickets_file: Path | None = None
    history_file: Path | None = None
    resolutions_file: Path | None = None
    file_format: RequestedFormat = "auto"
    source_system: str | None = None
    encoding: str = "utf-8-sig"
    delimiter: str = ","
    max_records: int | None = None
    dry_run: bool = False
    index: bool = True


@dataclass
class _Progress:
    """Resultados parciales de las etapas, para informar también las ejecuciones fallidas."""

    read: EntityCounts = field(default_factory=EntityCounts)
    rejected: EntityCounts = field(default_factory=EntityCounts)
    plan_counts: PlanCounts = field(default_factory=PlanCounts)
    issues: list[ImportIssue] = field(default_factory=list)
    indexing: IndexingCounts = field(default_factory=IndexingCounts)
    usage: EmbeddingUsage = field(default_factory=EmbeddingUsage)
    embedding_model: str | None = None

    def record_validation(self, validated: ValidatedBatch) -> None:
        self.read = validated.read
        self.rejected = validated.rejected
        self.issues = list(validated.issues)

    def record_apply(self, result: ApplyResult) -> None:
        self.plan_counts = result.counts
        self.rejected = EntityCounts(
            self.rejected.tickets + result.rejected.tickets,
            self.rejected.history + result.rejected.history,
            self.rejected.resolutions + result.rejected.resolutions,
        )
        self.issues.extend(result.issues)

    def record_indexing(
        self, outcome: EmbeddingSyncOutcome, *, pending_remaining: int, model_id: str | None
    ) -> None:
        self.indexing = IndexingCounts(
            tickets_indexed=outcome.tickets_indexed,
            units_indexed=outcome.units_indexed,
            chunks_written=outcome.chunks_written,
            failures=len(outcome.failures),
            pending_remaining=pending_remaining,
        )
        self.usage = EmbeddingUsage(requests=outcome.requests, input_tokens=outcome.input_tokens)
        self.embedding_model = model_id
        self.issues.extend(_indexing_issues(outcome))


class IngestionService:
    def __init__(
        self,
        *,
        stored_state: StoredStateReader,
        applier: ImportApplier,
        jobs: JobRecorder,
        protector: DataProtector,
        eligibility: EligibilityPolicy,
        default_timezone: ZoneInfo,
        limits: ImportLimits,
        app_version: str,
        embeddings: EmbeddingService | None = None,
        ticket_eligibility: TicketEligibility | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._stored_state = stored_state
        self._applier = applier
        self._jobs = jobs
        self._protector = protector
        self._eligibility = eligibility
        self._timezone = default_timezone
        self._limits = limits
        self._app_version = app_version
        self._embeddings = embeddings
        self._ticket_eligibility = ticket_eligibility
        self._clock = clock

    def run(self, request: ImportRequest) -> ImportReport:
        started_at = self._clock()
        read_request = ReadRequest(
            tickets_file=request.tickets_file,
            history_file=request.history_file,
            resolutions_file=request.resolutions_file,
            max_file_bytes=self._limits.max_file_bytes,
            file_format=request.file_format,
            encoding=request.encoding,
            delimiter=request.delimiter,
        )
        inputs = describe_inputs(read_request)
        if request.dry_run:
            return self._dry_run(request, read_request, started_at, inputs)
        try:
            job_id = self._jobs.start(
                inputs=inputs, source_system_param=request.source_system, started_at=started_at
            )
        except SQLAlchemyError as error:
            _log_database_failure("job_start_failed", error)
            return self._report(None, request, started_at, inputs, _Progress(), _DATABASE_ERROR)

        progress = _Progress()
        fatal: ImportIssue | None = None
        try:
            plan = self._plan(request, read_request, progress)
            result = self._applier.apply(plan, job_id)
            progress.record_apply(result)
            self._index(request, result, job_id, progress)
        except StructuralError as error:
            fatal = error.to_issue()
        except ApplyAborted as aborted:
            progress.record_apply(aborted.partial)
            fatal = _DATABASE_ERROR
        except SQLAlchemyError as error:
            _log_database_failure("import_database_failure", error, job_id)
            fatal = _DATABASE_ERROR
        except Exception:
            unexpected = error_issue("unexpected_error", Entity.FILE)
            failed = self._report(job_id, request, started_at, inputs, progress, unexpected)
            self._finish(job_id, failed)
            raise
        report = self._report(job_id, request, started_at, inputs, progress, fatal)
        self._finish(job_id, report)
        return report

    def refresh_ticket(self, ticket_id: int) -> EmbeddingSyncOutcome:
        """Recalcula la elegibilidad de un ticket y sincroniza su índice (contrato para MVP-13).

        No registra resoluciones ni crea jobs: solo reevalúa `EligibilityPolicy` con el estado
        almacenado y delega la indexación selectiva en `EmbeddingService`.
        """
        assert self._ticket_eligibility is not None
        if self._ticket_eligibility.refresh_eligibility(ticket_id, self._eligibility) is None:
            raise TicketNotFound(ticket_id)
        if self._embeddings is None:
            return EmbeddingSyncOutcome(enabled=False)
        return self._embeddings.sync_tickets([ticket_id], job_id=None)

    def _index(
        self, request: ImportRequest, result: ApplyResult, job_id: uuid.UUID, progress: _Progress
    ) -> None:
        embeddings = self._embeddings
        if embeddings is None:
            return
        if not (request.index and embeddings.enabled):
            return
        outcome = embeddings.sync_tickets(result.indexable_ids, job_id=job_id)
        if outcome.halted_code is None:
            outcome = outcome.merge(embeddings.sync_pending(job_id=job_id))
        progress.record_indexing(
            outcome, pending_remaining=embeddings.count_pending(), model_id=embeddings.model_id
        )

    def _dry_run(
        self,
        request: ImportRequest,
        read_request: ReadRequest,
        started_at: datetime,
        inputs: Sequence[BatchInput],
    ) -> ImportReport:
        """Predice el resultado de la importación real sin escribir, bloquear ni registrar nada."""
        progress = _Progress()
        fatal: ImportIssue | None = None
        try:
            plan = self._plan(request, read_request, progress)
            progress.plan_counts = plan.counts
            self._predict_indexing(request, plan, progress)
        except StructuralError as error:
            fatal = error.to_issue()
        except SQLAlchemyError as error:
            _log_database_failure("dry_run_database_failure", error)
            fatal = _DATABASE_ERROR
        return self._report(None, request, started_at, inputs, progress, fatal)

    def _predict_indexing(
        self, request: ImportRequest, plan: ImportPlan, progress: _Progress
    ) -> None:
        embeddings = self._embeddings
        if embeddings is None or not (request.index and embeddings.enabled):
            return
        progress.indexing = IndexingCounts(
            would_index=embeddings.count_would_index(plan.index_candidates)
        )
        progress.embedding_model = embeddings.model_id

    def _plan(
        self, request: ImportRequest, read_request: ReadRequest, progress: _Progress
    ) -> ImportPlan:
        """Lee, valida y planifica (solo lecturas): etapas comunes al dry-run y a la importación."""
        batch = select_reader(read_request).read(read_request)
        validator = BatchValidator(
            self._protector,
            default_timezone=self._timezone,
            max_records=request.max_records or self._limits.max_records,
        )
        validated = validator.validate(
            batch,
            source_system_param=request.source_system,
            find_stored_tickets=self._stored_state.existing_ticket_keys,
        )
        progress.record_validation(validated)
        return ImportPlanner(self._eligibility, self._stored_state).plan(validated)

    def _report(
        self,
        job_id: uuid.UUID | None,
        request: ImportRequest,
        started_at: datetime,
        inputs: Sequence[BatchInput],
        progress: _Progress,
        fatal: ImportIssue | None,
    ) -> ImportReport:
        issues = list(progress.issues)
        if fatal is not None:
            issues.append(fatal)
        mode: ReportMode = "dry_run" if request.dry_run else "apply"
        return build_report(
            job_id=job_id,
            mode=mode,
            started_at=started_at,
            finished_at=max(self._clock(), started_at),
            app_version=self._app_version,
            source_system_param=request.source_system,
            inputs=inputs,
            read=progress.read,
            rejected=progress.rejected,
            plan_counts=progress.plan_counts,
            issues=issues,
            fatal=fatal,
            indexing=progress.indexing,
            embedding_usage=progress.usage,
            embedding_model=progress.embedding_model,
        )

    def _finish(self, job_id: uuid.UUID | None, report: ImportReport) -> None:
        if job_id is None:
            return
        try:
            self._jobs.finish(job_id, report)
        except SQLAlchemyError as error:
            _log_database_failure("job_close_failed", error, job_id)
            return
        logger.info(
            "import_finished",
            extra={
                "job_id": str(job_id),
                "status": report.status,
                "duration_ms": report.duration_ms,
                "requests": report.counts.embedding_usage.requests,
                "input_tokens": report.counts.embedding_usage.input_tokens,
                "counts": {
                    "read": report.counts.records_read.total,
                    "created": report.counts.tickets.created,
                    "updated": report.counts.tickets.updated,
                    "unchanged": report.counts.tickets.unchanged,
                    "rejected": report.counts.tickets.rejected,
                    "indexed": report.counts.indexing.tickets_indexed,
                    "index_failures": report.counts.indexing.failures,
                    "pending_remaining": report.counts.indexing.pending_remaining,
                    "warnings": report.counts.warnings,
                    "errors": report.counts.errors,
                },
            },
        )


_DATABASE_ERROR = error_issue("database_error", Entity.FILE)


def _indexing_issues(outcome: EmbeddingSyncOutcome) -> list[ImportIssue]:
    issues = [
        error_issue(
            failure.code, Entity.INDEXING, source_key=failure.source_key, field=failure.unit_type
        )
        for failure in outcome.failures
    ]
    issues += [
        warning_issue(
            warning.code, Entity.INDEXING, source_key=warning.source_key, field=warning.unit_type
        )
        for warning in outcome.warnings
    ]
    if outcome.halted_code == CODE_NOT_CONFIGURED:
        issues.append(error_issue(CODE_NOT_CONFIGURED, Entity.INDEXING))
    return issues


def _log_database_failure(
    event: str, error: SQLAlchemyError, job_id: uuid.UUID | None = None
) -> None:
    """Registra solo el tipo de la excepción: su mensaje puede incluir datos de la sentencia."""
    extra: dict[str, object] = {"code": "database_error", "status": type(error).__name__}
    if job_id is not None:
        extra["job_id"] = str(job_id)
    logger.error(event, extra=extra)
