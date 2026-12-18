"""Aceptación de US5 (resoluciones confirmadas y retroalimentación) vía API y PostgreSQL (T044).

Un test por escenario US5-AS1…AS6 y AS8, más SC-009. Los tickets se importan con la CLI de 001 (el
mismo camino que la reimportación del AS8); no hay orquestador ni LLM. Sin proveedores simulados
(CO1): `EMBEDDING_PROVIDER=none` ⇒ indexación `disabled`; un cliente `OpenAI` real contra un puerto
cerrado ⇒ `pending`; un estado de índice sembrado por SQL ⇒ `unchanged` sin recálculo. La
indexación efectiva de US5-AS4 y el ciclo AS7 requieren embeddings reales y se acreditan en T045.
"""

import ast
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main as import_main
from incident_assistant.cli.sync_index import main as sync_index
from incident_assistant.resolutions import service as resolution_service_module
from tests.support.analysis_api_seed import seed_full_analysis
from tests.support.auth import (
    API,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    rendered_logs,
)
from tests.support.builders import build_resolution, build_ticket
from tests.support.confirmed_resolutions import (
    confirmed_rows,
    index_documents,
    seed_index_state,
    ticket_state,
    unreachable_embedding_provider,
)
from tests.support.db_snapshot import take_snapshot
from tests.support.decision_seed import PROPOSED_TEAM, add_analysis
from tests.support.importing import rows, write_json_batch

pytestmark = pytest.mark.req(
    "002:FR-033",
    "002:FR-034",
    "002:FR-035",
    "002:FR-036",
    "002:FR-037",
    "002:SC-009",
    "KB-01",
    "KB-02",
    "KB-03",
    "KB-04",
    "KB-05",
    "KB-06",
    "IMP-06",
)

HUMAN = {
    "solution_text": "Renovar el certificado del cliente VPN y reiniciar el equipo.",
    "steps_text": "1. Renovar el certificado.\n2. Reiniciar.",
}


def tickets(*, changed: bool = False) -> list[dict[str, Any]]:
    """INC-OPEN (abierto, no elegible), INC-DONE (resuelto) e INC-NET (equipo del catálogo)."""
    return [
        build_ticket(
            "INC-OPEN",
            status="New",
            description="Descripción reescrita en el origen" if changed else "La VPN no conecta.",
            summary="Resumen original abierto.",
        ),
        build_ticket(
            "INC-DONE",
            status="Resolved",
            summary="Resumen original resuelto.",
            resolutions=[build_resolution("RES-1", solution="Reiniciar el servicio.")],
        ),
        build_ticket("INC-NET", status="Closed", assignment_group=PROPOSED_TEAM),
    ]


class World:
    def __init__(
        self, deps: AppDependencies, capsys: pytest.CaptureFixture[str], tmp: Path
    ) -> None:
        self.deps = deps
        self.engine: Engine = deps.engine
        self._capsys = capsys
        self._tmp = tmp
        self.user_id = create_user(deps)
        self.client: TestClient = make_client(deps)
        self.headers = bearer(login(self.client))

    def import_tickets(self, batch: list[dict[str, Any]], *, index: bool = True) -> None:
        """Importación con la CLI de 001; `index=False` (`--no-index`) no llama al proveedor."""
        self._capsys.readouterr()
        path = write_json_batch(self._tmp, batch)
        options = [] if index else ["--no-index"]
        code = import_main(["--output", "json", "--file", str(path), *options], self.deps)
        report = json.loads(self._capsys.readouterr().out)
        assert code == report["exit_code"] == 0, report

    def ticket_id(self, external_id: str) -> int:
        found = rows(self.engine, "SELECT id FROM tickets WHERE external_id = :e", e=external_id)
        return int(found[0]["id"])

    def url(self, ticket_id: int) -> str:
        return f"{API}/tickets/{ticket_id}/resolution"

    def register(self, ticket_id: int, **body: Any) -> Any:
        return self.client.post(self.url(ticket_id), json=HUMAN | body, headers=self.headers)

    def correct(self, ticket_id: int, expected: int, reason: str, **body: Any) -> Any:
        payload = HUMAN | {"expected_version_no": expected, "change_reason": reason} | body
        return self.client.put(self.url(ticket_id), json=payload, headers=self.headers)

    def get(self, path: str) -> Any:
        return self.client.get(f"{API}{path}", headers=self.headers)


def make_world(
    deps: AppDependencies, capsys: pytest.CaptureFixture[str], tmp: Path, *, index: bool = True
) -> World:
    world = World(deps, capsys, tmp)
    world.import_tickets(tickets(), index=index)
    return world


@pytest.fixture
def world(deps: AppDependencies, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> World:
    return make_world(deps, capsys, tmp_path)


@pytest.fixture
def unreachable_world(
    make_deps: Callable[..., Any], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> World:
    return make_world(make_deps(unreachable_embedding_provider()), capsys, tmp_path, index=False)


# --- AS1 -------------------------------------------------------------------------------------


@pytest.mark.req("002:US5-AS1")
def test_as1_a_registered_resolution_is_confirmed_by_the_authenticated_technician(
    world: World,
) -> None:
    ticket_id = world.ticket_id("INC-OPEN")

    response = world.register(ticket_id)

    assert response.status_code == 201, response.text
    (row,) = confirmed_rows(world.engine)
    assert (row["provenance"], row["validation_status"]) == (
        "technician_confirmed",
        "technician_confirmed",
    )
    assert row["ticket_id"] == ticket_id
    assert row["confirmed_by_user_id"] == row["created_by_user_id"] == world.user_id
    assert row["confirmed_at"] is not None and row["created_at"] is not None
    assert (row["solution_text"], row["steps_text"]) == (
        HUMAN["solution_text"],
        HUMAN["steps_text"],
    )
    assert (row["diagnosis"], row["references_text"]) == (None, None)  # opcionales
    body = world.get(f"/tickets/{ticket_id}/resolution").json()
    assert body["versions"][0]["created_by"] == {"id": world.user_id, "display_name": "Ana Técnica"}


# --- AS2 -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"solution_text": ""},
        {"solution_text": "   "},
        {"solution_text": None},
        {"solution_text": "x" * 20_001},
        {"diagnosis": "x" * 20_001},
        {"steps_text": "x" * 20_001},
        {"references_text": "x" * 20_001},
    ],
    ids=["empty", "blank", "missing", "solution", "diagnosis", "steps", "references"],
)
@pytest.mark.req("002:US5-AS2")
def test_as2_invalid_forms_are_rejected_identifiably_and_persist_nothing(
    world: World, body: dict[str, Any]
) -> None:
    ticket_id = world.ticket_id("INC-OPEN")
    before = take_snapshot(world.engine)

    error = error_body(world.register(ticket_id, **body), 422, "validation_error")

    assert error["details"] and all("field" in d and "code" in d for d in error["details"])
    assert take_snapshot(world.engine).diff(before) == []


# --- AS3 -------------------------------------------------------------------------------------


@pytest.mark.req("002:US5-AS3")
def test_as3_a_correction_becomes_current_and_the_previous_version_stays_consultable(
    world: World,
) -> None:
    ticket_id = world.ticket_id("INC-OPEN")
    world.register(ticket_id)
    corrector = create_user(world.deps, "luis.tecnico", display_name="Luis Técnico")
    world.headers = bearer(login(world.client, "luis.tecnico"))

    response = world.correct(
        ticket_id, 1, "Faltaba renovar la CA.", solution_text="Renovar CA y certificado."
    )

    assert response.status_code == 200, response.text
    current, previous = response.json()["resolution"]["versions"]
    assert (current["version_no"], current["is_current"]) == (2, True)
    assert current["created_by"]["id"] == corrector
    assert current["change_reason"] == "Faltaba renovar la CA." and current["created_at"]
    assert (previous["version_no"], previous["is_current"]) == (1, False)
    assert previous["solution_text"] == HUMAN["solution_text"]
    assert previous["superseded_at"] is not None
    detail = world.get(f"/tickets/{ticket_id}").json()
    (confirmed,) = [r for r in detail["resolutions"] if r["provenance"] == "technician_confirmed"]
    assert (confirmed["version_no"], confirmed["solution_text"]) == (2, "Renovar CA y certificado.")
    resolution_id = response.json()["resolution"]["resolution_id"]
    historic = world.deps.resolution_service.get_resolution_version(resolution_id, 1)
    assert historic is not None and historic.solution_text == HUMAN["solution_text"]


# --- AS4 (parte determinista; la indexación efectiva se acredita en T045) --------------------


def test_as4_an_open_ticket_becomes_eligible_without_changing_its_status(world: World) -> None:
    ticket_id = world.ticket_id("INC-OPEN")
    before = ticket_state(world.engine, ticket_id)
    assert before["is_search_eligible"] is False

    indexing = world.register(ticket_id).json()["indexing"]

    after = ticket_state(world.engine, ticket_id)
    assert indexing == {"status": "disabled", "eligible": True, "code": None}
    assert after["is_search_eligible"] is True
    assert (after["status"], after["source_status"], after["source_fingerprint"]) == (
        before["status"],
        before["source_status"],
        before["source_fingerprint"],
    )


def test_as4_an_already_indexed_ticket_with_unchanged_text_recalculates_nothing(
    unreachable_world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world = unreachable_world
    ticket_id = world.ticket_id("INC-DONE")
    seed_index_state(world.deps, ticket_id)
    caplog.set_level(logging.DEBUG)

    registered = world.register(ticket_id).json()["indexing"]
    corrected = world.correct(ticket_id, 1, "Precisión").json()["indexing"]

    assert registered["status"] == corrected["status"] == "unchanged"
    assert {row["status"] for row in index_documents(world.engine, ticket_id)} == {"indexed"}
    logs = rendered_logs(caplog.records)
    assert "embedding_call" not in logs and "llm_call" not in logs


# --- AS5 -------------------------------------------------------------------------------------


@pytest.mark.req("002:US5-AS5")
def test_as5_an_embedding_failure_keeps_the_resolution_and_leaves_indexing_pending(
    unreachable_world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world = unreachable_world
    ticket_id = world.ticket_id("INC-OPEN")
    pending_before = world.deps.embedding_service.count_pending()  # importados con --no-index

    response = world.register(ticket_id)

    assert response.status_code == 201
    indexing = response.json()["indexing"]
    assert indexing["status"] == "pending" and indexing["code"] is not None
    assert indexing["eligible"] is True
    assert len(confirmed_rows(world.engine)) == 1
    assert world.get(f"/tickets/{ticket_id}/resolution").status_code == 200
    assert world.deps.embedding_service.count_pending() == pending_before + 1
    assert {row["status"] for row in index_documents(world.engine, ticket_id)} <= {
        "pending",
        "failed",
    }
    capsys.readouterr()
    assert sync_index(["--pending"], world.deps) == 3  # el proveedor sigue sin responder
    assert json.loads(capsys.readouterr().out)["pending_remaining"] == pending_before + 1
    assert len(confirmed_rows(world.engine)) == 1


# --- AS6 y SC-009 ----------------------------------------------------------------------------


def ai_texts(result: dict[str, Any]) -> list[str]:
    texts = [cause["description"] for cause in result["possible_causes"]]
    for step in result["steps"]:
        texts.append(step["description"])
        if step.get("quoted_reference"):
            texts.append(step["quoted_reference"])
    return texts


@pytest.mark.req("002:US5-AS6")
def test_as6_no_ai_recommendation_becomes_a_confirmed_resolution(world: World) -> None:
    seeded = seed_full_analysis(
        world.deps, world.user_id, ticket_external_id="INC-AI", investigation_ok=True
    )
    analysis_before = world.get(f"/analyses/{seeded.analysis_id}").json()
    generated = ai_texts(analysis_before["investigation"]["result"])
    assert generated  # el análisis sí contiene recomendaciones de IA

    error_body(world.get(f"/tickets/{seeded.ticket_id}/resolution"), 404, "resolution_not_found")
    assert world.register(seeded.ticket_id).status_code == 201

    stored = confirmed_rows(world.engine)
    persisted = " ".join(
        str(row[field] or "")
        for row in stored
        for field in ("solution_text", "diagnosis", "steps_text", "references_text")
    )
    assert not [text for text in generated if text in persisted]  # SC-009: 0 textos de IA
    (mine,) = [row for row in stored if row["ticket_id"] == seeded.ticket_id]
    assert mine["solution_text"] == HUMAN["solution_text"]
    assert world.get(f"/analyses/{seeded.analysis_id}").json() == analysis_before


def test_sc009_the_resolution_service_has_no_dependency_on_ai_layers() -> None:
    tree = ast.parse(Path(resolution_service_module.__file__).read_text("utf-8"))
    imported = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}

    layers = ("agents", "tools", "orchestration", "llm")
    assert not [m for m in imported if any(m.startswith(f"incident_assistant.{x}") for x in layers)]


# --- AS8 -------------------------------------------------------------------------------------


@pytest.mark.req("002:US5-AS8")
def test_as8_reimporting_preserves_confirmed_resolutions_versions_and_human_decisions(
    world: World,
) -> None:
    ticket_id = world.ticket_id("INC-OPEN")
    world.register(ticket_id)
    world.correct(ticket_id, 1, "Corrección")
    analysis_id = add_analysis(world.deps, world.user_id, ticket_id)
    decided = world.client.post(
        f"{API}/analyses/{analysis_id}/decision",
        json={"decision": "approved"},
        headers=world.headers,
    )
    assert decided.status_code == 201, decided.text
    resolutions_before = confirmed_rows(world.engine)
    decisions_before = rows(world.engine, "SELECT * FROM approval_decisions ORDER BY id")
    analyses_before = rows(world.engine, "SELECT * FROM analyses ORDER BY id")

    world.import_tickets(tickets(changed=True))

    assert confirmed_rows(world.engine) == resolutions_before
    assert rows(world.engine, "SELECT * FROM approval_decisions ORDER BY id") == decisions_before
    assert rows(world.engine, "SELECT * FROM analyses ORDER BY id") == analyses_before
    state = ticket_state(world.engine, ticket_id)
    assert state["description"] == "Descripción reescrita en el origen"
    assert state["is_search_eligible"] is True
