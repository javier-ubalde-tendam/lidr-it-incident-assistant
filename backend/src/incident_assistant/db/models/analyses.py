import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from incident_assistant.db.base import Base, in_values

ANALYSIS_STATUSES = ("running", "completed", "partially_completed", "limit_reached", "failed")
STAGE_STATUSES = ("pending", "running", "completed", "limit_reached", "failed", "skipped")
EVIDENCE_SITUATIONS = (
    "relevant_with_resolutions",
    "no_results",
    "insufficient_relevance",
    "relevant_without_resolutions",
    "search_failed",
)
AGENTS = ("triage", "investigator")
REASONING_EFFORTS = ("none", "low", "medium", "high")
# `unknown` evita guardar literalmente un nombre arbitrario pedido por el modelo (FR-015).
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
SOURCE_KIND_PRECEDENT = "precedent"
SOURCE_KIND_RESOLUTION = "resolution"
MATCHED_UNIT_TYPES = ("description", "summary")
RELEVANCE_VALUES = ("relevant", "not_relevant")

SOURCE_KIND_CHECK = f"""(
    source_kind = '{SOURCE_KIND_PRECEDENT}'
    AND resolution_version_id IS NULL
    AND resolution_id IS NULL
) OR (
    source_kind = '{SOURCE_KIND_RESOLUTION}'
    AND resolution_version_id IS NOT NULL
    AND resolution_id IS NOT NULL
    AND version_no IS NOT NULL
    AND provenance IS NOT NULL
)"""


def _optional_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IS NULL OR {in_values(column, values)}"


class Analysis(Base):
    """data-model.md §2.3 — análisis de un ticket; los resultados validados viven solo aquí."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint(in_values("status", ANALYSIS_STATUSES), name="status_valid"),
        CheckConstraint(in_values("triage_status", STAGE_STATUSES), name="triage_status_valid"),
        CheckConstraint(
            in_values("investigation_status", STAGE_STATUSES), name="investigation_status_valid"
        ),
        CheckConstraint(
            _optional_in("evidence_situation", EVIDENCE_SITUATIONS),
            name="evidence_situation_valid",
        ),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished_consistent"),
        CheckConstraint(
            "triage_result IS NULL OR triage_status = 'completed'",
            name="triage_result_requires_completed",
        ),
        CheckConstraint(
            "investigation_result IS NULL OR investigation_status = 'completed'",
            name="investigation_result_requires_completed",
        ),
        CheckConstraint(
            "evidence_situation IS NULL OR investigation_status = 'completed'",
            name="evidence_situation_requires_completed",
        ),
        CheckConstraint(
            "NOT has_valid_team_proposal OR triage_status = 'completed'",
            name="team_proposal_requires_triage",
        ),
        Index(
            "uq_analyses_running_per_ticket",
            "ticket_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
        Index("ix_analyses_ticket_id_requested_at", "ticket_id", text("requested_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="RESTRICT")
    )
    requested_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(24))
    status_reason: Mapped[str | None] = mapped_column(String(64))
    requested_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    execution_token: Mapped[uuid.UUID] = mapped_column(Uuid)
    ticket_fingerprint: Mapped[str] = mapped_column(CHAR(64))
    history_fingerprint: Mapped[str] = mapped_column(CHAR(64))
    catalog_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    triage_status: Mapped[str] = mapped_column(String(16))
    triage_reason: Mapped[str | None] = mapped_column(String(64))
    triage_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    has_valid_team_proposal: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    investigation_status: Mapped[str] = mapped_column(String(16))
    investigation_reason: Mapped[str | None] = mapped_column(String(64))
    investigation_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    evidence_situation: Mapped[str | None] = mapped_column(String(32))
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))


class AgentRun(Base):
    """data-model.md §2.4 — ejecución de una etapa; los textos nunca se almacenan en la traza."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint("analysis_id", "agent", name="uq_agent_runs_analysis_id_agent"),
        CheckConstraint(in_values("agent", AGENTS), name="agent_valid"),
        CheckConstraint(in_values("status", STAGE_STATUSES), name="status_valid"),
        CheckConstraint(
            in_values("reasoning_effort", REASONING_EFFORTS), name="reasoning_effort_valid"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    analysis_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("analyses.id", ondelete="CASCADE")
    )
    agent: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    iterations: Mapped[int] = mapped_column(Integer)
    tool_calls_count: Mapped[int] = mapped_column(Integer)
    repair_attempts: Mapped[int] = mapped_column(Integer)
    model_requested: Mapped[str] = mapped_column(String(128))
    model_returned: Mapped[str | None] = mapped_column(String(128))
    reasoning_effort: Mapped[str] = mapped_column(String(16))
    prompt_version: Mapped[str] = mapped_column(String(32))
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB)
    context_composition: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    llm_calls: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    validation_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))


class ToolCall(Base):
    """data-model.md §2.5 — invocación de herramienta con argumentos validados y saneados."""

    __tablename__ = "tool_calls"
    __table_args__ = (
        UniqueConstraint("agent_run_id", "seq", name="uq_tool_calls_agent_run_id_seq"),
        CheckConstraint(in_values("tool_name", TOOL_NAMES), name="tool_name_valid"),
        CheckConstraint(in_values("outcome", TOOL_OUTCOMES), name="outcome_valid"),
        CheckConstraint(
            _optional_in("result_status", TOOL_RESULT_STATUSES), name="result_status_valid"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    agent_run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("agent_runs.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    result_status: Mapped[str | None] = mapped_column(String(16))
    result_count: Mapped[int | None] = mapped_column(Integer)
    cache_hit: Mapped[bool] = mapped_column(Boolean)
    embedding_requests: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    started_at: Mapped[datetime]
    duration_ms: Mapped[int] = mapped_column(Integer)


class AnalysisSource(Base):
    """data-model.md §2.6 — evidencia entregada al modelo y, en su caso, citada."""

    __tablename__ = "analysis_sources"
    __table_args__ = (
        CheckConstraint(SOURCE_KIND_CHECK, name="source_kind_consistent"),
        CheckConstraint(
            _optional_in("matched_unit_type", MATCHED_UNIT_TYPES), name="matched_unit_type_valid"
        ),
        CheckConstraint(_optional_in("relevance", RELEVANCE_VALUES), name="relevance_valid"),
        Index(
            "uq_analysis_sources_analysis_id_ticket_id",
            "analysis_id",
            "ticket_id",
            unique=True,
            postgresql_where=text(f"source_kind = '{SOURCE_KIND_PRECEDENT}'"),
        ),
        Index(
            "uq_analysis_sources_analysis_id_resolution_version_id",
            "analysis_id",
            "resolution_version_id",
            unique=True,
            postgresql_where=text(f"source_kind = '{SOURCE_KIND_RESOLUTION}'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    analysis_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("analyses.id", ondelete="CASCADE")
    )
    source_kind: Mapped[str] = mapped_column(String(16))
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="RESTRICT")
    )
    resolution_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ticket_resolutions.id", ondelete="RESTRICT")
    )
    resolution_version_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ticket_resolution_versions.id", ondelete="RESTRICT")
    )
    version_no: Mapped[int | None] = mapped_column(Integer)
    provenance: Mapped[str | None] = mapped_column(String(32))
    validation_status: Mapped[str | None] = mapped_column(String(32))
    delivered_to: Mapped[list[str]] = mapped_column(ARRAY(String(16)))
    delivered_truncated: Mapped[bool] = mapped_column(Boolean)
    similarity: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    matched_unit_type: Mapped[str | None] = mapped_column(String(16))
    excerpt: Mapped[str | None] = mapped_column(Text)
    historical_team: Mapped[str | None] = mapped_column(String(255))
    historical_category: Mapped[str | None] = mapped_column(String(255))
    historical_priority: Mapped[str | None] = mapped_column(String(64))
    relevance: Mapped[str | None] = mapped_column(String(16))
    cited: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
