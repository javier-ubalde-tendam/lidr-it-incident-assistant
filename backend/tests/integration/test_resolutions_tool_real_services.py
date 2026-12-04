"""`get_ticket_resolutions` con servicios reales y PostgreSQL real (T024; R-04, R-05, FR-020-023).

Sin proveedores simulados (D-10): `ToolExecutor`, `ResolutionService` y `AuditRepository` reales. El
alcance (antecedentes ya entregados al Investigador) se prepara registrando la entrega en el
`EvidenceRegistry`, sin búsqueda vectorial. Comprueba la procedencia leída de la base de datos
—confirmada por técnico, importada auténtica y sintética sin revisar—, la versión exacta, la
protección del texto entregado frente al original que conserva la base de datos, el presupuesto
temporal de la consulta y que lo entregado se persiste como fuentes con su origen.
"""

import json
import re
import uuid

import pytest
from sqlalchemy import select, text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import AnalysisSource, Ticket, TicketResolutionVersion
from incident_assistant.llm.base import ToolCallRequest
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.evidence_registry import EvidenceRegistry
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.tools.contracts import SimilarTicketData
from incident_assistant.tools.executor import ToolResultEnvelope
from tests.support.analysis_seed import SeededAnalysis
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    FICTITIOUS_SECRETS,
    seed_confirmed_resolution,
    seed_imported_resolution,
)
from tests.support.db_snapshot import take_snapshot
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req(
    "002:FR-014", "002:FR-020", "002:FR-021", "002:FR-023", "002:MVP-05", "002:R-04", "002:R-05"
)

SENSITIVE_TEXT = f"Contactar a {FICTITIOUS_PII['email']} con {FICTITIOUS_SECRETS['api_key']}"
TIMEOUT_SQL = re.compile(r"set local statement_timeout = (\d+)")


class Rig:
    def __init__(self, deps: AppDependencies) -> None:
        self.deps = deps
        self.seeded = SeededAnalysis(deps)
        self.run = AnalysisRun(
            analysis_id=self.seeded.analysis,
            ticket_id=self.seeded.ticket,
            execution_token=self.seeded.token,
            registry=EvidenceRegistry(self.seeded.ticket),
            audit=deps.audit_repository,
        )
        self.run.start_stage("investigator", max_tool_calls=8)
        self.deadline = Deadline.start(120).stage(75)

    def deliver_precedent(self, ticket_id: int, agent: str = "investigator") -> None:
        self.run.registry.record_delivered(
            agent,
            [
                SimilarTicketData(
                    ticket_id=ticket_id,
                    source_key=f"demo:INC{ticket_id}",
                    similarity=0.9,
                    matched_unit_type="description",
                    excerpt="extracto",
                    historical_category=None,
                    historical_priority=None,
                    historical_team=None,
                    status="resolved",
                )
            ],
        )

    def resolutions_of(self, ticket_id: int, *, agent: str = "investigator") -> ToolResultEnvelope:
        request = ToolCallRequest(
            f"c-{uuid.uuid4().hex[:6]}",
            "get_ticket_resolutions",
            json.dumps({"ticket_id": ticket_id}),
        )
        return self.deps.tool_executor.execute(agent, request, self.run, self.deadline)


def seed_resolutions(deps: AppDependencies, ticket_id: int) -> dict[str, int]:
    with deps.session_factory.begin() as session:
        ticket = session.get_one(Ticket, ticket_id)
        imported = seed_imported_resolution(session, ticket, external_id="RES-A")
        synthetic = seed_imported_resolution(
            session, ticket, external_id="RES-B", solution_text=SENSITIVE_TEXT
        )
        confirmed = seed_confirmed_resolution(session, ticket)
        session.flush()
        version = session.execute(
            select(TicketResolutionVersion).where(
                TicketResolutionVersion.resolution_id == synthetic.id
            )
        ).scalar_one()
        version.source_validation_status = "synthetic_unreviewed"
        return {"imported": imported.id, "synthetic": synthetic.id, "confirmed": confirmed.id}


@pytest.fixture
def rig(deps: AppDependencies) -> Rig:
    return Rig(deps)


def test_the_real_provenance_of_each_resolution_reaches_the_model_and_the_registry(
    rig: Rig,
) -> None:
    ids = seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.deliver_precedent(rig.seeded.precedent)

    envelope = rig.resolutions_of(rig.seeded.precedent)

    assert (envelope.outcome, envelope.result_status) == ("executed", "found")
    body = json.loads(envelope.payload_json)
    seen = {
        r["resolution_id"]: (r["provenance"], r["validation_status"], r["source_validation_status"])
        for r in body["resolutions"]
    }
    assert seen == {
        ids["confirmed"]: ("technician_confirmed", "technician_confirmed", None),
        ids["imported"]: ("imported", "not_validated_by_technician", None),
        ids["synthetic"]: ("imported", "not_validated_by_technician", "synthetic_unreviewed"),
    }
    assert {r["version_no"] for r in body["resolutions"]} == {1}
    delivered = {
        d.data.resolution_id: d for d in rig.run.registry.delivered_resolutions("investigator")
    }
    with rig.deps.session_factory() as session:
        version_ids = dict(
            session.execute(text("SELECT resolution_id, id FROM ticket_resolution_versions")).all()
        )
    assert {rid: d.version_id for rid, d in delivered.items()} == version_ids


def test_the_delivered_text_is_protected_while_the_database_keeps_the_original(
    rig: Rig,
) -> None:
    seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.deliver_precedent(rig.seeded.precedent)

    envelope = rig.resolutions_of(rig.seeded.precedent)

    for sensitive in (FICTITIOUS_PII["email"], *FICTITIOUS_SECRET_VALUES):
        assert sensitive not in envelope.payload_json
    assert "[EMAIL]" in envelope.payload_json and "[SECRET:" in envelope.payload_json
    with rig.deps.session_factory() as session:
        stored = session.execute(
            text(
                "SELECT solution_text FROM ticket_resolution_versions WHERE solution_text LIKE :p"
            ),
            {"p": "Contactar%"},
        ).scalar_one()
    assert FICTITIOUS_PII["email"] in stored  # el dato original local no se altera


def test_delivered_resolutions_are_persisted_as_sources_with_their_origin(rig: Rig) -> None:
    ids = seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.deliver_precedent(rig.seeded.precedent)
    rig.resolutions_of(rig.seeded.precedent)

    rig.deps.audit_repository.record_sources(
        rig.seeded.analysis, rig.seeded.token, rig.run.registry.precedent_sources()
    )
    rig.deps.audit_repository.record_resolution_sources(
        rig.seeded.analysis, rig.seeded.token, rig.run.registry.resolution_sources()
    )

    with rig.deps.session_factory() as session:
        rows = session.execute(
            text(
                "SELECT s.resolution_id, s.provenance, s.validation_status, s.version_no, "
                "v.source_validation_status FROM analysis_sources s "
                "JOIN ticket_resolution_versions v ON v.id = s.resolution_version_id "
                "WHERE s.source_kind = 'resolution'"
            )
        ).all()
        trace = session.execute(
            text("SELECT outcome, result_status, result_count, arguments FROM tool_calls")
        ).one()
    by_id = {row.resolution_id: row for row in rows}
    assert by_id[ids["synthetic"]].source_validation_status == "synthetic_unreviewed"
    assert by_id[ids["imported"]].source_validation_status is None
    assert by_id[ids["confirmed"]].provenance == "technician_confirmed"
    assert by_id[ids["imported"]].provenance == "imported"
    assert (trace.outcome, trace.result_status, trace.result_count) == ("executed", "found", 3)
    assert trace.arguments == {"ticket_id": rig.seeded.precedent}


def test_a_precedent_without_resolutions_is_no_resolutions_not_a_failure(rig: Rig) -> None:
    rig.deliver_precedent(rig.seeded.precedent)

    envelope = rig.resolutions_of(rig.seeded.precedent)

    assert (envelope.outcome, envelope.result_status) == ("executed", "no_resolutions")
    assert json.loads(envelope.payload_json)["resolutions"] == []
    assert rig.run.registry.resolution_sources() == []


def test_a_precedent_that_was_not_delivered_is_never_queried(rig: Rig) -> None:
    seed_resolutions(rig.deps, rig.seeded.precedent)

    with captured_sql(rig.deps.engine) as statements:
        envelope = rig.resolutions_of(rig.seeded.precedent)

    assert envelope.outcome == "rejected_out_of_scope"
    assert not any("ticket_resolution" in statement for statement in statements)


def test_the_analyzed_ticket_resolutions_are_out_of_scope_even_if_they_exist(rig: Rig) -> None:
    seed_resolutions(rig.deps, rig.seeded.ticket)

    with captured_sql(rig.deps.engine) as statements:
        envelope = rig.resolutions_of(rig.seeded.ticket)

    assert envelope.outcome == "rejected_out_of_scope"
    assert not any("ticket_resolution" in statement for statement in statements)


def test_a_precedent_delivered_only_to_the_triage_is_out_of_scope_for_the_investigator(
    rig: Rig,
) -> None:
    seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.deliver_precedent(rig.seeded.precedent, agent="triage")

    assert rig.resolutions_of(rig.seeded.precedent).outcome == "rejected_out_of_scope"


def test_the_triage_is_not_authorized_to_read_resolutions(rig: Rig) -> None:
    seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.run.start_stage("triage", max_tool_calls=4)
    rig.deliver_precedent(rig.seeded.precedent, agent="triage")

    envelope = rig.resolutions_of(rig.seeded.precedent, agent="triage")

    assert envelope.outcome == "rejected_unauthorized"


def test_the_remaining_time_bounds_the_resolutions_query(deps: AppDependencies) -> None:
    tight = Rig(deps)
    tight.deadline = Deadline.start(2).stage(2)
    seed_resolutions(deps, tight.seeded.precedent)
    tight.deliver_precedent(tight.seeded.precedent)

    with captured_sql(deps.engine) as statements:
        tight.resolutions_of(tight.seeded.precedent)

    milliseconds = [int(m.group(1)) for s in statements if (m := TIMEOUT_SQL.search(s))]
    assert milliseconds and all(1 <= value <= 2000 for value in milliseconds)


def test_reading_resolutions_never_modifies_the_original_data(rig: Rig) -> None:
    seed_resolutions(rig.deps, rig.seeded.precedent)
    rig.deliver_precedent(rig.seeded.precedent)
    before = take_snapshot(rig.deps.engine)

    rig.resolutions_of(rig.seeded.precedent)

    changed = take_snapshot(rig.deps.engine).diff(before)
    # Solo cambia la traza de la herramienta; ningún dato original ni fuente.
    assert not [name for name in changed if "resolution" in name or "ticket" in name.split(":")[1]]
    with rig.deps.session_factory() as session:
        assert session.scalar(select(AnalysisSource.id)) is None
