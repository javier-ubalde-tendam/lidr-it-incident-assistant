"""Decisiones de asignación humanas (feature 002, incremento 3).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07

Esquema según specs/002-incident-assistant-mvp/data-model.md §2.7. Una decisión por análisis
(`UNIQUE`), claves externas `RESTRICT` y un *trigger* `BEFORE UPDATE OR DELETE` que hace la tabla
inmutable (FR-031). No toca ninguna tabla existente; `downgrade` elimina solo lo creado aquí.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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
COMMENT_LENGTH_CHECK = "comment IS NULL OR char_length(comment) <= 2000"
FUNCTION = "approval_decisions_immutable"
TRIGGER = "trg_approval_decisions_immutable"


def _fk(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column],
        [f"{target}.id"],
        name=op.f(f"fk_approval_decisions_{column}"),
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("analysis_id", sa.BigInteger(), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("decided_by_user_id", sa.BigInteger(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("proposed_team", sa.String(255), nullable=False),
        sa.Column("proposed_category", sa.String(255)),
        sa.Column("proposed_priority", sa.String(64)),
        sa.Column("final_team", sa.String(255)),
        sa.Column("comment", sa.Text()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_decisions")),
        sa.UniqueConstraint("analysis_id", name=op.f("uq_approval_decisions_analysis_id")),
        _fk("analysis_id", "analyses"),
        _fk("ticket_id", "tickets"),
        _fk("decided_by_user_id", "users"),
        sa.CheckConstraint(DECISION_CHECK, name=op.f("ck_approval_decisions_decision_consistent")),
        sa.CheckConstraint(COMMENT_LENGTH_CHECK, name=op.f("ck_approval_decisions_comment_length")),
    )
    op.execute(
        f"""
        CREATE FUNCTION {FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'approval_decisions es inmutable: no se permite % de decisiones', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {TRIGGER} BEFORE UPDATE OR DELETE ON approval_decisions
        FOR EACH ROW EXECUTE FUNCTION {FUNCTION}()
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TRIGGER IF EXISTS {TRIGGER} ON approval_decisions")
    op.drop_table("approval_decisions")
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}()")
