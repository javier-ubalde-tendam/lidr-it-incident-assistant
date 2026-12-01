import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CHAR,
    BigInteger,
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

from incident_assistant.db.base import EMBEDDING_VECTOR_DIMENSIONS, Base, in_values

# MVP-04: solo `description` y `summary` pueden vectorizarse; lo garantiza la base de datos.
INDEX_UNIT_TYPES = ("description", "summary")
INDEX_DOCUMENT_STATUSES = ("pending", "indexed", "failed", "empty")


class IndexDocument(Base):
    """data-model.md §2.5 — unidad lógica indexable (dato derivado)."""

    __tablename__ = "index_documents"
    __table_args__ = (
        UniqueConstraint("ticket_id", "unit_type", name="uq_index_documents_ticket_id_unit_type"),
        CheckConstraint(in_values("unit_type", INDEX_UNIT_TYPES), name="unit_type_valid"),
        CheckConstraint(in_values("status", INDEX_DOCUMENT_STATUSES), name="status_valid"),
        Index(
            "ix_index_documents_status_pending_failed",
            "status",
            postgresql_where=text("status IN ('pending', 'failed')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"))
    unit_type: Mapped[str] = mapped_column(String(16))
    source_text_hash: Mapped[str | None] = mapped_column(CHAR(64))
    status: Mapped[str] = mapped_column(String(16))
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    chunker_version: Mapped[str | None] = mapped_column(String(16))
    chunk_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_attempt_at: Mapped[datetime | None]
    indexed_at: Mapped[datetime | None]
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    last_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class IndexChunk(Base):
    """data-model.md §2.6 — fragmento vectorizado; sin índice ANN en el MVP (P-03)."""

    __tablename__ = "index_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_no", name="uq_index_chunks_document_id_chunk_no"),
        CheckConstraint(in_values("unit_type", INDEX_UNIT_TYPES), name="unit_type_valid"),
        Index("ix_index_chunks_ticket_id", "ticket_id"),
        Index("ix_index_chunks_embedding_model", "embedding_model"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("index_documents.id", ondelete="CASCADE")
    )
    ticket_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"))
    unit_type: Mapped[str] = mapped_column(String(16))
    chunk_no: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_VECTOR_DIMENSIONS))
    embedding_model: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    created_by_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("ingestion_jobs.id", ondelete="SET NULL")
    )
