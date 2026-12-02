"""Usuarios, sesiones y FK de las resoluciones confirmadas (feature 002, incremento 1).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02

Esquema según specs/002-incident-assistant-mvp/data-model.md §2.1, §2.2 y §3.1. La FK
`ticket_resolutions.confirmed_by_user_id → users(id)` es RESTRICT: un usuario con autoría registrada
solo se desactiva. Las sesiones son datos derivados de la identidad y se eliminan con su usuario.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONFIRMED_FK = "fk_ticket_resolutions_confirmed_by_user_id"


def _identity_id() -> sa.Column[int]:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _timestamp(name: str, *, nullable: bool = True, default_now: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.text("now()") if default_now else None,
    )


def _create_users() -> None:
    op.create_table(
        "users",
        _identity_id(),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _timestamp("created_at", nullable=False, default_now=True),
        _timestamp("updated_at", nullable=False, default_now=True),
        _timestamp("deactivated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
        sa.CheckConstraint(
            "username ~ '^[a-z0-9._-]{3,64}$'", name=op.f("ck_users_username_format")
        ),
        sa.CheckConstraint(
            "btrim(display_name) <> ''", name=op.f("ck_users_display_name_not_blank")
        ),
        sa.CheckConstraint(
            "is_active = (deactivated_at IS NULL)", name=op.f("ck_users_deactivated_consistent")
        ),
    )


def _create_user_sessions() -> None:
    op.create_table(
        "user_sessions",
        _identity_id(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        _timestamp("created_at", nullable=False, default_now=True),
        _timestamp("expires_at", nullable=False),
        _timestamp("revoked_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_user_sessions_expires_after_created")
        ),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])


def _require_no_orphan_confirmed_resolutions() -> None:
    orphans = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM ticket_resolutions r "
                "WHERE r.provenance = 'technician_confirmed' "
                "AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = r.confirmed_by_user_id)"
            )
        )
        .scalar_one()
    )
    if orphans:
        raise RuntimeError(
            f"No se puede añadir la FK ticket_resolutions.confirmed_by_user_id: existen {orphans} "
            "resoluciones technician_confirmed cuyo confirmed_by_user_id no corresponde a ningún "
            "usuario. La importación no las crea; revísalas antes de migrar."
        )


def upgrade() -> None:
    _create_users()
    _create_user_sessions()
    _require_no_orphan_confirmed_resolutions()
    op.create_foreign_key(
        op.f(CONFIRMED_FK),
        "ticket_resolutions",
        "users",
        ["confirmed_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(CONFIRMED_FK, "ticket_resolutions", type_="foreignkey")
    op.drop_table("user_sessions")
    op.drop_table("users")
