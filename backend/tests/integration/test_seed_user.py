"""Helpers de usuarios para las pruebas de 001 tras la FK de usuarios (T005; D-15)."""

import pytest
from sqlalchemy.orm import Session

from incident_assistant.db.models import User
from tests.support.builders import ensure_user, seed_confirmed_resolution, seed_ticket, seed_user


@pytest.mark.req("002:FR-002", "MVP-15")
def test_seed_user_creates_distinct_active_users(db_session: Session) -> None:
    first = seed_user(db_session, "ana.tecnica")
    second = seed_user(db_session, "luis.tecnico")

    assert first.id != second.id
    assert (first.is_active, first.deactivated_at) == (True, None)
    assert first.password_hash.startswith("scrypt$")


@pytest.mark.req("002:FR-002", "MVP-15")
def test_ensure_user_creates_with_the_requested_id_and_reuses_it(db_session: Session) -> None:
    created = ensure_user(db_session, 7)
    reused = ensure_user(db_session, 7)

    assert created.id == reused.id == 7
    assert db_session.query(User).count() == 1


@pytest.mark.req("002:FR-002", "MVP-15")
def test_users_seeded_afterwards_never_collide_with_explicit_ids(db_session: Session) -> None:
    ensure_user(db_session, 3)

    later = seed_user(db_session, "otro.usuario")

    assert later.id == 4


@pytest.mark.req("002:FR-002", "MVP-15")
def test_seeding_a_confirmed_resolution_creates_or_reuses_its_user(db_session: Session) -> None:
    ticket = seed_ticket(db_session)
    other = seed_ticket(db_session, "INC0000002")

    first = seed_confirmed_resolution(db_session, ticket)
    second = seed_confirmed_resolution(db_session, other, confirmed_by_user_id=1)
    third = seed_confirmed_resolution(
        db_session, seed_ticket(db_session, "INC0000003"), confirmed_by_user_id=5
    )

    assert (first.confirmed_by_user_id, second.confirmed_by_user_id) == (1, 1)
    assert third.confirmed_by_user_id == 5
    assert sorted(user.id for user in db_session.query(User)) == [1, 5]
