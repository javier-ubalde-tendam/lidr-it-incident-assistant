import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from incident_assistant.db.base import Base

PROVENANCE_IMPORTED = "imported"
PROVENANCE_TECHNICIAN_CONFIRMED = "technician_confirmed"
VALIDATION_NOT_VALIDATED = "not_validated_by_technician"
VALIDATION_TECHNICIAN_CONFIRMED = "technician_confirmed"

# Separa las resoluciones importadas de las confirmadas por técnico (FR-014, FR-023).
PROVENANCE_VALIDATION_CHECK = f"""(
    provenance = '{PROVENANCE_IMPORTED}'
    AND validation_status = '{VALIDATION_NOT_VALIDATED}'
    AND source_system IS NOT NULL
    AND (external_id IS NOT NULL OR source_ordinal IS NOT NULL)
    AND confirmed_by_user_id IS NULL
    AND confirmed_at IS NULL
) OR (
    provenance = '{PROVENANCE_TECHNICIAN_CONFIRMED}'
    AND validation_status = '{VALIDATION_TECHNICIAN_CONFIRMED}'
    AND confirmed_by_user_id IS NOT NULL
    AND confirmed_at IS NOT NULL
)"""

# FR-035: como máximo una resolución confirmada por técnico por ticket (migración 0005); las
# correcciones son nuevas versiones de esa misma resolución.
ONE_CONFIRMED_INDEX = "uq_ticket_resolutions_one_confirmed"
CHANGE_REASON_MAX_LENGTH = 500

VERSION_CURRENT_CHECK = (
    "(is_current AND superseded_at IS NULL) OR (NOT is_current AND superseded_at IS NOT NULL)"
)


class TicketResolution(Base):
    """data-model.md §2.3 — identidad lógica de la resolución; no se indexa."""

    __tablename__ = "ticket_resolutions"
    __table_args__ = (
        CheckConstraint(PROVENANCE_VALIDATION_CHECK, name="provenance_validation_consistent"),
        Index(
            "uq_ticket_resolutions_imported_external_id",
            "ticket_id",
            "source_system",
            "external_id",
            unique=True,
            postgresql_where=text("provenance = 'imported' AND external_id IS NOT NULL"),
        ),
        Index(
            "uq_ticket_resolutions_imported_source_ordinal",
            "ticket_id",
            "source_system",
            "source_ordinal",
            unique=True,
            postgresql_where=text("provenance = 'imported' AND external_id IS NULL"),
        ),
        Index(
            ONE_CONFIRMED_INDEX,
            "ticket_id",
            unique=True,
            postgresql_where=text("provenance = 'technician_confirmed'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="RESTRICT")
    )
    provenance: Mapped[str] = mapped_column(String(32))
    validation_status: Mapped[str] = mapped_column(String(32))
    source_system: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(128))
    source_ordinal: Mapped[int | None] = mapped_column(Integer)
    # La FK a `users` la añade la migración 0002 (feature 002).
    confirmed_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    confirmed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )


class TicketResolutionVersion(Base):
    """data-model.md §2.4 — versiones de una resolución (FR-014b)."""

    __tablename__ = "ticket_resolution_versions"
    __table_args__ = (
        UniqueConstraint(
            "resolution_id", "version_no", name="uq_ticket_resolution_versions_version_no"
        ),
        CheckConstraint(VERSION_CURRENT_CHECK, name="current_superseded_consistent"),
        Index(
            "uq_ticket_resolution_versions_current",
            "resolution_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resolution_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ticket_resolutions.id", ondelete="RESTRICT")
    )
    version_no: Mapped[int] = mapped_column(Integer)
    solution_text: Mapped[str] = mapped_column(Text)
    diagnosis: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    resolved_at_source: Mapped[datetime | None]
    resolved_by_source: Mapped[str | None] = mapped_column(String(255))
    source_validation_status: Mapped[str | None] = mapped_column(String(64))
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    is_current: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )
    superseded_at: Mapped[datetime | None]
    superseded_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )
    # Migración 0005 (feature 002): campos de las versiones técnicas; nulos en las importadas.
    steps_text: Mapped[str | None] = mapped_column(Text)
    references_text: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    change_reason: Mapped[str | None] = mapped_column(String(CHANGE_REASON_MAX_LENGTH))
