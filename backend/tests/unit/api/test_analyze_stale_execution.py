"""`POST analyze` ante `StaleExecution` (T028): `201` con el análisis concreto que se perdió.

Prueba unitaria con un orquestador simulado (los dobles solo se usan en la capa unitaria): la
ejecución pierde la propiedad porque la recuperación cerró el análisis como `failed`/`interrupted`.
La API debe describir **ese** análisis (creado y cerrado), no otro más reciente.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from incident_assistant.api.app import create_app
from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import Analysis
from incident_assistant.orchestration.audit import StaleExecution
from tests.support.auth import API, bearer, create_user, login
from tests.support.builders import seed_ticket

pytestmark = pytest.mark.req("002:FR-010", "002:FR-012", "RA-02")


class LosesOwnership:
    def __init__(self, analysis_id: int) -> None:
        self._analysis_id = analysis_id

    def analyze(self, _ticket_id: int, _requested_by: Any) -> Any:
        error = StaleExecution()
        error.analysis_id = self._analysis_id
        raise error


def _analysis(ticket_id: int, user_id: int, status: str, requested: datetime) -> Analysis:
    closed = status != "running"
    return Analysis(
        ticket_id=ticket_id,
        requested_by_user_id=user_id,
        status=status,
        status_reason="interrupted" if closed else None,
        requested_at=requested,
        finished_at=requested + timedelta(seconds=1) if closed else None,
        duration_ms=1000 if closed else None,
        execution_token=uuid.uuid4(),
        ticket_fingerprint="a" * 64,
        history_fingerprint="a" * 64,
        triage_status="failed" if closed else "running",
        triage_reason="interrupted" if closed else None,
        investigation_status="failed" if closed else "pending",
        investigation_reason="interrupted" if closed else None,
        config_snapshot={},
    )


def test_a_lost_execution_returns_201_with_the_interrupted_analysis(deps: AppDependencies) -> None:
    user_id = create_user(deps)
    old = datetime.now(UTC) - timedelta(hours=1)
    with deps.session_factory.begin() as session:
        ticket_id = seed_ticket(session, "INC0000600").id
        lost = _analysis(ticket_id, user_id, "failed", old)
        newer = _analysis(ticket_id, user_id, "running", datetime.now(UTC))
        session.add_all([lost, newer])
        session.flush()
        lost_id = lost.id
    client = TestClient(
        create_app(replace(deps, analysis_orchestrator=LosesOwnership(lost_id))),  # type: ignore[arg-type]
        raise_server_exceptions=False,
    )

    response = client.post(f"{API}/tickets/{ticket_id}/analyze", headers=bearer(login(client)))

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == lost_id
    assert (body["status"], body["status_reason"]) == ("failed", "interrupted")
    assert body["finished_at"] is not None
