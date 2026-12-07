"""Aceptación de US4 (decisión humana de la propuesta de asignación) vía API y PostgreSQL real.

Un test por escenario US4-AS1…AS6 y SC-007. Los tickets se importan con la CLI de 001 (el mismo
camino que la reimportación del AS6) y los análisis se **siembran** en la base de datos: no hay
orquestador, LLM ni embeddings, así que no se consume ningún proveedor de IA (RA-02, FR-032).
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main
from tests.support.auth import (
    API,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    rendered_logs,
)
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.db_snapshot import take_snapshot
from tests.support.decision_seed import add_analysis
from tests.support.importing import rows, write_json_batch

pytestmark = pytest.mark.req("002:FR-030", "002:FR-031", "002:FR-032", "AC-03", "MVP-08", "IMP-06")

PROPOSED = "Network Support"
OTHER = "Service Desk L2"
DECISION_TABLES = ("approval_decisions",)


def tickets(*, changed: bool = False) -> list[dict[str, Any]]:
    """INC-A (analizado), INC-B (aporta el equipo propuesto al catálogo) e INC-C."""
    return [
        build_ticket(
            "INC-A",
            status="In Progress",
            category="Red",
            priority="2 - High",
            assignment_group=OTHER,
            description="Descripción reescrita en el origen" if changed else "Original A",
            history=[build_history_entry("J-A1")],
            resolutions=[build_resolution("RES-A1")],
        ),
        build_ticket("INC-B", status="Resolved", assignment_group=PROPOSED),
        build_ticket("INC-C", status="Closed", assignment_group=OTHER),
    ]


class World:
    """API, base de datos y CLI de importación sobre una única base de pruebas."""

    def __init__(
        self,
        deps: AppDependencies,
        engine: Engine,
        capsys: pytest.CaptureFixture[str],
        tmp: Path,
    ) -> None:
        self.deps = deps
        self.engine = engine
        self._capsys = capsys
        self._tmp = tmp
        self.user_id = create_user(deps)
        self.client = make_client(deps)
        self.headers = bearer(login(self.client))

    def import_tickets(self, batch: list[dict[str, Any]]) -> dict[str, Any]:
        path = write_json_batch(self._tmp, batch)
        code = main(["--output", "json", "--file", str(path)], self.deps)
        report: dict[str, Any] = json.loads(self._capsys.readouterr().out)
        assert code == report["exit_code"] == 0, report
        return report

    def ticket_id(self, external_id: str) -> int:
        found = rows(self.engine, "SELECT id FROM tickets WHERE external_id = :e", e=external_id)
        return int(found[0]["id"])

    def analysis(self, external_id: str = "INC-A", **options: Any) -> int:
        return add_analysis(self.deps, self.user_id, self.ticket_id(external_id), **options)

    def decide(
        self, analysis_id: int, body: dict[str, Any], client: TestClient | None = None
    ) -> Any:
        return (client or self.client).post(
            f"{API}/analyses/{analysis_id}/decision", json=body, headers=self.headers
        )

    def ticket(self, ticket_id: int) -> dict[str, Any]:
        response = self.client.get(f"{API}/tickets/{ticket_id}", headers=self.headers)
        assert response.status_code == 200
        return dict(response.json())

    def analysis_detail(self, analysis_id: int) -> dict[str, Any]:
        response = self.client.get(f"{API}/analyses/{analysis_id}", headers=self.headers)
        assert response.status_code == 200
        return dict(response.json())

    def stored(self) -> list[dict[str, Any]]:
        return rows(self.engine, "SELECT * FROM approval_decisions ORDER BY id")


@pytest.fixture
def world(
    deps: AppDependencies,
    db_engine: Engine,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> World:
    scene = World(deps, db_engine, capsys, tmp_path)
    scene.import_tickets(tickets())
    return scene


def assert_complete_record(
    stored: dict[str, Any], body: dict[str, Any], world: World, decision: str
) -> None:
    """Autor, instante, propuesta original y decisión final persistidos (SC-007)."""
    assert stored["decision"] == decision
    assert stored["decided_by_user_id"] == world.user_id
    assert stored["decided_at"] is not None
    assert (stored["proposed_team"], stored["proposed_category"], stored["proposed_priority"]) == (
        PROPOSED,
        "Red",
        "2 - High",
    )
    assert body["decided_by"]["id"] == world.user_id and body["decided_at"]
    assert body["proposed"] == {"team": PROPOSED, "category": "Red", "priority": "2 - High"}


@pytest.mark.req("US4-AS1")
def test_us4_as1_approval_is_persisted_with_author_instant_and_original_proposal(
    world: World,
) -> None:
    analysis = world.analysis()

    response = world.decide(analysis, {"decision": "approved"})

    assert response.status_code == 201, response.text
    body = response.json()
    (stored,) = world.stored()
    assert_complete_record(stored, body, world, "approved")
    assert stored["final_team"] == PROPOSED == body["final_team"]


@pytest.mark.req("US4-AS2")
def test_us4_as2_modification_requires_another_catalog_team_and_a_comment(world: World) -> None:
    analysis = world.analysis()

    no_comment = world.decide(analysis, {"decision": "modified", "final_team": OTHER})
    same_team = world.decide(
        analysis, {"decision": "modified", "final_team": PROPOSED, "comment": "x"}
    )
    outside = world.decide(
        analysis, {"decision": "modified", "final_team": "Equipo inexistente", "comment": "x"}
    )
    assert [r.status_code for r in (no_comment, same_team, outside)] == [422, 422, 422]
    assert not world.stored()

    response = world.decide(
        analysis,
        {"decision": "modified", "final_team": OTHER, "comment": "Lo valida Service Desk."},
    )

    assert response.status_code == 201, response.text
    (stored,) = world.stored()
    assert_complete_record(stored, response.json(), world, "modified")
    assert (stored["final_team"], stored["comment"]) == (OTHER, "Lo valida Service Desk.")


@pytest.mark.req("US4-AS3")
def test_us4_as3_rejection_requires_a_comment_and_stores_no_final_team(world: World) -> None:
    analysis = world.analysis()

    assert world.decide(analysis, {"decision": "rejected"}).status_code == 422
    assert not world.stored()
    response = world.decide(analysis, {"decision": "rejected", "comment": "No procede."})

    assert response.status_code == 201, response.text
    (stored,) = world.stored()
    assert_complete_record(stored, response.json(), world, "rejected")
    assert stored["final_team"] is None and stored["comment"] == "No procede."


@pytest.mark.req("US4-AS4")
def test_us4_as4_original_ticket_and_analysis_are_untouched_and_displayed_separately(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    analysis = world.analysis()
    ticket_id = world.ticket_id("INC-A")
    ticket_before = world.ticket(ticket_id)
    analysis_before = world.analysis_detail(analysis)
    caplog.set_level(logging.DEBUG)
    snapshot_before = take_snapshot(world.engine)

    response = world.decide(analysis, {"decision": "approved"})
    assert response.status_code == 201

    changed = take_snapshot(world.engine).diff(snapshot_before)
    assert changed and all(name.split(":")[1].startswith("approval_decisions") for name in changed)
    ticket_after = world.ticket(ticket_id)
    assert ticket_after["ticket"] == ticket_before["ticket"]
    assert ticket_after["ticket"]["assignment_group"] == OTHER
    assert ticket_after["latest_decision"]["final_team"] == PROPOSED  # decisión ≠ equipo del ticket
    analysis_after = world.analysis_detail(analysis)
    assert analysis_after["decision"]["proposed"]["team"] == PROPOSED
    assert analysis_before["decision"] is None
    unchanged = {k: v for k, v in analysis_after.items() if k != "decision"}
    assert unchanged == {k: v for k, v in analysis_before.items() if k != "decision"}
    assert analysis_after["triage"]["result"]["team"]["value"] == PROPOSED
    logs = rendered_logs(caplog.records)
    assert "llm_call" not in logs and "embedding_call" not in logs


@pytest.mark.req("US4-AS5")
def test_us4_as5_no_valid_proposal_and_existing_decision_are_rejected_with_a_reason(
    world: World,
) -> None:
    failed = world.analysis(valid_proposal=False)
    error_body(
        world.decide(failed, {"decision": "rejected", "comment": "x"}), 409, "no_valid_proposal"
    )
    decided = world.analysis()
    first = world.decide(decided, {"decision": "approved"}).json()

    error = error_body(
        world.decide(decided, {"decision": "rejected", "comment": "Otra"}),
        409,
        "decision_already_exists",
    )

    assert error["details"] == [{"decision_id": first["id"]}]
    assert [row["id"] for row in world.stored()] == [first["id"]]


@pytest.mark.req("US4-AS5")
def test_us4_as5_teams_that_left_the_catalog_are_rejected_also_when_approving(
    world: World,
) -> None:
    retired = world.analysis(team="Equipo retirado")

    approve = world.decide(retired, {"decision": "approved"})
    modify = world.decide(
        retired, {"decision": "modified", "final_team": "Otro equipo retirado", "comment": "x"}
    )

    for response in (approve, modify):
        error = error_body(response, 422, "validation_error")
        assert error["details"][0]["code"] == "team_not_in_catalog"
    assert not world.stored()


@pytest.mark.req("US4-AS5")
def test_us4_as5_concurrent_submissions_keep_exactly_one_decision(world: World) -> None:
    analysis = world.analysis()
    clients = [make_client(world.deps) for _ in range(6)]

    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(
            pool.map(lambda c: world.decide(analysis, {"decision": "approved"}, c), clients)
        )

    codes = sorted(r.status_code for r in responses)
    assert codes == [201, 409, 409, 409, 409, 409]
    assert len(world.stored()) == 1
    winner = next(r for r in responses if r.status_code == 201).json()
    for loser in (r for r in responses if r.status_code == 409):
        assert loser.json()["error"]["details"] == [{"decision_id": winner["id"]}]


@pytest.mark.req("US4-AS6", "SC-007")
def test_us4_as6_decisions_are_identical_after_reimporting_with_the_001_cli(world: World) -> None:
    approved = world.analysis()
    modified = world.analysis("INC-B", team=OTHER)
    rejected = world.analysis("INC-C")
    world.decide(approved, {"decision": "approved"})
    world.decide(modified, {"decision": "modified", "final_team": PROPOSED, "comment": "Cambio."})
    world.decide(rejected, {"decision": "rejected", "comment": "No procede."})
    before = world.stored()
    analyses_before = rows(world.engine, "SELECT * FROM analyses ORDER BY id")
    assert [row["decision"] for row in before] == ["approved", "modified", "rejected"]

    report = world.import_tickets(tickets(changed=True))

    assert report["counts"]["tickets"]["updated"] >= 1
    assert world.stored() == before
    assert rows(world.engine, "SELECT * FROM analyses ORDER BY id") == analyses_before
    ticket = world.ticket(world.ticket_id("INC-A"))
    assert ticket["ticket"]["description"] == "Descripción reescrita en el origen"
    assert ticket["latest_decision"]["decision"] == "approved"
    assert ticket["latest_analysis"]["ticket_changed_since_analysis"] is True


@pytest.mark.req("SC-007")
def test_sc007_every_decision_type_is_complete_unique_and_immutable(world: World) -> None:
    for decision, extra in (
        ("approved", {}),
        ("modified", {"final_team": OTHER, "comment": "Motivo."}),
        ("rejected", {"comment": "No procede."}),
    ):
        analysis = world.analysis()
        response = world.decide(analysis, {"decision": decision, **extra})
        assert response.status_code == 201, response.text
        (stored,) = [row for row in world.stored() if row["analysis_id"] == analysis]
        assert_complete_record(stored, response.json(), world, decision)

    assert len(world.stored()) == 3
    with pytest.raises(DBAPIError), world.engine.begin() as connection:
        connection.execute(text("UPDATE approval_decisions SET comment = 'otro'"))
    with pytest.raises(DBAPIError), world.engine.begin() as connection:
        connection.execute(text("DELETE FROM approval_decisions"))
    assert len(world.stored()) == 3
