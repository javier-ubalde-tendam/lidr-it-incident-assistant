"""Importación, almacenamiento e indexación de incidencias IT (feature 001).

Revision ID: 0001
Revises:
Create Date: 2026-12-01

Esquema según specs/001-ticket-import-indexing/data-model.md §2. Las claves foráneas sobre datos
originales son RESTRICT (la importación nunca borra tickets); solo los datos derivados del índice
usan CASCADE.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSIONS = 1536


def _pk(table: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}"))


def _fk(table: str, column: str, referred: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{referred}.id"],
        name=op.f(f"fk_{table}_{column}"),
        ondelete=ondelete,
    )


def _identity_id() -> sa.Column[int]:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _now() -> sa.TextClause:
    return sa.text("now()")


def _timestamp(name: str, *, nullable: bool = True, default_now: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=_now() if default_now else None,
    )


def _create_ingestion_jobs() -> None:
    """Parte 4 (T024): se crea primero porque tickets y derivados referencian sus ids."""
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.Column("status", sa.String(32), nullable=False),
        _timestamp("started_at", nullable=False, default_now=True),
        _timestamp("finished_at"),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.Column(
            "inputs",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("source_system_param", sa.String(64)),
        sa.Column("records_read", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tickets_created", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tickets_updated", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tickets_unchanged", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("records_rejected", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tickets_indexed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("index_failures", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("warnings_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "counts_detail",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("embedding_model", sa.String(128)),
        sa.Column("embedding_requests", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "embedding_input_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("fatal_error_code", sa.String(64)),
        sa.Column("app_version", sa.String(32), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_jobs")),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'completed_with_errors', 'failed', 'interrupted')",
            name=op.f("ck_ingestion_jobs_status_valid"),
        ),
    )


def _create_ingestion_job_issues() -> None:
    op.create_table(
        "ingestion_job_issues",
        _identity_id(),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(16), nullable=False),
        sa.Column("file_role", sa.String(16)),
        sa.Column("position", sa.Integer()),
        sa.Column("source_key", sa.String(200)),
        sa.Column("field", sa.String(64)),
        sa.Column("message", sa.String(500), nullable=False),
        _pk("ingestion_job_issues"),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
            name=op.f("fk_ingestion_job_issues_job_id"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "severity IN ('error', 'warning')",
            name=op.f("ck_ingestion_job_issues_severity_valid"),
        ),
        sa.CheckConstraint(
            "entity IN ('file', 'ticket', 'history', 'resolution', 'indexing')",
            name=op.f("ck_ingestion_job_issues_entity_valid"),
        ),
        sa.CheckConstraint(
            "file_role IN ('batch', 'tickets', 'history', 'resolutions')",
            name=op.f("ck_ingestion_job_issues_file_role_valid"),
        ),
    )
    op.create_index("ix_ingestion_job_issues_job_id", "ingestion_job_issues", ["job_id"])


def _job_fk(table: str, column: str, ondelete: str = "RESTRICT") -> sa.ForeignKeyConstraint:
    return _fk(table, column, "ingestion_jobs", ondelete)


def _create_tickets() -> None:
    """Parte 1 (T021): tickets y entradas de historial."""
    op.create_table(
        "tickets",
        _identity_id(),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("short_description", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("source_status", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("category", sa.String(255)),
        sa.Column("priority", sa.String(64)),
        sa.Column("assignment_group", sa.String(255)),
        _timestamp("opened_at"),
        _timestamp("resolved_at"),
        _timestamp("closed_at"),
        sa.Column("source_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column(
            "data_protection_applied",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "protection_categories",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "is_search_eligible", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        _timestamp("eligibility_changed_at"),
        _timestamp("created_at", nullable=False, default_now=True),
        _timestamp("updated_at", nullable=False, default_now=True),
        sa.Column("created_by_job_id", sa.Uuid()),
        sa.Column("updated_by_job_id", sa.Uuid()),
        _pk("tickets"),
        _job_fk("tickets", "created_by_job_id"),
        _job_fk("tickets", "updated_by_job_id"),
        sa.UniqueConstraint(
            "source_system", "external_id", name=op.f("uq_tickets_source_system_external_id")
        ),
        sa.CheckConstraint(
            "status IN ('new', 'in_progress', 'on_hold', 'resolved', 'closed', 'canceled')",
            name=op.f("ck_tickets_status_valid"),
        ),
        sa.CheckConstraint(
            "btrim(description) <> ''", name=op.f("ck_tickets_description_not_blank")
        ),
    )
    op.create_index(
        "ix_tickets_search_eligible",
        "tickets",
        ["id"],
        postgresql_where=sa.text("is_search_eligible"),
    )

    op.create_table(
        "ticket_journal_entries",
        _identity_id(),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("external_id", sa.String(128)),
        sa.Column("entry_type", sa.String(16)),
        sa.Column("author", sa.String(255)),
        _timestamp("entry_at", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        _timestamp("created_at", nullable=False, default_now=True),
        _timestamp("updated_at", nullable=False, default_now=True),
        sa.Column("created_by_job_id", sa.Uuid()),
        sa.Column("updated_by_job_id", sa.Uuid()),
        _pk("ticket_journal_entries"),
        _fk("ticket_journal_entries", "ticket_id", "tickets", "RESTRICT"),
        _job_fk("ticket_journal_entries", "created_by_job_id"),
        _job_fk("ticket_journal_entries", "updated_by_job_id"),
        sa.CheckConstraint(
            "entry_type IN ('comment', 'work_note')",
            name=op.f("ck_ticket_journal_entries_entry_type_valid"),
        ),
    )
    op.create_index(
        "uq_ticket_journal_entries_external_id",
        "ticket_journal_entries",
        ["ticket_id", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ticket_journal_entries_entry_at_content_hash",
        "ticket_journal_entries",
        ["ticket_id", "entry_at", "content_hash"],
        unique=True,
        postgresql_where=sa.text("external_id IS NULL"),
    )


def _create_resolutions() -> None:
    """Parte 2 (T022): resoluciones y versiones."""
    op.create_table(
        "ticket_resolutions",
        _identity_id(),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("provenance", sa.String(32), nullable=False),
        sa.Column("validation_status", sa.String(32), nullable=False),
        sa.Column("source_system", sa.String(64)),
        sa.Column("external_id", sa.String(128)),
        sa.Column("source_ordinal", sa.Integer()),
        sa.Column("confirmed_by_user_id", sa.BigInteger()),
        _timestamp("confirmed_at"),
        _timestamp("created_at", nullable=False, default_now=True),
        sa.Column("created_by_job_id", sa.Uuid()),
        _pk("ticket_resolutions"),
        _fk("ticket_resolutions", "ticket_id", "tickets", "RESTRICT"),
        _job_fk("ticket_resolutions", "created_by_job_id"),
        sa.CheckConstraint(
            "(provenance = 'imported'"
            " AND validation_status = 'not_validated_by_technician'"
            " AND source_system IS NOT NULL"
            " AND (external_id IS NOT NULL OR source_ordinal IS NOT NULL)"
            " AND confirmed_by_user_id IS NULL AND confirmed_at IS NULL)"
            " OR (provenance = 'technician_confirmed'"
            " AND validation_status = 'technician_confirmed'"
            " AND confirmed_by_user_id IS NOT NULL AND confirmed_at IS NOT NULL)",
            name=op.f("ck_ticket_resolutions_provenance_validation_consistent"),
        ),
    )
    op.create_index(
        "uq_ticket_resolutions_imported_external_id",
        "ticket_resolutions",
        ["ticket_id", "source_system", "external_id"],
        unique=True,
        postgresql_where=sa.text("provenance = 'imported' AND external_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ticket_resolutions_imported_source_ordinal",
        "ticket_resolutions",
        ["ticket_id", "source_system", "source_ordinal"],
        unique=True,
        postgresql_where=sa.text("provenance = 'imported' AND external_id IS NULL"),
    )

    op.create_table(
        "ticket_resolution_versions",
        _identity_id(),
        sa.Column("resolution_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("solution_text", sa.Text(), nullable=False),
        sa.Column("diagnosis", sa.Text()),
        sa.Column("notes", sa.Text()),
        _timestamp("resolved_at_source"),
        sa.Column("resolved_by_source", sa.String(255)),
        sa.Column("source_validation_status", sa.String(64)),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        _timestamp("created_at", nullable=False, default_now=True),
        sa.Column("created_by_job_id", sa.Uuid()),
        _timestamp("superseded_at"),
        sa.Column("superseded_by_job_id", sa.Uuid()),
        _pk("ticket_resolution_versions"),
        _fk("ticket_resolution_versions", "resolution_id", "ticket_resolutions", "RESTRICT"),
        _job_fk("ticket_resolution_versions", "created_by_job_id"),
        _job_fk("ticket_resolution_versions", "superseded_by_job_id"),
        sa.UniqueConstraint(
            "resolution_id",
            "version_no",
            name=op.f("uq_ticket_resolution_versions_version_no"),
        ),
        sa.CheckConstraint(
            "(is_current AND superseded_at IS NULL)"
            " OR (NOT is_current AND superseded_at IS NOT NULL)",
            name=op.f("ck_ticket_resolution_versions_current_superseded_consistent"),
        ),
    )
    op.create_index(
        "uq_ticket_resolution_versions_current",
        "ticket_resolution_versions",
        ["resolution_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )


def _create_index_tables() -> None:
    """Parte 3 (T023): datos derivados; únicas FK CASCADE del esquema. Sin índice ANN (P-03)."""
    from pgvector.sqlalchemy import Vector

    op.create_table(
        "index_documents",
        _identity_id(),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("unit_type", sa.String(16), nullable=False),
        sa.Column("source_text_hash", sa.CHAR(64)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("embedding_model", sa.String(128)),
        sa.Column("chunker_version", sa.String(16)),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        _timestamp("last_attempt_at"),
        _timestamp("indexed_at"),
        sa.Column("last_error_code", sa.String(64)),
        sa.Column("last_job_id", sa.Uuid()),
        _timestamp("created_at", nullable=False, default_now=True),
        _timestamp("updated_at", nullable=False, default_now=True),
        _pk("index_documents"),
        _fk("index_documents", "ticket_id", "tickets", "CASCADE"),
        _job_fk("index_documents", "last_job_id", "SET NULL"),
        sa.UniqueConstraint(
            "ticket_id", "unit_type", name=op.f("uq_index_documents_ticket_id_unit_type")
        ),
        sa.CheckConstraint(
            "unit_type IN ('description', 'summary')",
            name=op.f("ck_index_documents_unit_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'indexed', 'failed', 'empty')",
            name=op.f("ck_index_documents_status_valid"),
        ),
    )
    op.create_index(
        "ix_index_documents_status_pending_failed",
        "index_documents",
        ["status"],
        postgresql_where=sa.text("status IN ('pending', 'failed')"),
    )

    op.create_table(
        "index_chunks",
        _identity_id(),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("unit_type", sa.String(16), nullable=False),
        sa.Column("chunk_no", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIMENSIONS), nullable=False),
        sa.Column("embedding_model", sa.String(128), nullable=False),
        _timestamp("created_at", nullable=False, default_now=True),
        sa.Column("created_by_job_id", sa.Uuid()),
        _pk("index_chunks"),
        _fk("index_chunks", "document_id", "index_documents", "CASCADE"),
        _fk("index_chunks", "ticket_id", "tickets", "CASCADE"),
        _job_fk("index_chunks", "created_by_job_id", "SET NULL"),
        sa.UniqueConstraint(
            "document_id", "chunk_no", name=op.f("uq_index_chunks_document_id_chunk_no")
        ),
        sa.CheckConstraint(
            "unit_type IN ('description', 'summary')",
            name=op.f("ck_index_chunks_unit_type_valid"),
        ),
    )
    op.create_index("ix_index_chunks_ticket_id", "index_chunks", ["ticket_id"])
    op.create_index("ix_index_chunks_embedding_model", "index_chunks", ["embedding_model"])


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    _create_ingestion_jobs()
    _create_tickets()
    _create_resolutions()
    _create_index_tables()
    _create_ingestion_job_issues()


def downgrade() -> None:
    for table in (
        "ingestion_job_issues",
        "index_chunks",
        "index_documents",
        "ticket_resolution_versions",
        "ticket_resolutions",
        "ticket_journal_entries",
        "tickets",
        "ingestion_jobs",
    ):
        op.drop_table(table)
    op.execute("DROP EXTENSION IF EXISTS vector")
