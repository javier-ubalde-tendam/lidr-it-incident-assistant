"""Resoluciones confirmadas por técnico (feature 002, incremento 4).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08

Esquema según specs/002-incident-assistant-mvp/data-model.md §3.1–§3.2: columnas `steps_text`,
`references_text`, `created_by_user_id` (FK `RESTRICT` a `users`) y `change_reason` en
`ticket_resolution_versions`, e índice único parcial `uq_ticket_resolutions_one_confirmed`
(máximo una resolución `technician_confirmed` por ticket, FR-035).

Las resoluciones existentes no se modifican: las columnas nuevas quedan nulas y los `content_hash`
de las importadas se conservan. Si ya hubiera más de una resolución `technician_confirmed` en algún
ticket, la migración se detiene con un error explícito **antes** de crear nada y no elimina,
fusiona ni modifica esas filas. `downgrade` elimina solo lo creado aquí.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VERSIONS = "ticket_resolution_versions"
ONE_CONFIRMED_INDEX = "uq_ticket_resolutions_one_confirmed"
AUTHOR_FK = "fk_ticket_resolution_versions_created_by_user_id"
CHANGE_REASON_MAX_LENGTH = 500


def _require_at_most_one_confirmed_per_ticket() -> None:
    tickets = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM (SELECT ticket_id FROM ticket_resolutions "
                "WHERE provenance = 'technician_confirmed' GROUP BY ticket_id "
                "HAVING count(*) > 1) AS duplicated"
            )
        )
        .scalar_one()
    )
    if tickets:
        raise RuntimeError(
            f"No se puede crear {ONE_CONFIRMED_INDEX}: {tickets} ticket(s) tienen más de una "
            "resolución technician_confirmed. La migración no elimina ni fusiona resoluciones: "
            "revísalas manualmente (FR-035: una confirmada por ticket, las correcciones son "
            "versiones) antes de migrar."
        )


def upgrade() -> None:
    _require_at_most_one_confirmed_per_ticket()
    op.add_column(VERSIONS, sa.Column("steps_text", sa.Text(), nullable=True))
    op.add_column(VERSIONS, sa.Column("references_text", sa.Text(), nullable=True))
    op.add_column(VERSIONS, sa.Column("created_by_user_id", sa.BigInteger(), nullable=True))
    op.add_column(
        VERSIONS,
        sa.Column("change_reason", sa.String(CHANGE_REASON_MAX_LENGTH), nullable=True),
    )
    op.create_foreign_key(
        op.f(AUTHOR_FK),
        VERSIONS,
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        ONE_CONFIRMED_INDEX,
        "ticket_resolutions",
        ["ticket_id"],
        unique=True,
        postgresql_where=sa.text("provenance = 'technician_confirmed'"),
    )


def downgrade() -> None:
    op.drop_index(ONE_CONFIRMED_INDEX, table_name="ticket_resolutions")
    op.drop_constraint(AUTHOR_FK, VERSIONS, type_="foreignkey")
    op.drop_column(VERSIONS, "change_reason")
    op.drop_column(VERSIONS, "created_by_user_id")
    op.drop_column(VERSIONS, "references_text")
    op.drop_column(VERSIONS, "steps_text")
