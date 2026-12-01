"""Registro mínimo de ejecuciones reales de importación (FR-040; IMP-07).

Una ejecución se registra en `ingestion_jobs` (`running` → estado final con recuentos) y sus
errores y advertencias en `ingestion_job_issues`. El dry-run no persiste jobs (bloque C).
Nunca se guardan textos de tickets: solo identificadores, campos, códigos y recuentos.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import insert, update
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models.jobs import IngestionJob, IngestionJobIssue
from incident_assistant.ingestion.readers.base import BatchInput
from incident_assistant.ingestion.report import ImportReport

STATUS_RUNNING = "running"


class JobRecorder:
    def __init__(self, session_factory: sessionmaker[Session], app_version: str) -> None:
        self._session_factory = session_factory
        self._app_version = app_version

    def start(
        self,
        *,
        inputs: Sequence[BatchInput],
        source_system_param: str | None,
        started_at: datetime,
    ) -> uuid.UUID:
        job = IngestionJob(
            status=STATUS_RUNNING,
            started_at=started_at,
            inputs=[
                {
                    "role": item.role.value,
                    "file_name": item.file_name,
                    "format": item.format,
                    "sha256": item.sha256,
                    "size_bytes": item.size_bytes,
                }
                for item in inputs
            ],
            source_system_param=source_system_param,
            app_version=self._app_version,
        )
        with self._session_factory.begin() as session:
            session.add(job)
            session.flush()
            return job.id

    def finish(self, job_id: uuid.UUID, report: ImportReport) -> None:
        counts = report.counts
        rejected = counts.tickets.rejected + counts.history.rejected + counts.resolutions.rejected
        with self._session_factory.begin() as session:
            session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id)
                .values(
                    status=report.status,
                    finished_at=report.finished_at,
                    duration_ms=report.duration_ms,
                    records_read=counts.records_read.total,
                    tickets_created=counts.tickets.created,
                    tickets_updated=counts.tickets.updated,
                    tickets_unchanged=counts.tickets.unchanged,
                    records_rejected=rejected,
                    tickets_indexed=counts.indexing.tickets_indexed,
                    index_failures=counts.indexing.failures,
                    warnings_count=counts.warnings,
                    counts_detail=counts.model_dump(mode="json"),
                    embedding_model=report.embedding_model,
                    embedding_requests=counts.embedding_usage.requests,
                    embedding_input_tokens=counts.embedding_usage.input_tokens,
                    fatal_error_code=report.fatal_error.code if report.fatal_error else None,
                )
            )
            if report.issues:
                session.execute(
                    insert(IngestionJobIssue),
                    [
                        {
                            "job_id": job_id,
                            "severity": issue.severity.value,
                            "code": issue.code,
                            "entity": issue.entity.value,
                            "file_role": issue.file_role.value if issue.file_role else None,
                            "position": issue.position,
                            "source_key": issue.source_key,
                            "field": issue.field,
                            "message": issue.message,
                        }
                        for issue in report.issues
                    ],
                )
