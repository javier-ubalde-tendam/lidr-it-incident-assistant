"""Migración 0002: usuarios, sesiones y FK de las resoluciones confirmadas (T004).

Cita `data-model.md` `users.*`, `user_sessions.*` y `ticket_resolutions.confirmed_by_user_id`
(§3.1): la migración es reversible y falla con un mensaje explícito si existen resoluciones
`technician_confirmed` huérfanas.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.db.migrations import alembic_config
from incident_assistant.db.models import TicketResolution, User, UserSession
from tests.conftest import DatabaseFactory
from tests.support.builders import seed_imported_resolution, seed_ticket

NEW_TABLES = {"users", "user_sessions"}
FK_NAME = "fk_ticket_resolutions_confirmed_by_user_id"
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
TOKEN_HASH = "a" * 64
PASSWORD_HASH = "scrypt$131072$8$1$c2FsdA$aGFzaA"


def new_user(username: str = "ana.tecnica", **fields: Any) -> User:
    values: dict[str, Any] = {
        "username": username,
        "display_name": "Ana Técnica",
        "password_hash": PASSWORD_HASH,
    }
    return User(**(values | fields))


def assert_rejected(session: Session, constraint: str, action: Callable[[], Any]) -> None:
    """Ejecuta `action` en un SAVEPOINT y comprueba que la BD lo rechaza con esa restricción."""
    with pytest.raises(IntegrityError) as failure, session.begin_nested():
        action()
        session.flush()
    diagnostics = getattr(failure.value.orig, "diag", None)
    assert getattr(diagnostics, "constraint_name", None) == constraint


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def foreign_keys(engine: Engine, table: str) -> dict[str, dict[str, Any]]:
    return {fk["name"]: dict(fk) for fk in inspect(engine).get_foreign_keys(table)}


# --- Aplicación y reversión ----------------------------------------------------------------


@pytest.mark.req("002:FR-001", "002:FR-002", "MVP-15")
def test_0002_follows_0001() -> None:
    script = ScriptDirectory.from_config(alembic_config("postgresql+psycopg://unused"))
    revision = script.get_revision("0002")

    assert revision is not None and revision.down_revision == "0001"


@pytest.mark.req("002:FR-001", "002:FR-002", "MVP-15")
def test_upgrade_creates_the_user_tables_and_the_foreign_key_and_downgrade_removes_them(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0001")
    assert not NEW_TABLES & table_names(engine)
    assert FK_NAME not in foreign_keys(engine, "ticket_resolutions")

    command.upgrade(config, "0002")

    assert table_names(engine) >= NEW_TABLES
    fk = foreign_keys(engine, "ticket_resolutions")[FK_NAME]
    assert (fk["referred_table"], fk["referred_columns"]) == ("users", ["id"])
    assert fk["options"]["ondelete"] == "RESTRICT"
    assert foreign_keys(engine, "user_sessions")["fk_user_sessions_user_id"]["options"] == {
        "ondelete": "CASCADE"
    }

    command.downgrade(config, "0001")

    assert not NEW_TABLES & table_names(engine)
    assert FK_NAME not in foreign_keys(engine, "ticket_resolutions")
    command.upgrade(config, "0002")
    assert table_names(engine) >= NEW_TABLES
    engine.dispose()


def insert_confirmed_resolution(engine: Engine) -> None:
    """Resolución `technician_confirmed` en el esquema 0001 (aún sin FK ni usuarios)."""
    with engine.begin() as connection:
        ticket_id = connection.execute(
            text(
                "INSERT INTO tickets (source_system, external_id, short_description, "
                "description, source_status, status, source_fingerprint) "
                "VALUES ('demo', 'INC1', 'corta', 'descripción', 'Resolved', 'resolved', "
                "repeat('a', 64)) RETURNING id"
            )
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO ticket_resolutions (ticket_id, provenance, validation_status, "
                "confirmed_by_user_id, confirmed_at) VALUES (:ticket_id, 'technician_confirmed', "
                "'technician_confirmed', 7, now())"
            ),
            {"ticket_id": ticket_id},
        )


@pytest.mark.req("002:FR-002", "MVP-15")
def test_upgrade_fails_explicitly_and_changes_nothing_with_orphan_confirmed_resolutions(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0001")
    insert_confirmed_resolution(engine)

    with pytest.raises(RuntimeError) as failure:
        command.upgrade(config, "0002")

    message = str(failure.value)
    assert "technician_confirmed" in message and "confirmed_by_user_id" in message
    assert not NEW_TABLES & table_names(engine)
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert revision == "0001"
    engine.dispose()


# --- Restricciones de la BD migrada --------------------------------------------------------


@pytest.mark.req("002:FR-001", "MVP-15")
@pytest.mark.parametrize(
    "username",
    ["Ana.Tecnica", "ab", "con espacio", "ñandú"],
    ids=["uppercase", "too-short", "space", "non-ascii"],
)
def test_username_must_be_lowercase_and_at_least_3_allowed_characters(
    db_session: Session, username: str
) -> None:
    assert_rejected(
        db_session, "ck_users_username_format", lambda: db_session.add(new_user(username))
    )


@pytest.mark.req("002:FR-001", "MVP-15")
def test_valid_usernames_are_accepted_and_unique(db_session: Session) -> None:
    db_session.add_all([new_user("a.b-c_9"), new_user("x" * 64)])
    db_session.flush()

    assert_rejected(db_session, "uq_users_username", lambda: db_session.add(new_user("a.b-c_9")))


@pytest.mark.req("002:FR-001", "MVP-15")
def test_display_name_cannot_be_blank(db_session: Session) -> None:
    assert_rejected(
        db_session,
        "ck_users_display_name_not_blank",
        lambda: db_session.add(new_user(display_name="   ")),
    )


@pytest.mark.req("002:FR-001", "002:FR-004", "MVP-15")
def test_a_user_is_active_exactly_when_it_has_no_deactivation_instant(
    db_session: Session,
) -> None:
    active = new_user("activa")
    inactive = new_user("inactiva", is_active=False, deactivated_at=NOW)
    db_session.add_all([active, inactive])
    db_session.flush()

    assert (active.is_active, active.deactivated_at) == (True, None)
    assert_rejected(
        db_session,
        "ck_users_deactivated_consistent",
        lambda: db_session.add(new_user("a1", deactivated_at=NOW)),
    )
    assert_rejected(
        db_session,
        "ck_users_deactivated_consistent",
        lambda: db_session.add(new_user("a2", is_active=False)),
    )


@pytest.mark.req("002:FR-001", "MVP-15")
def test_user_timestamps_default_to_the_database_clock(db_session: Session) -> None:
    user = new_user()
    db_session.add(user)
    db_session.flush()
    db_session.refresh(user)

    assert user.created_at is not None and user.updated_at is not None
    assert user.password_hash == PASSWORD_HASH


def new_session(user: User, token_hash: str = TOKEN_HASH, **fields: Any) -> UserSession:
    values: dict[str, Any] = {
        "user_id": user.id,
        "token_hash": token_hash,
        "created_at": NOW,
        "expires_at": NOW + timedelta(minutes=480),
    }
    return UserSession(**(values | fields))


@pytest.mark.req("002:FR-001", "MVP-15")
def test_session_token_hash_is_unique_and_expiry_must_follow_creation(
    db_session: Session,
) -> None:
    user = new_user()
    db_session.add(user)
    db_session.flush()
    db_session.add(new_session(user))
    db_session.flush()

    assert_rejected(
        db_session, "uq_user_sessions_token_hash", lambda: db_session.add(new_session(user))
    )
    assert_rejected(
        db_session,
        "ck_user_sessions_expires_after_created",
        lambda: db_session.add(new_session(user, "b" * 64, expires_at=NOW)),
    )


@pytest.mark.req("002:FR-001", "MVP-15")
def test_sessions_are_deleted_with_their_user_and_require_an_existing_user(
    db_session: Session,
) -> None:
    user = new_user()
    db_session.add(user)
    db_session.flush()
    db_session.add(new_session(user))
    db_session.flush()

    db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})

    assert db_session.scalar(text("SELECT count(*) FROM user_sessions")) == 0
    assert_rejected(
        db_session,
        "fk_user_sessions_user_id",
        lambda: db_session.add(new_session(user, user_id=999_999)),
    )


@pytest.mark.req("002:FR-001", "MVP-15")
def test_user_sessions_are_indexed_by_user(db_engine: Engine) -> None:
    indexes = {
        index["name"]: index["column_names"]
        for index in inspect(db_engine).get_indexes("user_sessions")
    }

    assert indexes["ix_user_sessions_user_id"] == ["user_id"]


@pytest.mark.req("002:FR-002", "MVP-15")
def test_a_confirmed_resolution_requires_an_existing_user_and_blocks_its_deletion(
    db_session: Session,
) -> None:
    ticket = seed_ticket(db_session)
    user = new_user()
    db_session.add(user)
    db_session.flush()
    resolution_values: dict[str, Any] = {
        "ticket_id": ticket.id,
        "provenance": "technician_confirmed",
        "validation_status": "technician_confirmed",
        "confirmed_at": NOW,
    }

    assert_rejected(
        db_session,
        FK_NAME,
        lambda: db_session.add(TicketResolution(confirmed_by_user_id=999_999, **resolution_values)),
    )
    db_session.add(TicketResolution(confirmed_by_user_id=user.id, **resolution_values))
    db_session.flush()
    assert_rejected(
        db_session,
        FK_NAME,
        lambda: db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id}),
    )


@pytest.mark.req("002:FR-002", "MVP-15")
def test_imported_resolutions_remain_valid_without_any_user(db_session: Session) -> None:
    ticket = seed_ticket(db_session)

    resolution = seed_imported_resolution(db_session, ticket)

    assert resolution.confirmed_by_user_id is None
