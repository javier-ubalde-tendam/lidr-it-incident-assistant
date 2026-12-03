"""Análisis, ejecuciones de etapa, herramientas y fuentes (feature 002, incremento 2).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03

Esquema según specs/002-incident-assistant-mvp/data-model.md §2.3–§2.6. Las claves externas hacia
datos originales y humanos (`tickets`, `users`, `ticket_resolutions`, `ticket_resolution_versions`)
son RESTRICT; solo las trazas derivadas (`agent_runs`, `tool_calls`, `analysis_sources`) se
eliminan en cascada con su análisis. No toca ninguna tabla existente.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANALYSIS_STATUSES = ("running", "completed", "partially_completed", "limit_reached", "failed")
STAGE_STATUSES = ("pending", "running", "completed", "limit_reached", "failed", "skipped")
EVIDENCE_SITUATIONS = (
    "relevant_with_resolutions",
    "no_results",
    "insufficient_relevance",
    "relevant_without_resolutions",
    "search_failed",
)
TOOL_NAMES = (
    "get_ticket",
    "get_ticket_history",
    "get_catalog",
    "search_similar_tickets",
    "get_ticket_resolutions",
    "unknown",
)
TOOL_OUTCOMES = (
    "executed",
    "rejected_unknown_tool",
    "rejected_unauthorized",
    "rejected_out_of_scope",
    "rejected_invalid_arguments",
    "rejected_limit",
    "failed",
)
TOOL_RESULT_STATUSES = (
    "found",
    "not_found",
    "results",
    "no_results",
    "no_resolutions",
    "unavailable",
)

SOURCE_KIND_CHECK = """(
    source_kind = 'precedent'
    AND resolution_version_id IS NULL
    AND resolution_id IS NULL
) OR (
    source_kind = 'resolution'
    AND resolution_version_id IS NOT NULL
    AND resolution_id IS NOT NULL
    AND version_no IS NOT NULL
    AND provenance IS NOT NULL
)"""


def _in(column: str, values: Sequence[str], *, nullable: bool = False) -> str:
    expression = f"{column} IN ({', '.join(repr(value) for value in values)})"
    return f"{column} IS NULL OR {expression}" if nullable else expression


def _identity_id() -> sa.Column[int]:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _timestamp(name: str, *, nullable: bool = True, default_now: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.text("now()") if default_now else None,
    )


def _check(table: str, name: str, expression: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(expression, name=op.f(f"ck_{table}_{name}"))


def _fk(
    table: str, column: str, target: str, *, ondelete: str, target_column: str = "id"
) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.{target_column}"],
        name=op.f(f"fk_{table}_{column}"),
        ondelete=ondelete,
    )


def _create_analyses() -> None:
    op.create_table(
        "analyses",
        _identity_id(),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("requested_by_user_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("status_reason", sa.String(64)),
        _timestamp("requested_at", nullable=False),
        _timestamp("finished_at"),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.Column("execution_token", sa.Uuid(), nullable=False),
        sa.Column("ticket_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column("history_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column("catalog_sha256", sa.CHAR(64)),
        sa.Column("triage_status", sa.String(16), nullable=False),
        sa.Column("triage_reason", sa.String(64)),
        sa.Column("triage_result", postgresql.JSONB()),
        sa.Column(
            "has_valid_team_proposal",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("investigation_status", sa.String(16), nullable=False),
        sa.Column("investigation_reason", sa.String(64)),
        sa.Column("investigation_result", postgresql.JSONB()),
        sa.Column("evidence_situation", sa.String(32)),
        sa.Column("config_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyses")),
        _fk("analyses", "ticket_id", "tickets", ondelete="RESTRICT"),
        _fk("analyses", "requested_by_user_id", "users", ondelete="RESTRICT"),
        _check("analyses", "status_valid", _in("status", ANALYSIS_STATUSES)),
        _check("analyses", "triage_status_valid", _in("triage_status", STAGE_STATUSES)),
        _check(
            "analyses", "investigation_status_valid", _in("investigation_status", STAGE_STATUSES)
        ),
        _check(
            "analyses",
            "evidence_situation_valid",
            _in("evidence_situation", EVIDENCE_SITUATIONS, nullable=True),
        ),
        _check("analyses", "finished_consistent", "(status = 'running') = (finished_at IS NULL)"),
        _check(
            "analyses",
            "triage_result_requires_completed",
            "triage_result IS NULL OR triage_status = 'completed'",
        ),
        _check(
            "analyses",
            "investigation_result_requires_completed",
            "investigation_result IS NULL OR investigation_status = 'completed'",
        ),
        _check(
            "analyses",
            "evidence_situation_requires_completed",
            "evidence_situation IS NULL OR investigation_status = 'completed'",
        ),
        _check(
            "analyses",
            "team_proposal_requires_triage",
            "NOT has_valid_team_proposal OR triage_status = 'completed'",
        ),
    )
    op.create_index(
        "uq_analyses_running_per_ticket",
        "analyses",
        ["ticket_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index(
        "ix_analyses_ticket_id_requested_at",
        "analyses",
        ["ticket_id", sa.text("requested_at DESC")],
    )


def _create_agent_runs() -> None:
    op.create_table(
        "agent_runs",
        _identity_id(),
        sa.Column("analysis_id", sa.BigInteger(), nullable=False),
        sa.Column("agent", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(64)),
        _timestamp("started_at", nullable=False),
        _timestamp("finished_at"),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.Column("iterations", sa.Integer(), nullable=False),
        sa.Column("tool_calls_count", sa.Integer(), nullable=False),
        sa.Column("repair_attempts", sa.Integer(), nullable=False),
        sa.Column("model_requested", sa.String(128), nullable=False),
        sa.Column("model_returned", sa.String(128)),
        sa.Column("reasoning_effort", sa.String(16), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("limits", postgresql.JSONB(), nullable=False),
        sa.Column("context_composition", postgresql.JSONB(), nullable=False),
        sa.Column("llm_calls", postgresql.JSONB(), nullable=False),
        sa.Column("validation_summary", postgresql.JSONB()),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_runs")),
        _fk("agent_runs", "analysis_id", "analyses", ondelete="CASCADE"),
        sa.UniqueConstraint("analysis_id", "agent", name=op.f("uq_agent_runs_analysis_id_agent")),
        _check("agent_runs", "agent_valid", _in("agent", ("triage", "investigator"))),
        _check("agent_runs", "status_valid", _in("status", STAGE_STATUSES)),
        _check(
            "agent_runs",
            "reasoning_effort_valid",
            _in("reasoning_effort", ("none", "low", "medium", "high")),
        ),
    )


def _create_tool_calls() -> None:
    op.create_table(
        "tool_calls",
        _identity_id(),
        sa.Column("agent_run_id", sa.BigInteger(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("arguments", postgresql.JSONB()),
        sa.Column("result_status", sa.String(16)),
        sa.Column("result_count", sa.Integer()),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.Column("embedding_requests", sa.Integer(), nullable=False, server_default=sa.text("0")),
        _timestamp("started_at", nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_calls")),
        _fk("tool_calls", "agent_run_id", "agent_runs", ondelete="CASCADE"),
        sa.UniqueConstraint("agent_run_id", "seq", name=op.f("uq_tool_calls_agent_run_id_seq")),
        _check("tool_calls", "tool_name_valid", _in("tool_name", TOOL_NAMES)),
        _check("tool_calls", "outcome_valid", _in("outcome", TOOL_OUTCOMES)),
        _check(
            "tool_calls",
            "result_status_valid",
            _in("result_status", TOOL_RESULT_STATUSES, nullable=True),
        ),
    )


def _create_analysis_sources() -> None:
    op.create_table(
        "analysis_sources",
        _identity_id(),
        sa.Column("analysis_id", sa.BigInteger(), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("resolution_id", sa.BigInteger()),
        sa.Column("resolution_version_id", sa.BigInteger()),
        sa.Column("version_no", sa.Integer()),
        sa.Column("provenance", sa.String(32)),
        sa.Column("validation_status", sa.String(32)),
        sa.Column("delivered_to", postgresql.ARRAY(sa.String(16)), nullable=False),
        sa.Column("delivered_truncated", sa.Boolean(), nullable=False),
        sa.Column("similarity", sa.Numeric(5, 4)),
        sa.Column("matched_unit_type", sa.String(16)),
        sa.Column("excerpt", sa.Text()),
        sa.Column("historical_team", sa.String(255)),
        sa.Column("historical_category", sa.String(255)),
        sa.Column("historical_priority", sa.String(64)),
        sa.Column("relevance", sa.String(16)),
        sa.Column("cited", sa.Boolean(), nullable=False),
        _timestamp("created_at", nullable=False, default_now=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_sources")),
        _fk("analysis_sources", "analysis_id", "analyses", ondelete="CASCADE"),
        _fk("analysis_sources", "ticket_id", "tickets", ondelete="RESTRICT"),
        _fk("analysis_sources", "resolution_id", "ticket_resolutions", ondelete="RESTRICT"),
        _fk(
            "analysis_sources",
            "resolution_version_id",
            "ticket_resolution_versions",
            ondelete="RESTRICT",
        ),
        _check("analysis_sources", "source_kind_consistent", SOURCE_KIND_CHECK),
        _check(
            "analysis_sources",
            "matched_unit_type_valid",
            _in("matched_unit_type", ("description", "summary"), nullable=True),
        ),
        _check(
            "analysis_sources",
            "relevance_valid",
            _in("relevance", ("relevant", "not_relevant"), nullable=True),
        ),
    )
    op.create_index(
        "uq_analysis_sources_analysis_id_ticket_id",
        "analysis_sources",
        ["analysis_id", "ticket_id"],
        unique=True,
        postgresql_where=sa.text("source_kind = 'precedent'"),
    )
    op.create_index(
        "uq_analysis_sources_analysis_id_resolution_version_id",
        "analysis_sources",
        ["analysis_id", "resolution_version_id"],
        unique=True,
        postgresql_where=sa.text("source_kind = 'resolution'"),
    )


def upgrade() -> None:
    _create_analyses()
    _create_agent_runs()
    _create_tool_calls()
    _create_analysis_sources()


def downgrade() -> None:
    op.drop_table("analysis_sources")
    op.drop_table("tool_calls")
    op.drop_table("agent_runs")
    op.drop_table("analyses")
