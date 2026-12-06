"""Fallo real del proveedor de lenguaje contra un puerto cerrado (T028; US6-AS1; RA-02, AC-05).

`LLM_PROVIDER=openai` con una clave **ficticia fijada por el propio test** (nunca leída del
entorno) y `OPENAI_BASE_URL` apuntando a un puerto local cerrado: la conexión se rechaza de verdad
y no hay ningún consumo externo. Se comprueba el análisis completo a través de la API: etapas
fallidas con motivo, intentos trazados, estado final explícito dentro del plazo y sin datos
inconsistentes.
"""

import time
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from incident_assistant.db.models import AgentRun, Analysis
from tests.support.auth import API, bearer, create_user, login, make_client
from tests.support.builders import seed_ticket

pytestmark = pytest.mark.req(
    "002:FR-008", "002:FR-010", "002:FR-012", "002:FR-041", "002:US6-AS1", "RA-02", "AC-05"
)

DUMMY_KEY = SecretStr("sk-ficticia-solo-para-pruebas-sin-red")
CLOSED_PORT_URL = "http://127.0.0.1:9/v1"
ANALYSIS_TIMEOUT_SECONDS = 120.0  # valor por defecto de la configuración


def test_unreachable_provider_ends_explicitly_without_inconsistent_data(
    make_deps: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", CLOSED_PORT_URL)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    deps = make_deps(
        None,
        embedding_provider="none",
        llm_provider="openai",
        openai_api_key=DUMMY_KEY,
    )
    create_user(deps)
    with deps.session_factory.begin() as session:
        ticket_id = seed_ticket(session, "INC0000500", status="new").id
    client = make_client(deps)
    headers = bearer(login(client))

    started = time.monotonic()
    response = client.post(f"{API}/tickets/{ticket_id}/analyze", headers=headers)
    elapsed = time.monotonic() - started

    assert response.status_code == 201, response.text
    body = response.json()
    assert elapsed < ANALYSIS_TIMEOUT_SECONDS
    assert body["status"] == "failed"
    assert body["triage"]["status"] == "failed"
    assert body["triage"]["reason"] == "llm_unavailable"
    assert body["triage"]["result"] is None
    assert body["triage"]["has_valid_team_proposal"] is False
    assert body["investigation"]["result"] is None
    assert body["investigation"]["evidence_situation"] is None
    assert body["investigation"]["status"] in {"failed", "skipped"}
    assert body["finished_at"] is not None

    trace = client.get(f"{API}/analyses/{body['id']}/trace", headers=headers).json()
    triage = trace["stages"][0]
    assert triage["status"] == "failed"
    assert triage["reason"] == "llm_unavailable"
    assert len(triage["llm_calls"]) >= 1
    assert {call["error_code"] for call in triage["llm_calls"]} == {"llm_connection_error"}
    assert {call["status"] for call in triage["llm_calls"]} == {"error"}

    detail = client.get(f"{API}/analyses/{body['id']}", headers=headers).json()
    assert detail["status"] == body["status"]
    latest = client.get(f"{API}/tickets/{ticket_id}/analyses?latest=true", headers=headers).json()
    assert [item["id"] for item in latest] == [body["id"]]

    with deps.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Analysis)) == 1
        assert (
            session.scalar(
                select(func.count()).select_from(Analysis).where(Analysis.status == "running")
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count()).select_from(AgentRun).where(AgentRun.status == "running")
            )
            == 0
        )
        stages = session.execute(select(AgentRun.agent, AgentRun.status)).all()
        assert all(status in {"failed", "completed", "limit_reached"} for _, status in stages)

    # El segundo intento ya no está bloqueado por un `running` residual.
    second = client.post(f"{API}/tickets/{ticket_id}/analyze", headers=headers)
    assert second.status_code == 201
