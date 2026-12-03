"""`SET LOCAL statement_timeout` sobre PostgreSQL real (T017; R-05, FR-043).

Las consultas de herramientas y contexto reciben `min(TOOL_DB_TIMEOUT_SECONDS, restante)`; una
consulta lenta se cancela de verdad en la base de datos y el error es identificable.
"""

import time

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from incident_assistant.db.session import apply_statement_timeout, is_statement_timeout

pytestmark = pytest.mark.req("002:FR-009", "002:FR-043", "002:R-05")


def configured_seconds(session: Session) -> float:
    value = session.scalar(
        text("SELECT extract(epoch FROM current_setting('statement_timeout')::interval)")
    )
    assert value is not None
    return float(value)


def test_a_slow_query_is_cancelled_by_the_database_within_the_timeout(db_engine: Engine) -> None:
    with Session(db_engine) as session, session.begin():
        apply_statement_timeout(session, 0.3)
        started = time.monotonic()

        with pytest.raises(OperationalError) as raised, session.begin_nested():
            session.execute(text("SELECT pg_sleep(5)"))

    assert time.monotonic() - started < 2
    assert is_statement_timeout(raised.value)


def test_a_fast_query_runs_normally_under_the_timeout(db_engine: Engine) -> None:
    with Session(db_engine) as session, session.begin():
        apply_statement_timeout(session, 2)

        assert session.scalar(text("SELECT 41 + 1")) == 42


def test_the_timeout_is_applied_in_milliseconds_and_only_to_the_current_transaction(
    db_engine: Engine,
) -> None:
    with Session(db_engine) as session:
        with session.begin():
            default = configured_seconds(session)
            apply_statement_timeout(session, 1.5)
            assert configured_seconds(session) == 1.5
        with session.begin():
            assert configured_seconds(session) == default


def test_a_fraction_below_one_millisecond_is_rounded_up_never_to_unlimited(
    db_engine: Engine,
) -> None:
    with Session(db_engine) as session, session.begin():
        apply_statement_timeout(session, 0.0001)

        assert configured_seconds(session) == 0.001


@pytest.mark.parametrize("seconds", [0, -2])
def test_without_budget_no_query_may_start(db_engine: Engine, seconds: float) -> None:
    with Session(db_engine) as session, session.begin():
        with pytest.raises(ValueError, match="positivo"):
            apply_statement_timeout(session, seconds)
        assert configured_seconds(session) != 0.001


def test_other_database_errors_are_not_reported_as_timeouts(db_engine: Engine) -> None:
    with (
        Session(db_engine) as session,
        session.begin(),
        pytest.raises(DBAPIError) as raised,
        session.begin_nested(),
    ):
        session.execute(text("SELECT 1 / 0"))

    assert not is_statement_timeout(raised.value)
