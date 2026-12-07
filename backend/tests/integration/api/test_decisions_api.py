"""API de decisiones de asignación con `TestClient` y PostgreSQL real (api-rest.md §6; T035).

Cubre `201`, `404`, `409 no_valid_proposal`, `409 decision_already_exists` (con `decision_id`),
`422` (datos inválidos y equipos fuera del catálogo, también al aprobar), la autoría tomada del
usuario autenticado, `decision` en `AnalysisDetail`, `latest_decision` en el detalle del ticket y
que no se invoca ningún proveedor de IA (sin eventos `llm_call`/`embedding_call`).
"""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from incident_assistant.bootstrap import AppDependencies
from tests.support.auth import (
    API,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    rendered_logs,
)
from tests.support.decision_seed import (
    OTHER_TEAM,
    PROPOSED_TEAM,
    SeededDecisionTarget,
    seed_catalog_teams,
    seed_decision_target,
)
from tests.support.route_whitelist import ROUTE_WHITELIST

pytestmark = pytest.mark.req("002:FR-030", "002:FR-032", "002:FR-041", "RA-02", "MVP-08")
DECISION_PATH = "/analyses/{id}/decision"


@pytest.fixture
def user_id(deps: AppDependencies) -> int:
    return create_user(deps)


@pytest.fixture
def client(deps: AppDependencies, user_id: int) -> TestClient:
    return make_client(deps)


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return bearer(login(client))


@pytest.fixture
def target(deps: AppDependencies, user_id: int) -> SeededDecisionTarget:
    seed_catalog_teams(deps)
    return seed_decision_target(deps, user_id)


def post(
    client: TestClient,
    headers: dict[str, str],
    analysis_id: int,
    body: dict[str, Any],
) -> Any:
    return client.post(f"{API}/analyses/{analysis_id}/decision", json=body, headers=headers)


def test_the_increment_3_route_is_whitelisted() -> None:
    assert ("POST", "/api/v1/analyses/{analysis_id}/decision") in ROUTE_WHITELIST


def test_the_route_requires_authentication(
    client: TestClient, target: SeededDecisionTarget
) -> None:
    response = client.post(
        f"{API}/analyses/{target.analysis_id}/decision", json={"decision": "approved"}
    )

    error_body(response, 401, "not_authenticated")


def test_approval_returns_201_with_author_and_original_proposal(
    client: TestClient, headers: dict[str, str], target: SeededDecisionTarget, user_id: int
) -> None:
    response = post(client, headers, target.analysis_id, {"decision": "approved"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["analysis_id"] == target.analysis_id and body["ticket_id"] == target.ticket_id
    assert body["decision"] == "approved" and body["final_team"] == PROPOSED_TEAM
    assert body["proposed"] == {"team": PROPOSED_TEAM, "category": "Red", "priority": "2 - High"}
    assert body["decided_by"] == {"id": user_id, "display_name": "Ana Técnica"}
    assert body["comment"] is None and body["id"] > 0 and body["decided_at"]


def test_modification_and_rejection_return_201(
    deps: AppDependencies,
    client: TestClient,
    headers: dict[str, str],
    target: SeededDecisionTarget,
    user_id: int,
) -> None:
    modified = post(
        client,
        headers,
        target.analysis_id,
        {"decision": "modified", "final_team": OTHER_TEAM, "comment": "Lo valida Service Desk."},
    )
    other = seed_decision_target(deps, user_id, external_id="INC0000002")
    rejected = post(
        client, headers, other.analysis_id, {"decision": "rejected", "comment": "No procede."}
    )

    assert modified.status_code == rejected.status_code == 201
    assert modified.json()["final_team"] == OTHER_TEAM
    assert rejected.json()["final_team"] is None and rejected.json()["comment"] == "No procede."


def test_unknown_analysis_is_404(client: TestClient, headers: dict[str, str]) -> None:
    error = error_body(
        post(client, headers, 999_999, {"decision": "approved"}), 404, "analysis_not_found"
    )

    assert error["details"] == []


def test_analysis_without_a_valid_proposal_is_409(
    deps: AppDependencies, client: TestClient, headers: dict[str, str], user_id: int
) -> None:
    seed_catalog_teams(deps)
    failed = seed_decision_target(deps, user_id, valid_proposal=False)

    error_body(
        post(client, headers, failed.analysis_id, {"decision": "rejected", "comment": "x"}),
        409,
        "no_valid_proposal",
    )


def test_second_decision_is_409_with_the_decision_id(
    client: TestClient, headers: dict[str, str], target: SeededDecisionTarget
) -> None:
    first = post(client, headers, target.analysis_id, {"decision": "approved"}).json()

    error = error_body(
        post(client, headers, target.analysis_id, {"decision": "rejected", "comment": "Otra"}),
        409,
        "decision_already_exists",
    )

    assert error["details"] == [{"decision_id": first["id"]}]


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        ({"decision": "approved", "final_team": "Equipo inexistente"}, "body.final_team", None),
        (
            {"decision": "modified", "final_team": "Equipo inexistente", "comment": "x"},
            "body.final_team",
            "team_not_in_catalog",
        ),
        ({"decision": "modified", "final_team": OTHER_TEAM}, "body.comment", "required"),
        ({"decision": "modified", "comment": "x"}, "body.final_team", "required"),
        (
            {"decision": "modified", "final_team": PROPOSED_TEAM, "comment": "x"},
            "body.final_team",
            "must_differ_from_proposal",
        ),
        ({"decision": "rejected"}, "body.comment", "required"),
        ({"decision": "rejected", "comment": "   "}, "body.comment", "required"),
        (
            {"decision": "rejected", "final_team": OTHER_TEAM, "comment": "x"},
            "body.final_team",
            "not_allowed",
        ),
        ({"decision": "rejected", "comment": "x" * 2001}, "body.comment", "string_too_long"),
        ({"decision": "deleted"}, "body.decision", "literal_error"),
        ({}, "body.decision", "required"),
        ({"decision": "approved", "decided_by": 99}, "body.decided_by", "extra_forbidden"),
    ],
)
def test_invalid_bodies_are_422_without_echoing_values(
    client: TestClient,
    headers: dict[str, str],
    target: SeededDecisionTarget,
    body: dict[str, Any],
    field: str,
    code: str | None,
) -> None:
    response = post(client, headers, target.analysis_id, body)

    error = error_body(response, 422, "validation_error")
    assert error["details"][0]["field"] == field
    if code is not None:
        assert error["details"][0]["code"] == code
    assert "Equipo inexistente" not in response.text


def test_approving_a_proposal_that_left_the_catalog_is_422_team_not_in_catalog(
    deps: AppDependencies, client: TestClient, headers: dict[str, str], user_id: int
) -> None:
    seed_catalog_teams(deps, (OTHER_TEAM,))
    stale = seed_decision_target(deps, user_id, team="Equipo retirado")

    error = error_body(
        post(client, headers, stale.analysis_id, {"decision": "approved"}),
        422,
        "validation_error",
    )

    assert error["details"] == [{"field": "body.final_team", "code": "team_not_in_catalog"}]


def test_analysis_detail_exposes_the_decision(
    client: TestClient, headers: dict[str, str], target: SeededDecisionTarget
) -> None:
    before = client.get(f"{API}/analyses/{target.analysis_id}", headers=headers).json()
    created = post(
        client,
        headers,
        target.analysis_id,
        {"decision": "modified", "final_team": OTHER_TEAM, "comment": "Motivo"},
    ).json()

    after = client.get(f"{API}/analyses/{target.analysis_id}", headers=headers).json()

    assert before["decision"] is None
    assert after["decision"] == created


def test_ticket_detail_exposes_latest_decision(
    client: TestClient, headers: dict[str, str], target: SeededDecisionTarget, user_id: int
) -> None:
    path = f"{API}/tickets/{target.ticket_id}"
    assert client.get(path, headers=headers).json()["latest_decision"] is None
    created = post(
        client,
        headers,
        target.analysis_id,
        {"decision": "modified", "final_team": OTHER_TEAM, "comment": "Motivo"},
    ).json()

    latest = client.get(path, headers=headers).json()["latest_decision"]

    assert latest == {
        "decision": "modified",
        "final_team": OTHER_TEAM,
        "decided_at": created["decided_at"],
        "decided_by": {"id": user_id, "display_name": "Ana Técnica"},
    }


def test_deciding_does_not_modify_the_ticket_and_calls_no_ai_provider(
    client: TestClient,
    headers: dict[str, str],
    target: SeededDecisionTarget,
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = f"{API}/tickets/{target.ticket_id}"
    ticket_before = client.get(path, headers=headers).json()["ticket"]
    caplog.set_level(logging.DEBUG)

    post(client, headers, target.analysis_id, {"decision": "approved"})

    assert client.get(path, headers=headers).json()["ticket"] == ticket_before
    logs = rendered_logs(caplog.records)
    assert "llm_call" not in logs and "embedding_call" not in logs
