from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from incident_assistant.db.base import Base

DECISIONS = ("approved", "modified", "rejected")
COMMENT_MAX_LENGTH = 2000

DECISION_CHECK = """(
    decision = 'approved'
    AND final_team IS NOT NULL
    AND final_team = proposed_team
) OR (
    decision = 'modified'
    AND final_team IS NOT NULL
    AND final_team <> proposed_team
    AND btrim(coalesce(comment, '')) <> ''
) OR (
    decision = 'rejected'
    AND final_team IS NULL
    AND btrim(coalesce(comment, '')) <> ''
)"""
COMMENT_LENGTH_CHECK = f"comment IS NULL OR char_length(comment) <= {COMMENT_MAX_LENGTH}"


class ApprovalDecision(Base):
    """data-model.md §2.7 — decisión humana sobre la propuesta de equipo; inmutable (FR-031).

    Una única decisión por análisis (`UNIQUE`). La inmutabilidad la garantiza un *trigger*
    `BEFORE UPDATE OR DELETE` creado por la migración 0004. La pertenencia al catálogo vigente se
    valida en `ApprovalService`, porque depende de otras tablas.
    """

    __tablename__ = "approval_decisions"
    __table_args__ = (
        UniqueConstraint("analysis_id", name="uq_approval_decisions_analysis_id"),
        CheckConstraint(DECISION_CHECK, name="decision_consistent"),
        CheckConstraint(COMMENT_LENGTH_CHECK, name="comment_length"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    analysis_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("analyses.id", ondelete="RESTRICT")
    )
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="RESTRICT")
    )
    decided_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime]
    decision: Mapped[str] = mapped_column(String(16))
    proposed_team: Mapped[str] = mapped_column(String(255))
    proposed_category: Mapped[str | None] = mapped_column(String(255))
    proposed_priority: Mapped[str | None] = mapped_column(String(64))
    final_team: Mapped[str | None] = mapped_column(String(255))
    comment: Mapped[str | None] = mapped_column(Text)
