import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.support.builders import (
    insert_decision,
    seed_confirmed_resolution,
    seed_ticket,
    synthetic_decisions_table,
)
from tests.support.db_snapshot import take_snapshot


@pytest.mark.req("SC-003")
def test_snapshot_detects_row_and_sequence_changes(db_engine: Engine, db_session: Session) -> None:
    seed_ticket(db_session, "INC1")
    db_session.commit()
    before = take_snapshot(db_engine)

    assert take_snapshot(db_engine) == before
    assert before.diff(take_snapshot(db_engine)) == []

    seed_ticket(db_session, "INC2")
    db_session.commit()
    after = take_snapshot(db_engine)
    assert after != before
    assert after.diff(before) == ["table:tickets", "sequence:tickets_id_seq"]

    db_session.execute(text("DELETE FROM tickets WHERE external_id = 'INC2'"))
    db_session.commit()
    restored = take_snapshot(db_engine)
    assert restored.tables == before.tables
    assert restored.diff(before) == ["sequence:tickets_id_seq"]


@pytest.mark.req("FR-022", "SC-007")
def test_confirmed_resolutions_and_synthetic_decisions_can_be_seeded(
    db_engine: Engine, db_session: Session
) -> None:
    ticket = seed_ticket(db_session, status="in_progress")
    seed_confirmed_resolution(db_session, ticket)
    db_session.commit()

    with synthetic_decisions_table(db_engine):
        insert_decision(db_session, ticket.id)
        db_session.commit()
        with pytest.raises(IntegrityError):
            db_session.execute(text("DELETE FROM tickets WHERE id = :id"), {"id": ticket.id})
        db_session.rollback()
        assert take_snapshot(db_engine).tables["synthetic_decisions"]

    assert "synthetic_decisions" not in take_snapshot(db_engine).tables
