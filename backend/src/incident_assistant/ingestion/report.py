"""Informe de una ejecución de importación (contracts/import-report.schema.json; FR-039, FR-020).

Solo contiene identificadores, campos, códigos, recuentos y mensajes de plantilla fija: nunca
textos de tickets, datos personales ni secretos.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.ingestion.issues import Entity, FileRole, ImportIssue, Severity
from incident_assistant.ingestion.planner import PlanCounts
from incident_assistant.ingestion.readers.base import BatchInput
from incident_assistant.ingestion.validation import EntityCounts

REPORT_VERSION: Literal["1.0"] = "1.0"

type ReportStatus = Literal["completed", "completed_with_errors", "failed", "interrupted"]
type ReportMode = Literal["dry_run", "apply"]

EXIT_CODES: dict[ReportStatus, Literal[0, 1, 3, 130]] = {
    "completed": 0,
    "completed_with_errors": 3,
    "failed": 1,
    "interrupted": 130,
}


class _ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReportInput(_ReportModel):
    role: FileRole
    file_name: str
    format: Literal["csv", "json"]
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    size_bytes: int | None = Field(default=None, ge=0)


class ReadCounts(_ReportModel):
    tickets: int = Field(ge=0)
    history: int = Field(ge=0)
    resolutions: int = Field(ge=0)
    total: int = Field(ge=0)


class TicketCounts(_ReportModel):
    created: int = Field(ge=0)
    updated: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    rejected: int = Field(ge=0)


class HistoryCounts(_ReportModel):
    added: int = Field(ge=0)
    updated: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    rejected: int = Field(ge=0)


class ResolutionCounts(_ReportModel):
    created: int = Field(ge=0)
    new_versions: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    rejected: int = Field(ge=0)


class IndexingCounts(_ReportModel):
    tickets_indexed: int = Field(default=0, ge=0)
    units_indexed: int = Field(default=0, ge=0)
    chunks_written: int = Field(default=0, ge=0)
    failures: int = Field(default=0, ge=0)
    pending_remaining: int = Field(default=0, ge=0)
    would_index: int = Field(default=0, ge=0)


class EligibilityCounts(_ReportModel):
    became_eligible: int = Field(ge=0)
    became_ineligible: int = Field(ge=0)


class EmbeddingUsage(_ReportModel):
    requests: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)


class ReportCounts(_ReportModel):
    records_read: ReadCounts
    tickets: TicketCounts
    history: HistoryCounts
    resolutions: ResolutionCounts
    indexing: IndexingCounts
    eligibility: EligibilityCounts
    embedding_usage: EmbeddingUsage
    warnings: int = Field(ge=0)
    errors: int = Field(ge=0)


class ReportIssue(_ReportModel):
    severity: Severity
    code: str
    entity: Entity
    file_role: FileRole | None = None
    position: int | None = Field(default=None, ge=1)
    source_key: str | None = None
    field: str | None = None
    message: str = Field(max_length=500)


class FatalError(_ReportModel):
    code: str
    message: str = Field(max_length=500)


class ImportReport(_ReportModel):
    report_version: Literal["1.0"] = REPORT_VERSION
    job_id: uuid.UUID | None
    mode: ReportMode
    status: ReportStatus
    exit_code: Literal[0, 1, 3, 4, 130]
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    app_version: str
    source_system_param: str | None
    embedding_model: str | None = None
    inputs: tuple[ReportInput, ...]
    counts: ReportCounts
    issues: tuple[ReportIssue, ...]
    fatal_error: FatalError | None


def _report_issue(issue: ImportIssue) -> ReportIssue:
    return ReportIssue(
        severity=issue.severity,
        code=issue.code,
        entity=issue.entity,
        file_role=issue.file_role,
        position=issue.position,
        source_key=issue.source_key,
        field=issue.field,
        message=issue.message,
    )


def build_report(
    *,
    job_id: uuid.UUID | None,
    mode: ReportMode,
    started_at: datetime,
    finished_at: datetime,
    app_version: str,
    source_system_param: str | None,
    inputs: Sequence[BatchInput],
    read: EntityCounts,
    rejected: EntityCounts,
    plan_counts: PlanCounts,
    issues: Sequence[ImportIssue],
    fatal: ImportIssue | None = None,
    indexing: IndexingCounts | None = None,
    embedding_usage: EmbeddingUsage | None = None,
    embedding_model: str | None = None,
) -> ImportReport:
    """Informe a partir de los resultados de las etapas; el estado deriva de errores y rechazos."""
    report_issues = tuple(_report_issue(issue) for issue in issues)
    errors = sum(1 for issue in issues if issue.severity is Severity.ERROR)
    status: ReportStatus
    if fatal is not None:
        status = "failed"
    elif errors:
        status = "completed_with_errors"
    else:
        status = "completed"
    return ImportReport(
        job_id=job_id,
        mode=mode,
        status=status,
        exit_code=EXIT_CODES[status],
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=max(0, round((finished_at - started_at).total_seconds() * 1000)),
        app_version=app_version,
        source_system_param=source_system_param,
        embedding_model=embedding_model,
        inputs=tuple(
            ReportInput(
                role=item.role,
                file_name=item.file_name,
                format=item.format,
                sha256=item.sha256,
                size_bytes=item.size_bytes,
            )
            for item in inputs
        ),
        counts=ReportCounts(
            records_read=ReadCounts(
                tickets=read.tickets,
                history=read.history,
                resolutions=read.resolutions,
                total=read.tickets + read.history + read.resolutions,
            ),
            tickets=TicketCounts(
                created=plan_counts.tickets_created,
                updated=plan_counts.tickets_updated,
                unchanged=plan_counts.tickets_unchanged,
                rejected=rejected.tickets,
            ),
            history=HistoryCounts(
                added=plan_counts.history_added,
                updated=plan_counts.history_updated,
                unchanged=plan_counts.history_unchanged,
                rejected=rejected.history,
            ),
            resolutions=ResolutionCounts(
                created=plan_counts.resolutions_created,
                new_versions=plan_counts.resolutions_new_versions,
                unchanged=plan_counts.resolutions_unchanged,
                rejected=rejected.resolutions,
            ),
            indexing=indexing or IndexingCounts(),
            eligibility=EligibilityCounts(
                became_eligible=plan_counts.became_eligible,
                became_ineligible=plan_counts.became_ineligible,
            ),
            embedding_usage=embedding_usage or EmbeddingUsage(),
            warnings=len(report_issues) - errors,
            errors=errors,
        ),
        issues=report_issues,
        fatal_error=(
            FatalError(code=fatal.code, message=fatal.message) if fatal is not None else None
        ),
    )
