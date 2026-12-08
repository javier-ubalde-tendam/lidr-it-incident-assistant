"""Migración 0005: resoluciones confirmadas por técnico (T039; data-model.md §3.1–§3.2; R-14, R-15).

Cubre aplicación y reversión sobre PostgreSQL real: columnas nuevas de las versiones, índice único
parcial de una confirmada por ticket, FK `RESTRICT` del autor de versión, *hashes* de las
resoluciones importadas intactos y fallo explícito —sin alterar nada— ante datos preexistentes
incompatibles (más de una `technician_confirmed` por ticket).
"""

from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.db.migrations import alembic_config, head_revision
from tests.conftest import DatabaseFactory
from tests.support.builders import seed_confirmed_resolution, seed_ticket, seed_user

pytestmark = pytest.mark.req("002:FR-033", "002:FR-034", "002:FR-035", "KB-06", "R-14", "R-15")

NEW_COLUMNS = {"steps_text", "references_text", "created_by_user_id", "change_reason"}
ONE_CONFIRMED_INDEX = "uq_ticket_resolutions_one_confirmed"
AUTHOR_FK = "fk_ticket_resolution_versions_created_by_user_id"


def version_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("ticket_resolution_versions")}


def resolution_indexes(engine: Engine) -> dict[str, Any]:
    return {index["name"]: index for index in inspect(engine).get_indexes("ticket_resolutions")}


def current_revision(engine: Engine) -> str:
    with engine.connect() as connection:
        return str(connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one())


def insert_ticket(engine: Engine, external_id: str) -> int:
    with engine.begin() as connection:
        return int(
            connection.execute(
                text(
                    "INSERT INTO tickets (source_system, external_id, short_description, "
                    "description, source_status, status, source_fingerprint) VALUES ('demo', "
                    ":external_id, 'corta', 'descripción', 'Open', 'new', repeat('a', 64)) "
                    "RETURNING id"
                ),
                {"external_id": external_id},
            ).scalar_one()
        )


def insert_user(engine: Engine) -> int:
    with engine.begin() as connection:
        return int(
            connection.execute(
                text(
                    "INSERT INTO users (username, display_name, password_hash, is_active) "
                    "VALUES ('ana.tecnica', 'Ana', 'scrypt$x', true) RETURNING id"
                )
            ).scalar_one()
        )


def insert_resolution(engine: Engine, ticket_id: int, *, confirmed_by: int | None) -> int:
    """Resolución con su versión vigente; `confirmed_by=None` ⇒ importada."""
    with engine.begin() as connection:
        if confirmed_by is None:
            resolution_id = connection.execute(
                text(
                    "INSERT INTO ticket_resolutions (ticket_id, provenance, validation_status, "
                    "source_system, external_id) VALUES (:ticket_id, 'imported', "
                    "'not_validated_by_technician', 'demo', 'RES-' || :ticket_id) RETURNING id"
                ),
                {"ticket_id": ticket_id},
            ).scalar_one()
        else:
            resolution_id = connection.execute(
                text(
                    "INSERT INTO ticket_resolutions (ticket_id, provenance, validation_status, "
                    "confirmed_by_user_id, confirmed_at) VALUES (:ticket_id, "
                    "'technician_confirmed', 'technician_confirmed', :user_id, now()) RETURNING id"
                ),
                {"ticket_id": ticket_id, "user_id": confirmed_by},
            ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO ticket_resolution_versions (resolution_id, version_no, "
                "solution_text, content_hash, is_current) VALUES (:id, 1, 'Reiniciar', "
                "repeat('b', 64), true)"
            ),
            {"id": resolution_id},
        )
        return int(resolution_id)


def version_rows(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT id, resolution_id, version_no, solution_text, content_hash, "
                    "is_current FROM ticket_resolution_versions ORDER BY id"
                )
            )
        ]


# --- Aplicación y reversión ----------------------------------------------------------------


def test_0005_is_the_head_and_follows_0004() -> None:
    revision = ScriptDirectory.from_config(
        alembic_config("postgresql+psycopg://unused")
    ).get_revision("0005")

    assert revision is not None and revision.down_revision == "0004"
    assert head_revision() == "0005"


def test_upgrade_adds_columns_and_index_and_downgrade_removes_only_them(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0004")
    before = version_columns(engine)
    assert not NEW_COLUMNS & before
    assert ONE_CONFIRMED_INDEX not in resolution_indexes(engine)

    command.upgrade(config, "0005")

    assert version_columns(engine) == before | NEW_COLUMNS
    index = resolution_indexes(engine)[ONE_CONFIRMED_INDEX]
    assert index["unique"] and index["column_names"] == ["ticket_id"]
    assert "technician_confirmed" in str(index["dialect_options"]["postgresql_where"])
    command.downgrade(config, "0004")
    assert version_columns(engine) == before
    assert ONE_CONFIRMED_INDEX not in resolution_indexes(engine)
    command.upgrade(config, "0005")
    assert current_revision(engine) == "0005"
    engine.dispose()


def test_upgrade_and_downgrade_preserve_imported_resolutions_and_their_hashes(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0004")
    user_id = insert_user(engine)
    insert_resolution(engine, insert_ticket(engine, "INC1"), confirmed_by=None)
    insert_resolution(engine, insert_ticket(engine, "INC2"), confirmed_by=user_id)
    before = version_rows(engine)

    command.upgrade(config, "0005")
    after_upgrade = version_rows(engine)
    with engine.connect() as connection:
        new_values = connection.execute(
            text(
                "SELECT count(*) FROM ticket_resolution_versions WHERE steps_text IS NOT NULL "
                "OR references_text IS NOT NULL OR created_by_user_id IS NOT NULL "
                "OR change_reason IS NOT NULL"
            )
        ).scalar_one()
    command.downgrade(config, "0004")

    assert after_upgrade == before
    assert new_values == 0
    assert version_rows(engine) == before
    engine.dispose()


def test_upgrade_fails_explicitly_and_changes_nothing_with_two_confirmed_on_one_ticket(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0004")
    user_id = insert_user(engine)
    ticket_id = insert_ticket(engine, "INC1")
    insert_resolution(engine, ticket_id, confirmed_by=user_id)
    insert_resolution(engine, ticket_id, confirmed_by=user_id)
    before = version_rows(engine)

    with pytest.raises(RuntimeError) as failure:
        command.upgrade(config, "0005")

    message = str(failure.value)
    assert "technician_confirmed" in message and "1 ticket" in message
    assert "Reiniciar" not in message
    assert current_revision(engine) == "0004"
    assert not NEW_COLUMNS & version_columns(engine)
    assert ONE_CONFIRMED_INDEX not in resolution_indexes(engine)
    assert version_rows(engine) == before
    with engine.connect() as connection:
        confirmed = connection.execute(
            text(
                "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'"
            )
        ).scalar_one()
    assert confirmed == 2
    engine.dispose()


# --- Restricciones de la BD migrada --------------------------------------------------------


def test_a_second_confirmed_resolution_on_the_same_ticket_is_rejected(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    seed_confirmed_resolution(db_session, ticket)

    with pytest.raises(IntegrityError) as failure, db_session.begin_nested():
        seed_confirmed_resolution(db_session, ticket, solution_text="Otra confirmación")
    diagnostics = getattr(failure.value.orig, "diag", None)
    assert getattr(diagnostics, "constraint_name", None) == ONE_CONFIRMED_INDEX


def test_confirmed_resolutions_on_distinct_tickets_and_imported_ones_coexist(
    db_session: Session,
) -> None:
    first, second = seed_ticket(db_session), seed_ticket(db_session, "INC0000002")
    seed_confirmed_resolution(db_session, first)
    seed_confirmed_resolution(db_session, second)
    db_session.flush()

    count = db_session.execute(
        text("SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'")
    ).scalar_one()
    assert count == 2


def test_version_author_is_a_restrict_foreign_key_to_users(
    db_engine: Engine, db_session: Session
) -> None:
    keys = {
        fk["name"]: (fk["referred_table"], (fk.get("options") or {}).get("ondelete"))
        for fk in inspect(db_engine).get_foreign_keys("ticket_resolution_versions")
    }
    assert keys[AUTHOR_FK] == ("users", "RESTRICT")

    user = seed_user(db_session)
    resolution = seed_confirmed_resolution(
        db_session, seed_ticket(db_session), confirmed_by_user_id=user.id
    )
    db_session.execute(
        text(
            "UPDATE ticket_resolution_versions SET created_by_user_id = :user "
            "WHERE resolution_id = :id"
        ),
        {"user": user.id, "id": resolution.id},
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})


def test_change_reason_is_limited_to_500_characters(db_session: Session) -> None:
    resolution = seed_confirmed_resolution(db_session, seed_ticket(db_session))

    with pytest.raises(DataError), db_session.begin_nested():
        db_session.execute(
            text(
                "UPDATE ticket_resolution_versions SET change_reason = repeat('x', 501) "
                "WHERE resolution_id = :id"
            ),
            {"id": resolution.id},
        )
