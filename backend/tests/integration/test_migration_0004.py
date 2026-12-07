"""Migración 0004: decisiones de asignación (T033; data-model.md §2.7; FR-031, AC-03, R-14).

Cubre aplicación y reversión sin tocar datos previos, el `CHECK` de combinaciones válidas de
decisión y equipo final, la unicidad por análisis, las claves externas `RESTRICT` y la
inmutabilidad (*trigger* `BEFORE UPDATE OR DELETE`) sobre PostgreSQL real.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.db.migrations import alembic_config, head_revision
from incident_assistant.db.models import Analysis, ApprovalDecision
from tests.conftest import DatabaseFactory
from tests.support.builders import seed_ticket, seed_user

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
FINGERPRINT = "a" * 64
TABLE = "approval_decisions"
pytestmark = pytest.mark.req("002:FR-030", "002:FR-031", "AC-03", "MVP-08", "R-14")


def assert_rejected(session: Session, constraint: str, action: Callable[[], Any]) -> None:
    with pytest.raises(IntegrityError) as failure, session.begin_nested():
        action()
        session.flush()
    diagnostics = getattr(failure.value.orig, "diag", None)
    assert getattr(diagnostics, "constraint_name", None) == constraint


def new_analysis(ticket_id: int, user_id: int) -> Analysis:
    return Analysis(
        ticket_id=ticket_id,
        requested_by_user_id=user_id,
        status="completed",
        requested_at=NOW,
        finished_at=NOW,
        execution_token=uuid.uuid4(),
        ticket_fingerprint=FINGERPRINT,
        history_fingerprint=FINGERPRINT,
        triage_status="completed",
        triage_result={"team": {"value": "Network Support"}},
        has_valid_team_proposal=True,
        investigation_status="skipped",
        config_snapshot={},
    )


class Scenario:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.user = seed_user(session)
        self.ticket = seed_ticket(session, "INC0000001")
        self.analysis = new_analysis(self.ticket.id, self.user.id)
        session.add(self.analysis)
        session.flush()

    def decision(self, **fields: Any) -> ApprovalDecision:
        values: dict[str, Any] = {
            "analysis_id": self.analysis.id,
            "ticket_id": self.ticket.id,
            "decided_by_user_id": self.user.id,
            "decided_at": NOW,
            "decision": "approved",
            "proposed_team": "Network Support",
            "proposed_category": "Red",
            "proposed_priority": "2 - High",
            "final_team": "Network Support",
            "comment": None,
        }
        return ApprovalDecision(**(values | fields))

    def save(self, **fields: Any) -> ApprovalDecision:
        row = self.decision(**fields)
        self.session.add(row)
        self.session.flush()
        return row


@pytest.fixture
def scenario(db_session: Session) -> Scenario:
    return Scenario(db_session)


# --- Aplicación y reversión ----------------------------------------------------------------


def test_0004_is_the_head_and_follows_0003() -> None:
    revision = ScriptDirectory.from_config(
        alembic_config("postgresql+psycopg://unused")
    ).get_revision("0004")

    assert revision is not None and revision.down_revision == "0003"
    assert head_revision() == "0004"


def test_upgrade_creates_the_table_and_downgrade_removes_only_it(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0003")
    before = set(inspect(engine).get_table_names())
    assert TABLE not in before

    command.upgrade(config, "0004")

    assert set(inspect(engine).get_table_names()) == before | {TABLE}
    command.downgrade(config, "0003")
    assert set(inspect(engine).get_table_names()) == before
    with engine.connect() as connection:
        functions = connection.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'approval_decisions_immutable'")
        ).scalar_one()
    assert functions == 0
    command.upgrade(config, "0004")
    assert TABLE in set(inspect(engine).get_table_names())
    engine.dispose()


def test_upgrade_and_downgrade_preserve_existing_rows(database_factory: DatabaseFactory) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0003")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tickets (source_system, external_id, short_description, "
                "description, source_status, status, source_fingerprint) "
                "VALUES ('demo', 'INC1', 'corta', 'descripción', 'Resolved', 'resolved', "
                "repeat('a', 64))"
            )
        )

    command.upgrade(config, "0004")
    command.downgrade(config, "0003")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM tickets")).scalar_one() == 1
    engine.dispose()


# --- CHECK de combinaciones decisión / equipo final -----------------------------------------


def test_valid_combinations_are_stored(scenario: Scenario) -> None:
    approved = scenario.save()
    assert approved.id is not None

    other = new_analysis(scenario.ticket.id, scenario.user.id)
    scenario.session.add(other)
    scenario.session.flush()
    modified = scenario.save(
        analysis_id=other.id, decision="modified", final_team="Service Desk", comment="Motivo"
    )
    third = new_analysis(scenario.ticket.id, scenario.user.id)
    scenario.session.add(third)
    scenario.session.flush()
    rejected = scenario.save(
        analysis_id=third.id, decision="rejected", final_team=None, comment="No procede"
    )

    assert {approved.decision, modified.decision, rejected.decision} == {
        "approved",
        "modified",
        "rejected",
    }


@pytest.mark.parametrize(
    "fields",
    [
        {"decision": "approved", "final_team": None},
        {"decision": "approved", "final_team": "Service Desk"},
        {"decision": "modified", "final_team": "Network Support", "comment": "x"},
        {"decision": "modified", "final_team": None, "comment": "x"},
        {"decision": "modified", "final_team": "Service Desk", "comment": None},
        {"decision": "modified", "final_team": "Service Desk", "comment": "   "},
        {"decision": "rejected", "final_team": "Service Desk", "comment": "x"},
        {"decision": "rejected", "final_team": None, "comment": None},
        {"decision": "rejected", "final_team": None, "comment": "     "},
        {"decision": "unknown", "final_team": "Network Support"},
    ],
    ids=[
        "approved-without-final",
        "approved-with-different-final",
        "modified-equal-to-proposed",
        "modified-without-final",
        "modified-without-comment",
        "modified-blank-comment",
        "rejected-with-final",
        "rejected-without-comment",
        "rejected-blank-comment",
        "unknown-decision",
    ],
)
def test_invalid_combinations_are_rejected_by_the_database(
    scenario: Scenario, fields: dict[str, Any]
) -> None:
    assert_rejected(
        scenario.session,
        "ck_approval_decisions_decision_consistent",
        lambda: scenario.save(**fields),
    )


def test_approval_comment_is_optional_and_proposed_team_is_required(scenario: Scenario) -> None:
    assert scenario.save(comment=None).comment is None

    other = new_analysis(scenario.ticket.id, scenario.user.id)
    scenario.session.add(other)
    scenario.session.flush()
    with pytest.raises(IntegrityError), scenario.session.begin_nested():
        scenario.save(analysis_id=other.id, proposed_team=None)


def test_comment_length_is_limited_to_2000_characters(scenario: Scenario) -> None:
    assert_rejected(
        scenario.session,
        "ck_approval_decisions_comment_length",
        lambda: scenario.save(comment="x" * 2001),
    )


# --- Unicidad y claves externas --------------------------------------------------------------


def test_only_one_decision_per_analysis(scenario: Scenario) -> None:
    scenario.save()

    assert_rejected(
        scenario.session,
        "uq_approval_decisions_analysis_id",
        lambda: scenario.save(decision="rejected", final_team=None, comment="Otra"),
    )


def foreign_key_actions(engine: Engine) -> dict[str, str]:
    return {
        fk["constrained_columns"][0]: str((fk.get("options") or {}).get("ondelete"))
        for fk in inspect(engine).get_foreign_keys(TABLE)
    }


def test_foreign_keys_are_restrict(db_engine: Engine) -> None:
    assert foreign_key_actions(db_engine) == {
        "analysis_id": "RESTRICT",
        "ticket_id": "RESTRICT",
        "decided_by_user_id": "RESTRICT",
    }


def test_analysis_ticket_and_user_with_a_decision_cannot_be_deleted(scenario: Scenario) -> None:
    scenario.save()

    for table, identifier in (
        ("analyses", scenario.analysis.id),
        ("tickets", scenario.ticket.id),
        ("users", scenario.user.id),
    ):
        with pytest.raises(IntegrityError), scenario.session.begin_nested():
            scenario.session.execute(
                text(f"DELETE FROM {table} WHERE id = :id"), {"id": identifier}
            )


def test_references_must_exist(scenario: Scenario) -> None:
    for field in ("analysis_id", "ticket_id", "decided_by_user_id"):
        with pytest.raises(IntegrityError), scenario.session.begin_nested():
            scenario.save(**{field: 999_999})


# --- Inmutabilidad -----------------------------------------------------------------------------


def test_update_is_rejected_by_the_immutability_trigger(scenario: Scenario) -> None:
    row = scenario.save()

    with pytest.raises(DBAPIError) as failure, scenario.session.begin_nested():
        scenario.session.execute(
            text("UPDATE approval_decisions SET comment = 'cambiado' WHERE id = :id"),
            {"id": row.id},
        )
    assert "inmutable" in str(failure.value.orig).lower()


def test_delete_is_rejected_by_the_immutability_trigger(scenario: Scenario) -> None:
    row = scenario.save()

    with pytest.raises(DBAPIError) as failure, scenario.session.begin_nested():
        scenario.session.execute(
            text("DELETE FROM approval_decisions WHERE id = :id"), {"id": row.id}
        )
    assert "inmutable" in str(failure.value.orig).lower()
    count = scenario.session.execute(text("SELECT count(*) FROM approval_decisions")).scalar_one()
    assert count == 1


def test_a_no_op_update_is_also_rejected(scenario: Scenario) -> None:
    row = scenario.save()

    with pytest.raises(DBAPIError), scenario.session.begin_nested():
        scenario.session.execute(
            text("UPDATE approval_decisions SET decision = decision WHERE id = :id"),
            {"id": row.id},
        )
