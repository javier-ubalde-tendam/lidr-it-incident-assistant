"""Migración 0003: análisis, ejecuciones de etapa, herramientas y fuentes (T015).

Cita `data-model.md` §2.3–§2.6: un análisis `running` por ticket, `CHECK` de coherencia entre
estados y resultados, `tool_name` restringido, `CHECK` y unicidades de `analysis_sources` y las
políticas `RESTRICT`/`CASCADE` de las claves externas.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.db.migrations import alembic_config, head_revision
from incident_assistant.db.models import (
    AgentRun,
    Analysis,
    AnalysisSource,
    ToolCall,
)
from tests.conftest import DatabaseFactory
from tests.support.builders import seed_imported_resolution, seed_ticket, seed_user

NEW_TABLES = {"analyses", "agent_runs", "tool_calls", "analysis_sources"}
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
FINGERPRINT = "a" * 64


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def assert_rejected(session: Session, constraint: str, action: Callable[[], Any]) -> None:
    """Ejecuta `action` en un SAVEPOINT y comprueba que la BD lo rechaza con esa restricción."""
    with pytest.raises(IntegrityError) as failure, session.begin_nested():
        action()
        session.flush()
    diagnostics = getattr(failure.value.orig, "diag", None)
    assert getattr(diagnostics, "constraint_name", None) == constraint


def new_analysis(ticket_id: int, user_id: int, **fields: Any) -> Analysis:
    values: dict[str, Any] = {
        "ticket_id": ticket_id,
        "requested_by_user_id": user_id,
        "status": "running",
        "requested_at": NOW,
        "execution_token": uuid.uuid4(),
        "ticket_fingerprint": FINGERPRINT,
        "history_fingerprint": FINGERPRINT,
        "triage_status": "pending",
        "investigation_status": "pending",
        "config_snapshot": {"triage": {"model": "gpt-6-luna"}},
    }
    return Analysis(**(values | fields))


def new_run(analysis_id: int, agent: str = "triage", **fields: Any) -> AgentRun:
    values: dict[str, Any] = {
        "analysis_id": analysis_id,
        "agent": agent,
        "status": "running",
        "started_at": NOW,
        "iterations": 0,
        "tool_calls_count": 0,
        "repair_attempts": 0,
        "model_requested": "gpt-6-luna",
        "reasoning_effort": "low",
        "prompt_version": "0123456789ab",
        "limits": {"max_iterations": 4},
        "context_composition": [],
        "llm_calls": [],
        "input_tokens": 0,
        "output_tokens": 0,
    }
    return AgentRun(**(values | fields))


def new_tool_call(run_id: int, seq: int = 1, **fields: Any) -> ToolCall:
    values: dict[str, Any] = {
        "agent_run_id": run_id,
        "seq": seq,
        "tool_name": "get_ticket",
        "outcome": "executed",
        "cache_hit": False,
        "started_at": NOW,
        "duration_ms": 12,
    }
    return ToolCall(**(values | fields))


def precedent(analysis_id: int, ticket_id: int, **fields: Any) -> AnalysisSource:
    values: dict[str, Any] = {
        "analysis_id": analysis_id,
        "source_kind": "precedent",
        "ticket_id": ticket_id,
        "delivered_to": ["triage"],
        "delivered_truncated": False,
        "cited": False,
    }
    return AnalysisSource(**(values | fields))


def resolution_source(
    analysis_id: int, ticket_id: int, resolution: int, version: int, **fields: Any
) -> AnalysisSource:
    values: dict[str, Any] = {
        "analysis_id": analysis_id,
        "source_kind": "resolution",
        "ticket_id": ticket_id,
        "resolution_id": resolution,
        "resolution_version_id": version,
        "version_no": 1,
        "provenance": "imported",
        "validation_status": "not_validated_by_technician",
        "delivered_to": ["investigator"],
        "delivered_truncated": False,
        "cited": False,
    }
    return AnalysisSource(**(values | fields))


class Scenario:
    """Ticket analizado, ticket antecedente con resolución importada y usuario solicitante."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.user = seed_user(session)
        self.ticket = seed_ticket(session, "INC0000001")
        self.other = seed_ticket(session, "INC0000002")
        self.resolution = seed_imported_resolution(session, self.other)
        version_id = session.scalar(
            text("SELECT id FROM ticket_resolution_versions WHERE resolution_id = :id"),
            {"id": self.resolution.id},
        )
        assert version_id is not None
        self.version_id: int = version_id

    def analysis(self, **fields: Any) -> Analysis:
        analysis = new_analysis(self.ticket.id, self.user.id, **fields)
        self.session.add(analysis)
        self.session.flush()
        return analysis

    def run(self, analysis: Analysis, agent: str = "triage", **fields: Any) -> AgentRun:
        run = new_run(analysis.id, agent, **fields)
        self.session.add(run)
        self.session.flush()
        return run


@pytest.fixture
def scenario(db_session: Session) -> Scenario:
    return Scenario(db_session)


def finished(**fields: Any) -> dict[str, Any]:
    return {"status": "completed", "finished_at": NOW, "duration_ms": 1500} | fields


# --- Aplicación y reversión ----------------------------------------------------------------


@pytest.mark.req("002:FR-010", "002:FR-042", "MVP-15")
def test_0003_is_the_head_and_follows_0002() -> None:
    revision = ScriptDirectory.from_config(
        alembic_config("postgresql+psycopg://unused")
    ).get_revision("0003")

    assert revision is not None and revision.down_revision == "0002"
    assert head_revision() == "0003"


@pytest.mark.req("002:FR-010", "002:FR-042", "MVP-15")
def test_upgrade_creates_the_trace_tables_and_downgrade_removes_only_them(
    database_factory: DatabaseFactory,
) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0002")
    before = table_names(engine)
    assert not NEW_TABLES & before

    command.upgrade(config, "0003")

    assert table_names(engine) >= NEW_TABLES

    command.downgrade(config, "0002")

    assert table_names(engine) == before
    command.upgrade(config, "0003")
    assert table_names(engine) >= NEW_TABLES
    engine.dispose()


@pytest.mark.req("002:FR-010", "MVP-15")
def test_upgrade_preserves_existing_rows(database_factory: DatabaseFactory) -> None:
    url = database_factory()
    config = alembic_config(url)
    engine = create_engine(url)
    command.upgrade(config, "0002")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tickets (source_system, external_id, short_description, "
                "description, source_status, status, source_fingerprint) "
                "VALUES ('demo', 'INC1', 'corta', 'descripción', 'Resolved', 'resolved', "
                "repeat('a', 64))"
            )
        )

    command.upgrade(config, "0003")
    command.downgrade(config, "0002")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM tickets")).scalar_one() == 1
    engine.dispose()


# --- analyses ------------------------------------------------------------------------------


@pytest.mark.req("002:FR-012", "MVP-15")
def test_only_one_running_analysis_per_ticket(scenario: Scenario) -> None:
    scenario.analysis()

    assert_rejected(scenario.session, "uq_analyses_running_per_ticket", lambda: scenario.analysis())


@pytest.mark.req("002:FR-012", "MVP-15")
def test_a_new_analysis_is_allowed_once_the_previous_one_is_not_running(
    scenario: Scenario,
) -> None:
    scenario.analysis(**finished(execution_token=uuid.uuid4()))
    scenario.analysis()
    other_ticket = scenario.other
    other = new_analysis(other_ticket.id, scenario.user.id)
    scenario.session.add(other)

    scenario.session.flush()

    assert other.id is not None


@pytest.mark.req("002:FR-010", "MVP-15")
@pytest.mark.parametrize(
    "fields",
    [
        {"status": "running", "finished_at": NOW},
        {"status": "completed", "finished_at": None},
        {"status": "failed", "finished_at": None},
    ],
    ids=["running-with-end", "completed-without-end", "failed-without-end"],
)
def test_finish_instant_exists_exactly_when_the_analysis_is_not_running(
    scenario: Scenario, fields: dict[str, Any]
) -> None:
    assert_rejected(
        scenario.session, "ck_analyses_finished_consistent", lambda: scenario.analysis(**fields)
    )


@pytest.mark.req("002:FR-010", "MVP-15")
def test_analysis_and_stage_statuses_are_closed_catalogs(scenario: Scenario) -> None:
    assert_rejected(
        scenario.session,
        "ck_analyses_status_valid",
        lambda: scenario.analysis(**finished(status="paused")),
    )
    assert_rejected(
        scenario.session,
        "ck_analyses_triage_status_valid",
        lambda: scenario.analysis(triage_status="done"),
    )
    assert_rejected(
        scenario.session,
        "ck_analyses_investigation_status_valid",
        lambda: scenario.analysis(investigation_status="done"),
    )
    scenario.analysis()
    for status in ("completed", "partially_completed", "limit_reached", "failed"):
        scenario.analysis(**finished(status=status))
    for stage_status in ("pending", "running", "completed", "limit_reached", "failed", "skipped"):
        scenario.analysis(**finished(triage_status=stage_status, investigation_status=stage_status))


@pytest.mark.req("002:FR-016", "MVP-15")
def test_results_require_their_stage_to_be_completed(scenario: Scenario) -> None:
    assert_rejected(
        scenario.session,
        "ck_analyses_triage_result_requires_completed",
        lambda: scenario.analysis(triage_status="failed", triage_result={"summary": "x"}),
    )
    assert_rejected(
        scenario.session,
        "ck_analyses_investigation_result_requires_completed",
        lambda: scenario.analysis(investigation_status="running", investigation_result={}),
    )
    analysis = scenario.analysis(
        triage_status="completed",
        triage_result={"summary": "x"},
        investigation_status="completed",
        investigation_result={"steps": []},
        evidence_situation="no_results",
    )
    assert analysis.id is not None


@pytest.mark.req("002:FR-024", "MVP-15")
def test_evidence_situation_requires_a_completed_investigation_and_a_known_value(
    scenario: Scenario,
) -> None:
    assert_rejected(
        scenario.session,
        "ck_analyses_evidence_situation_requires_completed",
        lambda: scenario.analysis(investigation_status="failed", evidence_situation="no_results"),
    )
    assert_rejected(
        scenario.session,
        "ck_analyses_evidence_situation_valid",
        lambda: scenario.analysis(investigation_status="completed", evidence_situation="made_up"),
    )


@pytest.mark.req("002:FR-030", "MVP-15")
def test_a_valid_team_proposal_requires_a_completed_triage(scenario: Scenario) -> None:
    assert_rejected(
        scenario.session,
        "ck_analyses_team_proposal_requires_triage",
        lambda: scenario.analysis(has_valid_team_proposal=True),
    )
    analysis = scenario.analysis(
        has_valid_team_proposal=True, triage_status="completed", triage_result={"summary": "x"}
    )
    assert analysis.has_valid_team_proposal is True


@pytest.mark.req("002:FR-010", "MVP-15")
def test_analysis_defaults_and_nullable_columns(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    scenario.session.refresh(analysis)

    assert analysis.has_valid_team_proposal is False
    assert (analysis.input_tokens, analysis.output_tokens) == (0, 0)
    assert analysis.estimated_cost_usd is None
    assert analysis.catalog_sha256 is None
    assert analysis.finished_at is None and analysis.duration_ms is None
    assert analysis.triage_result is None and analysis.investigation_result is None
    assert analysis.evidence_situation is None


@pytest.mark.req("002:FR-010", "MVP-15")
def test_analysis_requires_an_execution_token_and_config_snapshot(scenario: Scenario) -> None:
    with pytest.raises(IntegrityError), scenario.session.begin_nested():
        scenario.session.execute(
            text(
                "INSERT INTO analyses (ticket_id, requested_by_user_id, status, requested_at, "
                "ticket_fingerprint, history_fingerprint, triage_status, investigation_status, "
                "config_snapshot) VALUES (:t, :u, 'running', now(), repeat('a', 64), "
                "repeat('a', 64), 'pending', 'pending', '{}')"
            ),
            {"t": scenario.ticket.id, "u": scenario.user.id},
        )
    with pytest.raises(IntegrityError), scenario.session.begin_nested():
        scenario.session.execute(
            text(
                "INSERT INTO analyses (ticket_id, requested_by_user_id, status, requested_at, "
                "execution_token, ticket_fingerprint, history_fingerprint, triage_status, "
                "investigation_status) VALUES (:t, :u, 'running', now(), gen_random_uuid(), "
                "repeat('a', 64), repeat('a', 64), 'pending', 'pending')"
            ),
            {"t": scenario.ticket.id, "u": scenario.user.id},
        )


@pytest.mark.req("002:FR-010", "MVP-15")
def test_latest_analysis_per_ticket_is_indexed(db_engine: Engine) -> None:
    indexes = {index["name"]: index for index in inspect(db_engine).get_indexes("analyses")}

    assert indexes["ix_analyses_ticket_id_requested_at"]["column_names"] == [
        "ticket_id",
        "requested_at",
    ]
    assert indexes["uq_analyses_running_per_ticket"]["unique"]


# --- agent_runs ----------------------------------------------------------------------------


@pytest.mark.req("002:FR-042", "MVP-15")
def test_one_run_per_agent_and_analysis(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    scenario.run(analysis, "triage")
    scenario.run(analysis, "investigator")

    assert_rejected(
        scenario.session,
        "uq_agent_runs_analysis_id_agent",
        lambda: scenario.run(analysis, "triage"),
    )


@pytest.mark.req("002:FR-042", "MVP-15")
def test_agent_run_catalogs_are_closed(scenario: Scenario) -> None:
    analysis = scenario.analysis()

    assert_rejected(
        scenario.session, "ck_agent_runs_agent_valid", lambda: scenario.run(analysis, "judge")
    )
    assert_rejected(
        scenario.session,
        "ck_agent_runs_status_valid",
        lambda: scenario.run(analysis, status="paused"),
    )
    assert_rejected(
        scenario.session,
        "ck_agent_runs_reasoning_effort_valid",
        lambda: scenario.run(analysis, reasoning_effort="extreme"),
    )


@pytest.mark.req("002:FR-042", "MVP-15")
def test_agent_run_persists_structured_configuration_and_traces(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    run = scenario.run(
        analysis,
        limits={"max_iterations": 4, "timeout_seconds": 45},
        context_composition=[{"section": "ticket", "chars": 10, "items": 1, "truncated": False}],
        llm_calls=[{"seq": 1, "attempt": 1, "status": "ok", "latency_ms": 20}],
        validation_summary={"discarded": 0},
        model_returned="gpt-6-luna",
    )
    scenario.session.expire(run)

    assert run.limits["timeout_seconds"] == 45
    assert run.llm_calls[0]["attempt"] == 1
    assert run.context_composition[0]["section"] == "ticket"
    assert run.validation_summary == {"discarded": 0}
    assert run.estimated_cost_usd is None and run.finished_at is None


# --- tool_calls ----------------------------------------------------------------------------


@pytest.mark.req("002:FR-013", "MVP-15")
def test_tool_call_sequence_is_unique_within_the_stage(scenario: Scenario) -> None:
    run = scenario.run(scenario.analysis())
    scenario.session.add(new_tool_call(run.id, 1))
    scenario.session.add(new_tool_call(run.id, 2, tool_name="get_catalog"))
    scenario.session.flush()

    assert_rejected(
        scenario.session,
        "uq_tool_calls_agent_run_id_seq",
        lambda: scenario.session.add(new_tool_call(run.id, 1)),
    )


@pytest.mark.req("002:FR-015", "MVP-15")
@pytest.mark.parametrize(
    "tool_name",
    [
        "get_ticket",
        "get_ticket_history",
        "get_catalog",
        "search_similar_tickets",
        "get_ticket_resolutions",
        "unknown",
    ],
)
def test_tool_name_accepts_known_tools_and_the_fixed_unknown_value(
    scenario: Scenario, tool_name: str
) -> None:
    run = scenario.run(scenario.analysis())
    call = new_tool_call(run.id, tool_name=tool_name)
    scenario.session.add(call)

    scenario.session.flush()

    assert call.id is not None


@pytest.mark.req("002:FR-015", "MVP-15")
def test_tool_name_never_stores_an_arbitrary_name_requested_by_the_model(
    scenario: Scenario,
) -> None:
    run = scenario.run(scenario.analysis())

    assert_rejected(
        scenario.session,
        "ck_tool_calls_tool_name_valid",
        lambda: scenario.session.add(new_tool_call(run.id, tool_name="run_shell")),
    )


@pytest.mark.req("002:FR-015", "MVP-15")
def test_tool_call_outcome_and_result_status_are_closed_catalogs(scenario: Scenario) -> None:
    run = scenario.run(scenario.analysis())

    assert_rejected(
        scenario.session,
        "ck_tool_calls_outcome_valid",
        lambda: scenario.session.add(new_tool_call(run.id, outcome="whatever")),
    )
    assert_rejected(
        scenario.session,
        "ck_tool_calls_result_status_valid",
        lambda: scenario.session.add(new_tool_call(run.id, 2, result_status="maybe")),
    )
    for seq, outcome in enumerate(
        (
            "executed",
            "rejected_unknown_tool",
            "rejected_unauthorized",
            "rejected_out_of_scope",
            "rejected_invalid_arguments",
            "rejected_limit",
            "failed",
        ),
        start=10,
    ):
        scenario.session.add(new_tool_call(run.id, seq, outcome=outcome))
    scenario.session.flush()


@pytest.mark.req("002:FR-013", "MVP-15")
def test_tool_call_defaults(scenario: Scenario) -> None:
    run = scenario.run(scenario.analysis())
    call = new_tool_call(run.id, arguments={"top_k": 5, "query": {"chars": 40}})
    scenario.session.add(call)
    scenario.session.flush()
    scenario.session.refresh(call)

    assert call.embedding_requests == 0
    assert call.arguments == {"top_k": 5, "query": {"chars": 40}}
    assert call.error_code is None and call.result_status is None and call.result_count is None


# --- analysis_sources ----------------------------------------------------------------------


@pytest.mark.req("002:FR-021", "MVP-15")
def test_valid_precedent_and_resolution_sources_are_stored(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    scenario.session.add_all(
        [
            precedent(
                analysis.id,
                scenario.other.id,
                similarity="0.8123",
                matched_unit_type="description",
                excerpt="extracto protegido",
                historical_team="Redes",
                historical_category="Red",
                historical_priority="P2",
                relevance="relevant",
            ),
            resolution_source(
                analysis.id, scenario.other.id, scenario.resolution.id, scenario.version_id
            ),
        ]
    )

    scenario.session.flush()

    sources = scenario.session.query(AnalysisSource).order_by(AnalysisSource.id).all()
    assert [source.source_kind for source in sources] == ["precedent", "resolution"]
    assert sources[0].delivered_to == ["triage"]
    assert sources[1].resolution_version_id == scenario.version_id


@pytest.mark.req("002:FR-021", "002:FR-023", "MVP-15")
@pytest.mark.parametrize(
    "fields",
    [
        {"resolution_id": 1},
        {"resolution_version_id": 1},
        {"source_kind": "other"},
    ],
    ids=["precedent-with-resolution", "precedent-with-version", "unknown-kind"],
)
def test_a_precedent_cannot_carry_resolution_data_and_the_kind_is_closed(
    scenario: Scenario, fields: dict[str, Any]
) -> None:
    analysis = scenario.analysis()

    assert_rejected(
        scenario.session,
        "ck_analysis_sources_source_kind_consistent",
        lambda: scenario.session.add(precedent(analysis.id, scenario.other.id, **fields)),
    )


@pytest.mark.req("002:FR-021", "002:FR-023", "MVP-15")
@pytest.mark.parametrize(
    "missing",
    ["resolution_id", "resolution_version_id", "version_no", "provenance"],
)
def test_a_resolution_source_requires_the_exact_version_and_its_provenance(
    scenario: Scenario, missing: str
) -> None:
    analysis = scenario.analysis()

    assert_rejected(
        scenario.session,
        "ck_analysis_sources_source_kind_consistent",
        lambda: scenario.session.add(
            resolution_source(
                analysis.id,
                scenario.other.id,
                scenario.resolution.id,
                scenario.version_id,
                **{missing: None},
            )
        ),
    )


@pytest.mark.req("002:FR-021", "MVP-15")
def test_a_precedent_ticket_is_unique_per_analysis(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    scenario.session.add(precedent(analysis.id, scenario.other.id))
    scenario.session.flush()

    assert_rejected(
        scenario.session,
        "uq_analysis_sources_analysis_id_ticket_id",
        lambda: scenario.session.add(precedent(analysis.id, scenario.other.id)),
    )
    third = seed_ticket(scenario.session, "INC0000003")
    scenario.session.add(precedent(analysis.id, third.id))
    scenario.session.flush()


@pytest.mark.req("002:FR-021", "MVP-15")
def test_a_resolution_version_is_unique_per_analysis(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    args = (scenario.other.id, scenario.resolution.id, scenario.version_id)
    scenario.session.add(resolution_source(analysis.id, *args))
    scenario.session.flush()

    assert_rejected(
        scenario.session,
        "uq_analysis_sources_analysis_id_resolution_version_id",
        lambda: scenario.session.add(resolution_source(analysis.id, *args)),
    )


@pytest.mark.req("002:FR-021", "MVP-15")
def test_the_same_ticket_can_be_a_precedent_and_the_origin_of_a_resolution_source(
    scenario: Scenario,
) -> None:
    analysis = scenario.analysis()
    scenario.session.add(precedent(analysis.id, scenario.other.id))
    scenario.session.add(
        resolution_source(
            analysis.id, scenario.other.id, scenario.resolution.id, scenario.version_id
        )
    )

    scenario.session.flush()


@pytest.mark.req("002:FR-021", "MVP-15")
def test_source_catalogs_are_closed(scenario: Scenario) -> None:
    analysis = scenario.analysis()

    assert_rejected(
        scenario.session,
        "ck_analysis_sources_matched_unit_type_valid",
        lambda: scenario.session.add(
            precedent(analysis.id, scenario.other.id, matched_unit_type="journal")
        ),
    )
    assert_rejected(
        scenario.session,
        "ck_analysis_sources_relevance_valid",
        lambda: scenario.session.add(precedent(analysis.id, scenario.other.id, relevance="maybe")),
    )


# --- Integridad referencial ----------------------------------------------------------------


def foreign_key_actions(engine: Engine, table: str) -> dict[str, str | None]:
    return {
        fk["constrained_columns"][0]: fk["options"].get("ondelete")
        for fk in inspect(engine).get_foreign_keys(table)
    }


@pytest.mark.req("002:FR-002", "002:FR-042", "MVP-15")
def test_foreign_keys_protect_original_and_human_data_and_cascade_only_trace_data(
    db_engine: Engine,
) -> None:
    assert foreign_key_actions(db_engine, "analyses") == {
        "ticket_id": "RESTRICT",
        "requested_by_user_id": "RESTRICT",
    }
    assert foreign_key_actions(db_engine, "agent_runs") == {"analysis_id": "CASCADE"}
    assert foreign_key_actions(db_engine, "tool_calls") == {"agent_run_id": "CASCADE"}
    assert foreign_key_actions(db_engine, "analysis_sources") == {
        "analysis_id": "CASCADE",
        "ticket_id": "RESTRICT",
        "resolution_id": "RESTRICT",
        "resolution_version_id": "RESTRICT",
    }


@pytest.mark.req("002:FR-002", "MVP-15")
def test_a_ticket_or_user_with_analyses_cannot_be_deleted(scenario: Scenario) -> None:
    scenario.analysis()

    assert_rejected(
        scenario.session,
        "fk_analyses_ticket_id",
        lambda: scenario.session.execute(
            text("DELETE FROM tickets WHERE id = :id"), {"id": scenario.ticket.id}
        ),
    )
    assert_rejected(
        scenario.session,
        "fk_analyses_requested_by_user_id",
        lambda: scenario.session.execute(
            text("DELETE FROM users WHERE id = :id"), {"id": scenario.user.id}
        ),
    )


@pytest.mark.req("002:FR-023", "MVP-15")
def test_a_cited_resolution_version_cannot_be_deleted(scenario: Scenario) -> None:
    analysis = scenario.analysis()
    scenario.session.add(
        resolution_source(
            analysis.id, scenario.other.id, scenario.resolution.id, scenario.version_id
        )
    )
    scenario.session.flush()

    assert_rejected(
        scenario.session,
        "fk_analysis_sources_resolution_version_id",
        lambda: scenario.session.execute(
            text("DELETE FROM ticket_resolution_versions WHERE id = :id"),
            {"id": scenario.version_id},
        ),
    )
    third = seed_ticket(scenario.session, "INC0000003")
    scenario.session.add(precedent(analysis.id, third.id))
    scenario.session.flush()
    assert_rejected(
        scenario.session,
        "fk_analysis_sources_ticket_id",
        lambda: scenario.session.execute(
            text("DELETE FROM tickets WHERE id = :id"), {"id": third.id}
        ),
    )


@pytest.mark.req("002:FR-042", "MVP-15")
def test_deleting_an_analysis_removes_its_runs_tool_calls_and_sources(
    scenario: Scenario,
) -> None:
    analysis = scenario.analysis()
    run = scenario.run(analysis)
    scenario.session.add(new_tool_call(run.id))
    scenario.session.add(precedent(analysis.id, scenario.other.id))
    scenario.session.flush()

    scenario.session.execute(text("DELETE FROM analyses WHERE id = :id"), {"id": analysis.id})

    for table in ("agent_runs", "tool_calls", "analysis_sources"):
        assert scenario.session.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    assert scenario.session.scalar(text("SELECT count(*) FROM tickets")) == 2


@pytest.mark.req("002:FR-042", "MVP-15")
def test_trace_rows_require_existing_parents(scenario: Scenario) -> None:
    assert_rejected(
        scenario.session,
        "fk_agent_runs_analysis_id",
        lambda: scenario.session.add(new_run(999_999)),
    )
    assert_rejected(
        scenario.session,
        "fk_tool_calls_agent_run_id",
        lambda: scenario.session.add(new_tool_call(999_999)),
    )
    analysis = scenario.analysis()
    assert_rejected(
        scenario.session,
        "fk_analysis_sources_ticket_id",
        lambda: scenario.session.add(precedent(analysis.id, 999_999)),
    )
