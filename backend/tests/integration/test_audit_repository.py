"""`AuditRepository`: trazas de herramientas y fuentes sobre PostgreSQL real (T019).

Cada escritura exige que la ejecución siga siendo la propietaria del análisis (`execution_token` y
`status = 'running'`); el `CHECK` de `tool_name` impide guardar nombres arbitrarios. La creación de
análisis y etapas es del orquestador (T026): aquí se siembran con el ORM.
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import AgentRun, AnalysisSource, ToolCall
from incident_assistant.orchestration.audit import AuditRepository, StaleExecution, ToolCallTrace
from incident_assistant.orchestration.evidence_registry import EvidenceRegistry, PrecedentSource
from incident_assistant.tools.contracts import SimilarTicketData
from tests.support.analysis_seed import NOW
from tests.support.analysis_seed import SeededAnalysis as Seeded

pytestmark = pytest.mark.req(
    "002:FR-010", "002:FR-013", "002:FR-015", "002:FR-029", "002:R-07", "002:R-18", "SC-002"
)


def trace(seq: int = 1, **fields: Any) -> ToolCallTrace:
    values: dict[str, Any] = {
        "seq": seq,
        "tool_name": "get_ticket",
        "outcome": "executed",
        "error_code": None,
        "arguments": {"ticket_id": 5},
        "result_status": "found",
        "result_count": 1,
        "cache_hit": False,
        "embedding_requests": 0,
        "started_at": NOW,
        "duration_ms": 12,
    }
    return ToolCallTrace(**(values | fields))


@pytest.fixture
def repository(deps: AppDependencies) -> AuditRepository:
    return AuditRepository(deps.session_factory)


def tool_calls(deps: AppDependencies) -> list[tuple[str, ToolCall]]:
    with deps.session_factory() as session:
        rows = session.execute(
            select(AgentRun.agent, ToolCall)
            .join(AgentRun, AgentRun.id == ToolCall.agent_run_id)
            .order_by(ToolCall.id)
        ).all()
        return [(row.agent, row.ToolCall) for row in rows]


def sources(deps: AppDependencies) -> list[AnalysisSource]:
    with deps.session_factory() as session:
        return list(session.execute(select(AnalysisSource).order_by(AnalysisSource.id)).scalars())


def source(ticket_id: int, *, delivered_to: tuple[str, ...], truncated: bool = False) -> Any:
    return PrecedentSource(
        ticket_id=ticket_id,
        delivered_to=delivered_to,
        delivered_truncated=truncated,
        similarity=0.8123,
        matched_unit_type="description",
        excerpt="extracto protegido",
        historical_team="Network Support",
        historical_category="Red",
        historical_priority=None,
    )


# --- Trazas de herramientas ------------------------------------------------------------------


def test_a_tool_call_is_stored_in_the_stage_of_its_agent(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)

    repository.record_tool_call(seeded.analysis, seeded.token, "triage", trace(1))
    repository.record_tool_call(
        seeded.analysis,
        seeded.token,
        "investigator",
        trace(
            1,
            tool_name="search_similar_tickets",
            arguments={"query_source": "text", "query_text": {"chars": 9}, "top_k": 3},
            result_status="results",
            result_count=2,
            cache_hit=True,
            embedding_requests=0,
        ),
    )

    (first_agent, first), (second_agent, second) = tool_calls(deps)
    assert (first_agent, first.seq, first.tool_name, first.outcome) == (
        "triage",
        1,
        "get_ticket",
        "executed",
    )
    assert (first.arguments, first.result_status, first.result_count) == (
        {"ticket_id": 5},
        "found",
        1,
    )
    assert (first.cache_hit, first.embedding_requests, first.duration_ms) == (False, 0, 12)
    assert first.started_at == NOW
    assert second_agent == "investigator"
    assert second.arguments == {"query_source": "text", "query_text": {"chars": 9}, "top_k": 3}
    assert second.cache_hit is True


def test_rejections_keep_null_arguments_and_the_fixed_unknown_name(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)

    repository.record_tool_call(
        seeded.analysis,
        seeded.token,
        "triage",
        trace(
            1,
            tool_name="unknown",
            outcome="rejected_unknown_tool",
            error_code="unknown_tool",
            arguments=None,
            result_status=None,
            result_count=None,
        ),
    )

    ((_, stored),) = tool_calls(deps)
    assert (stored.tool_name, stored.outcome, stored.error_code) == (
        "unknown",
        "rejected_unknown_tool",
        "unknown_tool",
    )
    assert stored.arguments is None
    with deps.session_factory() as session:
        assert session.scalar(text("SELECT count(*) FROM tool_calls WHERE arguments = 'null'")) == 0


def test_the_database_refuses_an_arbitrary_tool_name(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)

    with pytest.raises(IntegrityError):
        repository.record_tool_call(
            seeded.analysis, seeded.token, "triage", trace(1, tool_name="drop_table_users")
        )

    assert tool_calls(deps) == []


@pytest.mark.parametrize(
    "scenario", ["other_token", "finished_analysis", "unknown_analysis", "unknown_stage"]
)
def test_a_write_from_a_stale_execution_is_rejected(
    deps: AppDependencies, repository: AuditRepository, scenario: str
) -> None:
    seeded = Seeded(deps)
    analysis, token, agent = seeded.analysis, seeded.token, "triage"
    if scenario == "other_token":
        token = uuid.uuid4()
    elif scenario == "finished_analysis":
        with deps.session_factory.begin() as session:
            session.execute(
                text(
                    "UPDATE analyses SET status = 'failed', status_reason = 'interrupted', "
                    "finished_at = now() WHERE id = :id"
                ),
                {"id": analysis},
            )
    elif scenario == "unknown_analysis":
        analysis = 999_999
    else:
        agent = "other"

    with pytest.raises(StaleExecution):
        repository.record_tool_call(analysis, token, agent, trace(1))

    assert tool_calls(deps) == []


def test_sequences_are_unique_per_stage(deps: AppDependencies, repository: AuditRepository) -> None:
    seeded = Seeded(deps)
    repository.record_tool_call(seeded.analysis, seeded.token, "triage", trace(1))

    with pytest.raises(IntegrityError):
        repository.record_tool_call(seeded.analysis, seeded.token, "triage", trace(1))


# --- Fuentes entregadas ----------------------------------------------------------------------


def test_delivered_precedents_are_stored_as_sources_not_yet_cited(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)

    repository.record_sources(
        seeded.analysis, seeded.token, [source(seeded.precedent, delivered_to=("triage",))]
    )

    (stored,) = sources(deps)
    assert (stored.source_kind, stored.ticket_id, stored.delivered_to) == (
        "precedent",
        seeded.precedent,
        ["triage"],
    )
    assert (stored.delivered_truncated, stored.cited, stored.relevance) == (False, False, None)
    assert (float(stored.similarity or 0), stored.matched_unit_type) == (0.8123, "description")
    assert (stored.historical_team, stored.historical_category, stored.historical_priority) == (
        "Network Support",
        "Red",
        None,
    )
    assert stored.excerpt == "extracto protegido"
    assert (stored.resolution_id, stored.resolution_version_id) == (None, None)


def test_a_precedent_delivered_to_both_agents_is_one_row_with_the_merged_agents(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)
    repository.record_sources(
        seeded.analysis, seeded.token, [source(seeded.precedent, delivered_to=("triage",))]
    )

    repository.record_sources(
        seeded.analysis,
        seeded.token,
        [source(seeded.precedent, delivered_to=("investigator",), truncated=True)],
    )
    repository.record_sources(
        seeded.analysis,
        seeded.token,
        [source(seeded.precedent, delivered_to=("investigator", "triage"))],
    )

    (stored,) = sources(deps)
    assert stored.delivered_to == ["investigator", "triage"]
    assert stored.delivered_truncated is True


def test_sources_from_the_evidence_registry_are_persisted_as_delivered(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)
    registry = EvidenceRegistry(seeded.ticket)
    delivered = SimilarTicketData(
        ticket_id=seeded.precedent,
        source_key="demo:INC2",
        similarity=0.7,
        matched_unit_type="summary",
        excerpt="entregado",
        historical_category=None,
        historical_priority="2 - High",
        historical_team=None,
        status="closed",
    )
    registry.record_retrieved("triage", [delivered])
    registry.record_delivered("triage", [delivered])

    repository.record_sources(seeded.analysis, seeded.token, registry.precedent_sources())

    (stored,) = sources(deps)
    assert (stored.ticket_id, stored.matched_unit_type, stored.historical_priority) == (
        seeded.precedent,
        "summary",
        "2 - High",
    )


def test_sources_from_a_stale_execution_are_rejected(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)

    with pytest.raises(StaleExecution):
        repository.record_sources(
            seeded.analysis, uuid.uuid4(), [source(seeded.precedent, delivered_to=("triage",))]
        )

    assert sources(deps) == []


def test_the_session_is_not_left_inside_a_transaction(
    deps: AppDependencies, repository: AuditRepository
) -> None:
    seeded = Seeded(deps)
    repository.record_tool_call(seeded.analysis, seeded.token, "triage", trace(1))

    with deps.session_factory() as other:
        assert isinstance(other, Session)
        assert other.scalar(text("SELECT count(*) FROM tool_calls")) == 1
