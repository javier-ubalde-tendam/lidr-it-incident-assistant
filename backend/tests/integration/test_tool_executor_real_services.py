"""`ToolExecutor` con servicios reales y PostgreSQL real (T018, T019; R-04, R-05, D-12).

Sin proveedores simulados (D-10): el `AuditRepository` y los servicios son los reales y la búsqueda
usa el proveedor de agentes desactivado (`EMBEDDING_PROVIDER=none`). Comprueba de extremo a extremo
que el plazo restante se convierte en `statement_timeout` de las consultas realmente ejecutadas, que
las trazas se persisten sin argumentos inválidos ni nombres arbitrarios y que el ticket analizado
no entrega sus etiquetas.
"""

import json
import re
import uuid
from typing import Any

import pytest
from sqlalchemy import text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.llm.base import ToolCallRequest
from incident_assistant.orchestration.audit import StaleExecution
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.evidence_registry import EvidenceRegistry
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.tools.executor import ToolResultEnvelope
from tests.support.analysis_seed import SeededAnalysis
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req(
    "002:FR-013", "002:FR-014", "002:FR-015", "002:FR-043", "002:R-05", "002:D-12", "SC-002"
)

LABELS = {"category": "Red", "priority": "1 - Critical", "assignment_group": "Service Desk"}
TIMEOUT_SQL = re.compile(r"set local statement_timeout = (\d+)")


class Rig:
    def __init__(self, deps: AppDependencies, *, global_seconds: float = 120) -> None:
        self.deps = deps
        self.seeded = SeededAnalysis(deps, **LABELS)
        self.run = AnalysisRun(
            analysis_id=self.seeded.analysis,
            ticket_id=self.seeded.ticket,
            execution_token=self.seeded.token,
            registry=EvidenceRegistry(self.seeded.ticket),
            audit=deps.audit_repository,
        )
        self.run.start_stage("triage", max_tool_calls=6)
        self.deadline = Deadline.start(global_seconds).stage(45)

    def call(self, name: str, arguments: dict[str, Any] | str) -> ToolResultEnvelope:
        raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
        request = ToolCallRequest(f"c-{uuid.uuid4().hex[:6]}", name, raw)
        return self.deps.tool_executor.execute("triage", request, self.run, self.deadline)

    def rows(self) -> list[Any]:
        with self.deps.session_factory() as session:
            return list(
                session.execute(
                    text(
                        "SELECT seq, tool_name, outcome, error_code, arguments, result_status, "
                        "result_count, cache_hit, embedding_requests FROM tool_calls ORDER BY seq"
                    )
                )
            )


@pytest.fixture
def rig(deps: AppDependencies) -> Rig:
    return Rig(deps)


def test_the_analyzed_ticket_is_executed_traced_and_delivered_without_its_labels(
    rig: Rig,
) -> None:
    envelope = rig.call("get_ticket", {"ticket_id": rig.seeded.ticket})

    assert (envelope.outcome, envelope.result_status) == ("executed", "found")
    body = json.loads(envelope.payload_json)
    assert not {"category", "priority", "assignment_group"} & set(body["ticket"])
    for value in LABELS.values():
        assert value not in envelope.payload_json
    (row,) = rig.rows()
    assert (row.seq, row.tool_name, row.outcome, row.result_status, row.result_count) == (
        1,
        "get_ticket",
        "executed",
        "found",
        1,
    )
    assert row.arguments == {"ticket_id": rig.seeded.ticket}
    assert (row.cache_hit, row.embedding_requests) == (False, 0)


def test_the_remaining_time_bounds_the_statement_timeout_of_every_executed_query(
    deps: AppDependencies,
) -> None:
    generous = Rig(deps)
    with captured_sql(deps.engine) as statements:
        generous.call("get_ticket", {"ticket_id": generous.seeded.ticket})
    assert "set local statement_timeout = 5000" in statements  # TOOL_DB_TIMEOUT_SECONDS


def test_a_tight_deadline_lowers_the_statement_timeout_below_the_tool_maximum(
    deps: AppDependencies,
) -> None:
    tight = Rig(deps, global_seconds=2)

    with captured_sql(deps.engine) as statements:
        tight.call("get_catalog", {})

    milliseconds = [int(m.group(1)) for s in statements if (m := TIMEOUT_SQL.search(s))]
    assert milliseconds and all(1 <= value <= 2000 for value in milliseconds)


def test_a_search_without_an_embedding_provider_is_unavailable_and_traced_as_such(
    rig: Rig,
) -> None:
    envelope = rig.call(
        "search_similar_tickets",
        {"query_source": "analyzed_ticket", "query_text": None, "top_k": 3},
    )

    assert (envelope.outcome, envelope.error_code) == ("failed", "search_unavailable")
    assert envelope.result_status == "unavailable"
    (row,) = rig.rows()
    assert (row.outcome, row.error_code, row.result_status) == (
        "failed",
        "search_unavailable",
        "unavailable",
    )
    assert row.embedding_requests == 0
    assert rig.run.registry.delivered_ticket_ids("triage") == frozenset()


def test_rejections_are_persisted_without_invalid_arguments_or_arbitrary_names(
    rig: Rig,
) -> None:
    rig.call("drop_table_users; SECRETO-0001", {"ticket_id": 1})
    rig.call("get_ticket", {"ticket_id": "SECRETO-0001"})
    rig.call("get_ticket_resolutions", {"ticket_id": 1})
    out_of_scope = rig.call("get_ticket", {"ticket_id": rig.seeded.precedent})

    unknown, invalid, unauthorized, scope = rig.rows()
    assert (unknown.tool_name, unknown.outcome, unknown.arguments) == (
        "unknown",
        "rejected_unknown_tool",
        None,
    )
    assert (invalid.tool_name, invalid.outcome, invalid.arguments) == (
        "get_ticket",
        "rejected_invalid_arguments",
        None,
    )
    assert (unauthorized.tool_name, unauthorized.outcome) == (
        "get_ticket_resolutions",
        "rejected_unauthorized",
    )
    assert (scope.outcome, scope.arguments) == (
        "rejected_out_of_scope",
        {"ticket_id": rig.seeded.precedent},
    )
    assert out_of_scope.outcome == "rejected_out_of_scope"
    with rig.deps.session_factory() as session:
        dump = session.scalar(text("SELECT string_agg(t::text, ' ') FROM tool_calls t"))
    assert "SECRETO-0001" not in (dump or "")


def test_an_out_of_scope_ticket_is_never_read_from_the_database(deps: AppDependencies) -> None:
    rig = Rig(deps)

    with captured_sql(deps.engine) as statements:
        rig.call("get_ticket", {"ticket_id": rig.seeded.precedent})

    assert not any("from tickets" in statement for statement in statements)


def test_a_write_from_a_stale_execution_is_not_hidden_by_the_executor(rig: Rig) -> None:
    with rig.deps.session_factory.begin() as session:
        session.execute(
            text(
                "UPDATE analyses SET status = 'failed', status_reason = 'interrupted', "
                "finished_at = now() WHERE id = :id"
            ),
            {"id": rig.seeded.analysis},
        )

    with pytest.raises(StaleExecution):
        rig.call("get_catalog", {})

    assert rig.rows() == []
