import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from incident_assistant.db.base import Base, in_values

JOB_STATUSES = ("running", "completed", "completed_with_errors", "failed", "interrupted")
ISSUE_SEVERITIES = ("error", "warning")
ISSUE_ENTITIES = ("file", "ticket", "history", "resolution", "indexing")
ISSUE_FILE_ROLES = ("batch", "tickets", "history", "resolutions")


class IngestionJob(Base):
    """data-model.md §2.7 — solo ejecuciones reales (el dry-run no persiste jobs)."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (CheckConstraint(in_values("status", JOB_STATUSES), name="status_valid"),)

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    status: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    source_system_param: Mapped[str | None] = mapped_column(String(64))
    records_read: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tickets_created: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tickets_updated: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tickets_unchanged: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    records_rejected: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    tickets_indexed: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    index_failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    warnings_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    counts_detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    embedding_requests: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    embedding_input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    fatal_error_code: Mapped[str | None] = mapped_column(String(64))
    app_version: Mapped[str] = mapped_column(String(32))


class IngestionJobIssue(Base):
    """data-model.md §2.8 — errores y advertencias por registro, sin valores (FR-020)."""

    __tablename__ = "ingestion_job_issues"
    __table_args__ = (
        CheckConstraint(in_values("severity", ISSUE_SEVERITIES), name="severity_valid"),
        CheckConstraint(in_values("entity", ISSUE_ENTITIES), name="entity_valid"),
        CheckConstraint(in_values("file_role", ISSUE_FILE_ROLES), name="file_role_valid"),
        Index("ix_ingestion_job_issues_job_id", "job_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="CASCADE")
    )
    severity: Mapped[str] = mapped_column(String(8))
    code: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(16))
    file_role: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int | None] = mapped_column(Integer)
    source_key: Mapped[str | None] = mapped_column(String(200))
    field: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(String(500))
