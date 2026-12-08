"""CLI `sync_index --pending` sobre PostgreSQL real y sin proveedores simulados (T041; CO1).

Sin pendientes ⇒ 0 llamadas y código 0; pendientes con el proveedor desactivado ⇒ código 3;
pendientes con un proveedor real inalcanzable ⇒ código 3 y `pending_remaining`. Nunca crea
`ingestion_jobs`. El camino de éxito (pendientes ⇒ indexados) requiere embeddings reales y se
comprueba en T045 (`tests/provider/test_provider_kb_cycle.py`).
"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.sync_index import main
from incident_assistant.resolutions.service import ResolutionDraft
from incident_assistant.tickets.views import UserRef
from tests.support.auth import create_user, rendered_logs
from tests.support.builders import build_ticket
from tests.support.confirmed_resolutions import index_documents, unreachable_embedding_provider
from tests.support.importing import import_json, scalar
from tests.support.retrieval import ticket_id_of

pytestmark = pytest.mark.req("002:FR-036", "KB-04", "IMP-05")


def jobs(deps: AppDependencies) -> int:
    return int(scalar(deps.engine, "SELECT count(*) FROM ingestion_jobs"))


def confirm_open_ticket(deps: AppDependencies, tmp_path: Path, external_id: str) -> int:
    """Ticket abierto que pasa a elegible al registrar su resolución: queda sin indexar."""
    import_json(deps, tmp_path, [build_ticket(external_id, status="New")])
    ticket_id = ticket_id_of(deps.engine, external_id)
    user = UserRef(create_user(deps, f"tec.{external_id.lower()}"), "x")
    deps.resolution_service.register_confirmed(
        ticket_id, ResolutionDraft("Reinstalar el cliente."), author=user
    )
    return ticket_id


def run(deps: AppDependencies, argv: list[str], capsys: pytest.CaptureFixture[str]) -> Any:
    capsys.readouterr()
    code = main(argv, deps)
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture
def unreachable_deps(make_deps: Callable[..., Any]) -> AppDependencies:
    deps: AppDependencies = make_deps(unreachable_embedding_provider())
    return deps


def test_without_pending_tickets_exits_0_without_provider_calls(
    unreachable_deps: AppDependencies,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = jobs(unreachable_deps)

    with caplog.at_level(logging.INFO):
        code, summary = run(unreachable_deps, ["--pending"], capsys)

    assert code == 0
    assert summary == {
        "tickets_indexed": 0,
        "units_indexed": 0,
        "failures": 0,
        "pending_remaining": 0,
    }
    assert "embedding_call" not in rendered_logs(caplog.records)
    assert jobs(unreachable_deps) == before


def test_pending_tickets_with_the_provider_disabled_exit_with_3(
    deps: AppDependencies, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    confirm_open_ticket(deps, tmp_path, "INC-OPEN")
    before = jobs(deps)

    code, summary = run(deps, ["--pending"], capsys)

    assert code == 3
    assert summary["pending_remaining"] == 1 and summary["tickets_indexed"] == 0
    assert jobs(deps) == before


def test_pending_tickets_with_an_unreachable_provider_exit_with_3_and_stay_pending(
    unreachable_deps: AppDependencies, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps = unreachable_deps
    first = confirm_open_ticket(deps, tmp_path, "INC-A")
    confirm_open_ticket(deps, tmp_path, "INC-B")
    before = jobs(deps)

    code, summary = run(deps, ["--pending", "--limit", "1"], capsys)

    assert code == 3
    assert summary["tickets_indexed"] == 0 and summary["units_indexed"] == 0
    assert summary["failures"] >= 1
    assert summary["pending_remaining"] == 2
    assert {row["status"] for row in index_documents(deps.engine, first)} <= {"pending", "failed"}
    assert jobs(deps) == before


def test_incorrect_usage_exits_with_2(
    deps: AppDependencies, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--limit", "3"], deps) == 2
    assert main(["--pending", "--limit", "-1"], deps) == 2
