"""`AnalysisRepository` y escrituras de trazas con PostgreSQL real (T026; R-05, R-14; FR-010).

Sin proveedores simulados (D-10): el repositorio, el ORM y los índices y `CHECK` de la migración
0003
son los reales. Comprueba:

- un único análisis `running` por ticket, también con hilos concurrentes (`AnalysisInProgress`);
- que cada escritura exige `execution_token` y `status = 'running'` y que una ejecución obsoleta
  (análisis terminado, recuperado como `interrupted` o con otro token) no cambia nada;
- la recuperación de análisis caducados conservando lo validado;
- la persistencia progresiva (etapa, resultado, métricas y fuentes) y la conservación de los
  análisis históricos y de los datos originales del ticket;
- la procedencia de las resoluciones citadas: `source_validation_status` se conserva en la versión a
  la que apunta `analysis_sources`.
"""

import dataclasses
import threading
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import (
    AgentRun,
    Analysis,
    AnalysisSource,
    Ticket,
    TicketJournalEntry,
    TicketResolutionVersion,
)
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.domain.fingerprints import history_fingerprint
from incident_assistant.orchestration.audit import AuditRepository, StaleExecution, ToolCallTrace
from incident_assistant.orchestration.evidence_registry import PrecedentSource, ResolutionSource
from incident_assistant.orchestration.repository import (
    AnalysisFinal,
    AnalysisHandle,
    AnalysisInProgress,
    AnalysisRepository,
    SourceOutcome,
    StageRecord,
    StageStart,
)
from tests.support.builders import seed_ticket, seed_user
from tests.support.db_snapshot import take_snapshot

pytestmark = pytest.mark.req(
    "002:FR-008",
    "002:FR-010",
    "002:FR-012",
    "002:FR-023",
    "002:FR-042",
    "002:SC-011",
    "SC-013",
    "US2-AS5",
    "US2-AS6",
    "AC-04",
    "AC-05",
    "MVP-07",
    "002:R-05",
    "002:R-14",
)

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
CONFIG = {"triage": {"model": "gpt-6-luna"}, "app_version": "test"}


class Fixture:
    def __init__(self, deps: AppDependencies) -> None:
        self.deps = deps
        self.audit = AuditRepository(deps.session_factory)
        self.repository = AnalysisRepository(deps.session_factory, stale_after_seconds=150)
        with deps.session_factory.begin() as session:
            self.user = seed_user(session).id
            self.ticket = seed_ticket(session, "INC0000001", source_fingerprint="a" * 64).id
            self.precedent = seed_ticket(session, "INC0000002").id
            self.other = seed_ticket(session, "INC0000003").id
            for number, content in enumerate(("primera nota", "segunda nota")):
                session.add(
                    TicketJournalEntry(
                        ticket_id=self.ticket,
                        entry_type="comment",
                        entry_at=NOW + timedelta(minutes=number),
                        content=content,
                        content_hash=f"{number + 1:064d}",
                    )
                )

    def create(self, ticket_id: int | None = None) -> AnalysisHandle:
        return self.repository.create_analysis(
            ticket_id or self.ticket,
            self.user,
            requested_at=datetime.now(UTC),
            config_snapshot=CONFIG,
        )

    def row(self, analysis_id: int) -> Analysis:
        with self.deps.session_factory() as session:
            return session.get_one(Analysis, analysis_id)

    def rows(self, model: Any) -> list[Any]:
        with self.deps.session_factory() as session:
            return list(session.execute(select(model).order_by(model.id)).scalars())


@pytest.fixture
def fx(deps: AppDependencies) -> Fixture:
    return Fixture(deps)


def start(agent: str = "triage", *, catalog: str | None = None) -> StageStart:
    return StageStart(
        agent=agent,
        model_requested="gpt-6-luna",
        reasoning_effort="low",
        prompt_version="0123456789ab",
        limits={"max_iterations": 4},
        context_composition=[{"section": "ticket", "chars": 10, "items": 1, "truncated": False}],
        started_at=NOW,
        catalog_sha256=catalog,
    )


def record(agent: str = "triage", status: str = "completed", **fields: Any) -> StageRecord:
    values: dict[str, Any] = {
        "agent": agent,
        "status": status,
        "reason": None,
        "finished_at": NOW + timedelta(seconds=3),
        "duration_ms": 3000,
        "iterations": 3,
        "tool_calls_count": 2,
        "repair_attempts": 0,
        "model_returned": "gpt-6-luna-2026",
        "llm_calls": [{"seq": 1, "attempt": 1, "status": "ok", "error_code": None}],
        "validation_summary": {"out_of_catalog": 0},
        "input_tokens": 300,
        "output_tokens": 150,
        "estimated_cost_usd": Decimal("0.001234"),
    }
    return StageRecord(**(values | fields))


def final(status: str = "completed", **fields: Any) -> AnalysisFinal:
    values: dict[str, Any] = {
        "status": status,
        "reason": None,
        "finished_at": NOW + timedelta(seconds=9),
        "duration_ms": 9000,
        "input_tokens": 600,
        "output_tokens": 300,
        "estimated_cost_usd": Decimal("0.002468"),
    }
    return AnalysisFinal(**(values | fields))


def trace() -> ToolCallTrace:
    return ToolCallTrace(
        1, "get_ticket", "executed", None, {"ticket_id": 5}, "found", 1, False, 0, NOW, 5
    )


# --- Alta, versiones y configuración -----------------------------------------------------------


def test_a_new_analysis_is_running_with_versions_configuration_and_pending_stages(
    fx: Fixture,
) -> None:
    handle = fx.create()

    row = fx.row(handle.analysis_id)
    assert (row.status, row.finished_at, row.duration_ms) == ("running", None, None)
    assert (row.ticket_id, row.requested_by_user_id, row.requested_at) == (
        fx.ticket,
        fx.user,
        handle.requested_at,
    )
    assert (row.triage_status, row.investigation_status) == ("pending", "pending")
    assert (row.has_valid_team_proposal, row.input_tokens, row.output_tokens) == (False, 0, 0)
    assert row.config_snapshot == CONFIG
    assert row.execution_token == handle.execution_token
    assert row.ticket_fingerprint == "a" * 64 == handle.ticket_fingerprint
    expected = history_fingerprint([(1, f"{1:064d}"), (2, f"{2:064d}")])
    assert row.history_fingerprint == expected == handle.history_fingerprint


def test_the_history_fingerprint_follows_the_journal_and_not_the_main_fields(fx: Fixture) -> None:
    first = fx.create()
    fx.repository.finish_analysis(first, final("failed", reason="llm_unavailable"))
    with fx.deps.session_factory.begin() as session:
        session.add(
            TicketJournalEntry(
                ticket_id=fx.ticket,
                entry_type="work_note",
                entry_at=NOW + timedelta(hours=1),
                content="tercera nota",
                content_hash=f"{3:064d}",
            )
        )

    second = fx.create()

    assert second.ticket_fingerprint == first.ticket_fingerprint
    assert second.history_fingerprint != first.history_fingerprint


def test_an_unknown_ticket_creates_nothing(fx: Fixture) -> None:
    with pytest.raises(TicketNotFound):
        fx.create(999_999)

    assert fx.rows(Analysis) == []


# --- Un único análisis en curso por ticket -----------------------------------------------------


def test_a_second_analysis_of_the_same_ticket_conflicts_and_reports_the_running_one(
    fx: Fixture,
) -> None:
    first = fx.create()

    with pytest.raises(AnalysisInProgress) as raised:
        fx.create()

    assert raised.value.analysis_id == first.analysis_id
    assert len(fx.rows(Analysis)) == 1


def test_analyses_of_different_tickets_run_independently(fx: Fixture) -> None:
    first, second = fx.create(), fx.create(fx.other)

    assert first.analysis_id != second.analysis_id
    assert {a.status for a in fx.rows(Analysis)} == {"running"}


def test_concurrent_requests_for_one_ticket_create_exactly_one_analysis(fx: Fixture) -> None:
    barrier = threading.Barrier(6)
    outcomes: list[object] = []

    def attempt() -> None:
        barrier.wait()
        try:
            outcomes.append(fx.create())
        except AnalysisInProgress as conflict:
            outcomes.append(conflict)

    threads = [threading.Thread(target=attempt) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    created = [o for o in outcomes if isinstance(o, AnalysisHandle)]
    conflicts = [o for o in outcomes if isinstance(o, AnalysisInProgress)]
    assert (len(created), len(conflicts)) == (1, 5)
    assert {c.analysis_id for c in conflicts} == {created[0].analysis_id}
    assert len(fx.rows(Analysis)) == 1


def test_a_finished_analysis_allows_a_new_one_and_the_history_is_kept(fx: Fixture) -> None:
    first = fx.create()
    fx.repository.finish_analysis(first, final("failed", reason="llm_unavailable"))

    second = fx.create()

    rows = fx.rows(Analysis)
    assert [(a.id, a.status) for a in rows] == [
        (first.analysis_id, "failed"),
        (second.analysis_id, "running"),
    ]


# --- Recuperación de análisis caducados ---------------------------------------------------------


def seed_stale(fx: Fixture, ticket_id: int, *, age: timedelta = timedelta(hours=1)) -> int:
    """Análisis `running` caducado con un triage validado y un Investigador en curso."""
    with fx.deps.session_factory.begin() as session:
        analysis = Analysis(
            ticket_id=ticket_id,
            requested_by_user_id=fx.user,
            status="running",
            requested_at=datetime.now(UTC) - age,
            execution_token=uuid.uuid4(),
            ticket_fingerprint="a" * 64,
            history_fingerprint="b" * 64,
            triage_status="completed",
            triage_result={"summary": "validado"},
            has_valid_team_proposal=True,
            investigation_status="running",
            config_snapshot={},
        )
        session.add(analysis)
        session.flush()
        for agent, status in (("triage", "completed"), ("investigator", "running")):
            session.add(
                AgentRun(
                    analysis_id=analysis.id,
                    agent=agent,
                    status=status,
                    started_at=NOW,
                    iterations=1,
                    tool_calls_count=0,
                    repair_attempts=0,
                    model_requested="m",
                    reasoning_effort="low",
                    prompt_version="p",
                    limits={},
                    context_composition=[],
                    llm_calls=[],
                    input_tokens=0,
                    output_tokens=0,
                )
            )
        return analysis.id


def test_creating_for_a_ticket_recovers_its_stale_analysis_and_keeps_validated_results(
    fx: Fixture,
) -> None:
    stale = seed_stale(fx, fx.ticket)

    handle = fx.create()

    assert handle.analysis_id != stale
    old = fx.row(stale)
    assert (old.status, old.status_reason) == ("failed", "interrupted")
    assert old.finished_at is not None and old.duration_ms is not None and old.duration_ms > 0
    assert (old.triage_status, old.triage_result) == ("completed", {"summary": "validado"})
    assert old.has_valid_team_proposal is True
    assert (old.investigation_status, old.investigation_reason) == ("failed", "interrupted")
    runs = {r.agent: r for r in fx.rows(AgentRun)}
    assert (runs["triage"].status, runs["investigator"].status) == ("completed", "failed")
    assert runs["investigator"].reason == "interrupted" and runs["investigator"].finished_at


def test_a_running_analysis_that_is_not_stale_is_never_recovered(fx: Fixture) -> None:
    recent = seed_stale(fx, fx.ticket, age=timedelta(seconds=10))

    with pytest.raises(AnalysisInProgress) as raised:
        fx.create()

    assert raised.value.analysis_id == recent
    assert fx.row(recent).status == "running"


def test_recovery_by_sweep_only_touches_stale_analyses(fx: Fixture) -> None:
    stale = seed_stale(fx, fx.ticket)
    recent = seed_stale(fx, fx.other, age=timedelta(seconds=10))

    recovered = fx.repository.recover_interrupted()

    assert recovered == 1
    assert fx.row(stale).status == "failed" and fx.row(recent).status == "running"
    assert fx.repository.recover_interrupted() == 0  # idempotente


# --- Escrituras condicionadas al token y al estado ---------------------------------------------


def writes(fx: Fixture) -> dict[str, Any]:
    source = PrecedentSource(
        fx.precedent, ("triage",), False, 0.9, "description", "extracto", None, None, None
    )
    outcome = SourceOutcome({fx.precedent: "relevant"}, frozenset(), frozenset())
    return {
        "start_stage": lambda h: fx.repository.start_stage(h, start("investigator")),
        "finish_stage": lambda h: fx.repository.finish_stage(h, record("triage")),
        "mark_stage": lambda h: fx.repository.mark_stage(h, "investigator", "skipped", "x"),
        "finish_analysis": lambda h: fx.repository.finish_analysis(h, final()),
        "record_tool_call": lambda h: fx.audit.record_tool_call(
            h.analysis_id, h.execution_token, "triage", trace()
        ),
        "record_sources": lambda h: fx.audit.record_sources(
            h.analysis_id, h.execution_token, [source]
        ),
        "apply_validation_outcome": lambda h: fx.audit.apply_validation_outcome(
            h.analysis_id, h.execution_token, outcome
        ),
    }


STALE_WRITES = [
    "start_stage",
    "finish_stage",
    "mark_stage",
    "finish_analysis",
    "record_tool_call",
    "record_sources",
    "apply_validation_outcome",
]


@pytest.mark.parametrize("operation", STALE_WRITES)
@pytest.mark.parametrize("cause", ["finished", "interrupted", "other_token"])
def test_a_stale_execution_is_rejected_and_changes_nothing(
    fx: Fixture, operation: str, cause: str
) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("triage"))
    fx.audit.record_sources(
        handle.analysis_id,
        handle.execution_token,
        [
            PrecedentSource(
                fx.precedent, ("triage",), False, 0.9, "description", "x", None, None, None
            )
        ],
    )
    target = handle
    if cause == "finished":
        fx.repository.finish_analysis(handle, final())
    elif cause == "interrupted":
        with fx.deps.session_factory.begin() as session:
            session.execute(
                text("UPDATE analyses SET requested_at = now() - interval '1 hour' WHERE id = :i"),
                {"i": handle.analysis_id},
            )
        assert fx.repository.recover_interrupted() == 1
    else:
        target = dataclasses.replace(handle, execution_token=uuid.uuid4())
    before = take_snapshot(fx.deps.engine)

    with pytest.raises(StaleExecution):
        writes(fx)[operation](target)

    assert take_snapshot(fx.deps.engine).diff(before) == []


# --- Etapas, resultados y métricas ----------------------------------------------------------------


def test_stage_lifecycle_is_persisted_progressively(fx: Fixture) -> None:
    handle = fx.create()

    fx.repository.start_stage(handle, start("triage", catalog="c" * 64))

    row = fx.row(handle.analysis_id)
    assert (row.triage_status, row.catalog_sha256) == ("running", "c" * 64)
    (run,) = fx.rows(AgentRun)
    assert (run.agent, run.status, run.finished_at) == ("triage", "running", None)
    assert (run.model_requested, run.reasoning_effort, run.prompt_version) == (
        "gpt-6-luna",
        "low",
        "0123456789ab",
    )
    assert run.limits == {"max_iterations": 4}
    assert run.context_composition[0]["section"] == "ticket"
    assert (run.iterations, run.tool_calls_count, run.input_tokens) == (0, 0, 0)

    fx.repository.finish_stage(
        handle,
        record(result={"summary": "x"}, has_valid_team_proposal=True),
    )

    row, run = fx.row(handle.analysis_id), fx.rows(AgentRun)[0]
    assert (row.triage_status, row.triage_result, row.has_valid_team_proposal) == (
        "completed",
        {"summary": "x"},
        True,
    )
    assert (run.status, run.iterations, run.tool_calls_count, run.model_returned) == (
        "completed",
        3,
        2,
        "gpt-6-luna-2026",
    )
    assert run.llm_calls[0]["attempt"] == 1 and run.validation_summary == {"out_of_catalog": 0}
    assert (run.input_tokens, run.output_tokens, run.estimated_cost_usd) == (
        300,
        150,
        Decimal("0.001234"),
    )
    assert run.finished_at is not None and run.duration_ms == 3000


def test_the_investigation_result_and_evidence_situation_are_stored_with_the_stage(
    fx: Fixture,
) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("investigator"))

    fx.repository.finish_stage(
        handle,
        record(
            "investigator",
            result={"evidence_level": "sufficient"},
            evidence_situation="relevant_with_resolutions",
        ),
    )

    row = fx.row(handle.analysis_id)
    assert (row.investigation_status, row.investigation_result, row.evidence_situation) == (
        "completed",
        {"evidence_level": "sufficient"},
        "relevant_with_resolutions",
    )


def test_a_failed_stage_stores_its_reason_and_no_result(fx: Fixture) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("investigator"))

    fx.repository.finish_stage(
        handle, record("investigator", "failed", reason="incomplete_evidence")
    )

    row = fx.row(handle.analysis_id)
    assert (row.investigation_status, row.investigation_reason) == ("failed", "incomplete_evidence")
    assert (row.investigation_result, row.evidence_situation) == (None, None)


def test_a_stage_that_never_started_can_be_marked_skipped_or_failed(fx: Fixture) -> None:
    handle = fx.create()

    fx.repository.mark_stage(handle, "investigator", "skipped", "insufficient_ticket_text")
    fx.repository.mark_stage(handle, "triage", "failed", "database_error")

    row = fx.row(handle.analysis_id)
    assert (row.investigation_status, row.investigation_reason) == (
        "skipped",
        "insufficient_ticket_text",
    )
    assert (row.triage_status, row.triage_reason) == ("failed", "database_error")
    assert fx.rows(AgentRun) == []


def test_finishing_the_analysis_stores_status_totals_and_closes_running_stages(
    fx: Fixture,
) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("triage"))

    fx.repository.finish_analysis(handle, final("failed", reason="database_error"))

    row = fx.row(handle.analysis_id)
    assert (row.status, row.status_reason, row.duration_ms) == ("failed", "database_error", 9000)
    assert row.finished_at == NOW + timedelta(seconds=9)
    assert (row.input_tokens, row.output_tokens, row.estimated_cost_usd) == (
        600,
        300,
        Decimal("0.002468"),
    )
    assert (row.triage_status, row.triage_reason) == ("failed", "database_error")
    (run,) = fx.rows(AgentRun)
    assert (run.status, run.reason) == ("failed", "database_error") and run.finished_at


def test_a_validated_triage_survives_a_later_failure(fx: Fixture) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("triage"))
    fx.repository.finish_stage(handle, record(result={"summary": "x"}))
    fx.repository.start_stage(handle, start("investigator"))

    fx.repository.finish_analysis(handle, final("partially_completed", reason="llm_unavailable"))

    row = fx.row(handle.analysis_id)
    assert (row.triage_status, row.triage_result) == ("completed", {"summary": "x"})
    assert (row.investigation_status, row.investigation_reason) == ("failed", "llm_unavailable")


# --- Datos originales y transacciones --------------------------------------------------------


def test_a_full_cycle_never_modifies_the_original_ticket_data(fx: Fixture) -> None:
    originals = {
        "tickets",
        "ticket_journal_entries",
        "ticket_resolutions",
        "ticket_resolution_versions",
        "index_documents",
        "index_chunks",
    }
    before = take_snapshot(fx.deps.engine)

    handle = fx.create()
    fx.repository.start_stage(handle, start("triage"))
    fx.repository.finish_stage(handle, record())
    fx.repository.finish_analysis(handle, final())

    changed = take_snapshot(fx.deps.engine).diff(before)
    touched = {name.split(":", 1)[1].removesuffix("_id_seq") for name in changed}
    assert not touched & originals
    assert {"analyses", "agent_runs"} <= touched  # lo único que cambia es lo derivado


def test_no_transaction_stays_open_after_the_repository_calls(fx: Fixture) -> None:
    handle = fx.create()
    fx.repository.start_stage(handle, start("triage"))
    fx.audit.record_tool_call(handle.analysis_id, handle.execution_token, "triage", trace())
    fx.repository.finish_stage(handle, record())
    fx.repository.finish_analysis(handle, final())

    with fx.deps.engine.connect() as connection:
        idle = connection.execute(
            text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
            )
        ).scalar_one()
    assert idle == 0


# --- Fuentes citadas: procedencia sin pérdidas ---------------------------------------------------


def seed_resolutions(fx: Fixture) -> dict[str, int]:
    """Una resolución confirmada, una importada y una sintética sin revisar del antecedente."""
    from tests.support.builders import seed_confirmed_resolution, seed_imported_resolution

    with fx.deps.session_factory.begin() as session:
        ticket = session.get_one(Ticket, fx.precedent)
        imported = seed_imported_resolution(session, ticket, external_id="RES-A")
        synthetic = seed_imported_resolution(session, ticket, external_id="RES-B")
        confirmed = seed_confirmed_resolution(session, ticket)
        session.flush()
        version = session.execute(
            select(TicketResolutionVersion).where(
                TicketResolutionVersion.resolution_id == synthetic.id
            )
        ).scalar_one()
        version.source_validation_status = "synthetic_unreviewed"
        versions = {
            r.id: v.id
            for r in (imported, synthetic, confirmed)
            for v in session.execute(
                select(TicketResolutionVersion).where(TicketResolutionVersion.resolution_id == r.id)
            ).scalars()
        }
        return {
            "imported": imported.id,
            "synthetic": synthetic.id,
            "confirmed": confirmed.id,
            "imported_version": versions[imported.id],
            "synthetic_version": versions[synthetic.id],
            "confirmed_version": versions[confirmed.id],
        }


def resolution_source(
    ids: dict[str, int], kind: str, *, ticket: int, agents: tuple[str, ...]
) -> ResolutionSource:
    confirmed = kind == "confirmed"
    return ResolutionSource(
        ticket_id=ticket,
        resolution_id=ids[kind],
        resolution_version_id=ids[f"{kind}_version"],
        version_no=1,
        provenance="technician_confirmed" if confirmed else "imported",
        validation_status="technician_confirmed" if confirmed else "not_validated_by_technician",
        source_validation_status="synthetic_unreviewed" if kind == "synthetic" else None,
        delivered_to=agents,
        delivered_truncated=False,
    )


def test_resolution_sources_keep_exact_versions_provenance_and_the_synthetic_origin(
    fx: Fixture,
) -> None:
    ids = seed_resolutions(fx)
    handle = fx.create()
    fx.audit.record_sources(
        handle.analysis_id,
        handle.execution_token,
        [
            PrecedentSource(
                fx.precedent, ("investigator",), False, 0.9, "description", "x", None, None, None
            )
        ],
    )

    fx.audit.record_resolution_sources(
        handle.analysis_id,
        handle.execution_token,
        [
            resolution_source(ids, kind, ticket=fx.precedent, agents=("investigator",))
            for kind in ("imported", "synthetic", "confirmed")
        ],
    )

    stored = {s.resolution_id: s for s in fx.rows(AnalysisSource) if s.source_kind == "resolution"}
    assert set(stored) == {ids["imported"], ids["synthetic"], ids["confirmed"]}
    for kind, provenance in (
        ("imported", "imported"),
        ("synthetic", "imported"),
        ("confirmed", "technician_confirmed"),
    ):
        row = stored[ids[kind]]
        assert row.resolution_version_id == ids[f"{kind}_version"] and row.version_no == 1
        assert row.provenance == provenance and row.ticket_id == fx.precedent
        assert (row.cited, row.delivered_to) == (False, ["investigator"])
    assert stored[ids["confirmed"]].validation_status == "technician_confirmed"
    assert stored[ids["synthetic"]].validation_status == "not_validated_by_technician"
    with fx.deps.session_factory() as session:
        origins = dict(
            session.execute(
                text(
                    "SELECT s.resolution_id, v.source_validation_status "
                    "FROM analysis_sources s JOIN ticket_resolution_versions v "
                    "ON v.id = s.resolution_version_id WHERE s.source_kind = 'resolution'"
                )
            ).all()
        )
    assert origins[ids["synthetic"]] == "synthetic_unreviewed"
    assert origins[ids["imported"]] is None


def test_a_resolution_source_delivered_to_another_agent_merges_the_recipients(
    fx: Fixture,
) -> None:
    ids = seed_resolutions(fx)
    handle = fx.create()
    first = resolution_source(ids, "imported", ticket=fx.precedent, agents=("investigator",))
    again = dataclasses.replace(first, delivered_to=("triage",), delivered_truncated=True)

    for source in (first, again):
        fx.audit.record_resolution_sources(handle.analysis_id, handle.execution_token, [source])

    (row,) = [s for s in fx.rows(AnalysisSource) if s.source_kind == "resolution"]
    assert (row.delivered_to, row.delivered_truncated) == (["investigator", "triage"], True)


def test_the_analyzed_ticket_is_never_stored_as_a_source(fx: Fixture) -> None:
    ids = seed_resolutions(fx)
    handle = fx.create()
    as_precedent = PrecedentSource(
        fx.ticket, ("triage",), False, 0.9, "description", "x", None, None, None
    )
    as_resolution = resolution_source(ids, "imported", ticket=fx.ticket, agents=("investigator",))

    with pytest.raises(ValueError, match="analizado"):
        fx.audit.record_sources(handle.analysis_id, handle.execution_token, [as_precedent])
    with pytest.raises(ValueError, match="analizado"):
        fx.audit.record_resolution_sources(
            handle.analysis_id, handle.execution_token, [as_resolution]
        )

    assert fx.rows(AnalysisSource) == []


def test_the_validation_outcome_marks_relevance_and_cited_sources(fx: Fixture) -> None:
    ids = seed_resolutions(fx)
    handle = fx.create()
    other_precedent = fx.other
    fx.audit.record_sources(
        handle.analysis_id,
        handle.execution_token,
        [
            PrecedentSource(t, ("investigator",), False, 0.9, "description", "x", None, None, None)
            for t in (fx.precedent, other_precedent)
        ],
    )
    fx.audit.record_resolution_sources(
        handle.analysis_id,
        handle.execution_token,
        [
            resolution_source(ids, "imported", ticket=fx.precedent, agents=("investigator",)),
            resolution_source(ids, "synthetic", ticket=fx.precedent, agents=("investigator",)),
        ],
    )

    fx.audit.apply_validation_outcome(
        handle.analysis_id,
        handle.execution_token,
        SourceOutcome(
            relevance={fx.precedent: "relevant", other_precedent: "not_relevant"},
            cited_ticket_ids=frozenset({fx.precedent}),
            cited_resolution_version_ids=frozenset({ids["synthetic_version"]}),
        ),
    )

    precedents = {s.ticket_id: s for s in fx.rows(AnalysisSource) if s.source_kind == "precedent"}
    assert (precedents[fx.precedent].relevance, precedents[fx.precedent].cited) == (
        "relevant",
        True,
    )
    assert (precedents[other_precedent].relevance, precedents[other_precedent].cited) == (
        "not_relevant",
        False,
    )
    resolutions = {
        s.resolution_id: s for s in fx.rows(AnalysisSource) if s.source_kind == "resolution"
    }
    assert resolutions[ids["synthetic"]].cited is True
    assert resolutions[ids["imported"]].cited is False
    assert all(s.relevance is None for s in resolutions.values())
