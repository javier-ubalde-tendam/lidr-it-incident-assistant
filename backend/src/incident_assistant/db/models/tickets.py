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
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from incident_assistant.db.base import Base, in_values

TICKET_STATUSES = ("new", "in_progress", "on_hold", "resolved", "closed", "canceled")
JOURNAL_ENTRY_TYPES = ("comment", "work_note")


class Ticket(Base):
    """data-model.md §2.1 — la importación nunca borra tickets (FR-010)."""

    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint(
            "source_system", "external_id", name="uq_tickets_source_system_external_id"
        ),
        CheckConstraint(in_values("status", TICKET_STATUSES), name="status_valid"),
        CheckConstraint("btrim(description) <> ''", name="description_not_blank"),
        Index("ix_tickets_search_eligible", "id", postgresql_where=text("is_search_eligible")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_system: Mapped[str] = mapped_column(String(64))
    external_id: Mapped[str] = mapped_column(String(128))
    short_description: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    source_status: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    category: Mapped[str | None] = mapped_column(String(255))
    priority: Mapped[str | None] = mapped_column(String(64))
    assignment_group: Mapped[str | None] = mapped_column(String(255))
    opened_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    source_fingerprint: Mapped[str] = mapped_column(CHAR(64))
    data_protection_applied: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    protection_categories: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )
    is_search_eligible: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    eligibility_changed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )
    updated_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )


class TicketJournalEntry(Base):
    """data-model.md §2.2 — historial; no se indexa."""

    __tablename__ = "ticket_journal_entries"
    __table_args__ = (
        CheckConstraint(in_values("entry_type", JOURNAL_ENTRY_TYPES), name="entry_type_valid"),
        Index(
            "uq_ticket_journal_entries_external_id",
            "ticket_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "uq_ticket_journal_entries_entry_at_content_hash",
            "ticket_id",
            "entry_at",
            "content_hash",
            unique=True,
            postgresql_where=text("external_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="RESTRICT")
    )
    external_id: Mapped[str | None] = mapped_column(String(128))
    entry_type: Mapped[str | None] = mapped_column(String(16))
    author: Mapped[str | None] = mapped_column(String(255))
    entry_at: Mapped[datetime]
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )
    updated_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="RESTRICT")
    )
