"""API de resoluciones confirmadas con `TestClient` y PostgreSQL real (api-rest.md §7; T042).

Cubre `GET`/`POST`/`PUT /tickets/{ticket_id}/resolution`: `201`/`200`, `404`, `409
confirmed_resolution_exists`, `409 version_conflict`, `422` sin eco de valores, autoría tomada del
usuario autenticado, `indexing` en las respuestas de escritura, el detalle del ticket con pasos,
referencias y `confirmed_by`, la lista blanca final y los eventos de proveedores: 0 `llm_call` y
`embedding_call` solo al registrar o corregir (proveedor real inalcanzable, sin simulaciones).
"""

import logging
from collections.abc import Callable
from pathlib import Path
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
from tests.support.builders import build_ticket
from tests.support.confirmed_resolutions import (
    SECRET,
    SECRET_VALUE,
    confirmed_rows,
    unreachable_embedding_provider,
)
from tests.support.importing import import_json
from tests.support.retrieval import ticket_id_of
from tests.support.route_whitelist import INCREMENT_4, ROUTE_WHITELIST

pytestmark = pytest.mark.req(
    "002:FR-033", "002:FR-034", "002:FR-035", "002:FR-036", "002:FR-041", "RA-02", "KB-01", "KB-02"
)

RESOLUTION_ROUTE = "/api/v1/tickets/{ticket_id}/resolution"
VERSION_KEYS = [
    "version_no",
    "is_current",
    "solution_text",
    "diagnosis",
    "steps_text",
    "references_text",
    "change_reason",
    "created_by",
    "created_at",
    "superseded_at",
]
BODY = {
    "solution_text": "Renovar el certificado del cliente VPN.",
    "diagnosis": "Certificado caducado",
    "steps_text": "1. Renovar\n2. Reiniciar",
    "references_text": "KB-0042",
}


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
def ticket_id(deps: AppDependencies, tmp_path: Path) -> int:
    import_json(deps, tmp_path, [build_ticket("INC-OPEN", status="New")])
    return ticket_id_of(deps.engine, "INC-OPEN")


def url(ticket_id: int) -> str:
    return f"{API}/tickets/{ticket_id}/resolution"


def register(client: TestClient, headers: dict[str, str], ticket_id: int, **body: Any) -> Any:
    return client.post(url(ticket_id), json=BODY | body, headers=headers)


def correct(
    client: TestClient, headers: dict[str, str], ticket_id: int, expected: int, **body: Any
) -> Any:
    payload = {"expected_version_no": expected, "change_reason": "Faltaba el reinicio."}
    return client.put(url(ticket_id), json=BODY | payload | body, headers=headers)


# --- Rutas y autenticación -------------------------------------------------------------------


def test_the_increment_4_routes_complete_the_final_whitelist() -> None:
    assert {
        ("GET", RESOLUTION_ROUTE),
        ("POST", RESOLUTION_ROUTE),
        ("PUT", RESOLUTION_ROUTE),
    } == INCREMENT_4
    assert len(ROUTE_WHITELIST) == 15 and INCREMENT_4 <= ROUTE_WHITELIST


def test_the_routes_require_authentication(
    client: TestClient, ticket_id: int, deps: AppDependencies
) -> None:
    error_body(client.get(url(ticket_id)), 401, "not_authenticated")
    error_body(client.post(url(ticket_id), json=BODY), 401, "not_authenticated")
    error_body(client.put(url(ticket_id), json=BODY), 401, "not_authenticated")
    assert confirmed_rows(deps.engine) == []


# --- Alta ------------------------------------------------------------------------------------


def test_register_returns_201_with_the_resolution_author_and_indexing(
    client: TestClient, headers: dict[str, str], ticket_id: int, user_id: int
) -> None:
    response = register(client, headers, ticket_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert list(body) == ["resolution", "indexing"]
    assert body["indexing"] == {"status": "disabled", "eligible": True, "code": None}
    resolution = body["resolution"]
    assert list(resolution) == [
        "resolution_id",
        "ticket_id",
        "provenance",
        "validation_status",
        "current_version_no",
        "versions",
    ]
    assert (resolution["ticket_id"], resolution["current_version_no"]) == (ticket_id, 1)
    assert resolution["provenance"] == resolution["validation_status"] == "technician_confirmed"
    (version,) = resolution["versions"]
    assert list(version) == VERSION_KEYS
    assert {key: version[key] for key in BODY} == BODY
    assert version["created_by"] == {"id": user_id, "display_name": "Ana Técnica"}
    assert (version["is_current"], version["change_reason"], version["superseded_at"]) == (
        True,
        None,
        None,
    )
    assert client.get(url(ticket_id), headers=headers).json() == resolution


def test_the_author_cannot_be_supplied_in_the_body(
    client: TestClient, headers: dict[str, str], ticket_id: int
) -> None:
    for field in ("created_by_user_id", "confirmed_by", "author"):
        response = register(client, headers, ticket_id, **{field: 99})
        error = error_body(response, 422, "validation_error")
        assert "99" not in str(error)


def test_the_ticket_detail_shows_the_confirmed_resolution_and_becomes_eligible(
    client: TestClient, headers: dict[str, str], ticket_id: int, user_id: int
) -> None:
    before = client.get(f"{API}/tickets/{ticket_id}", headers=headers).json()["ticket"]

    register(client, headers, ticket_id)

    detail = client.get(f"{API}/tickets/{ticket_id}", headers=headers).json()
    (resolution,) = detail["resolutions"]
    assert resolution["provenance"] == "technician_confirmed"
    assert (resolution["steps_text"], resolution["references_text"]) == (
        BODY["steps_text"],
        BODY["references_text"],
    )
    assert resolution["confirmed_by"] == {"id": user_id, "display_name": "Ana Técnica"}
    assert detail["ticket"]["is_search_eligible"] is True
    assert detail["ticket"]["status"] == before["status"] == "new"


def test_a_second_registration_is_409_and_names_the_existing_resolution(
    client: TestClient, headers: dict[str, str], ticket_id: int
) -> None:
    first = register(client, headers, ticket_id).json()["resolution"]

    error = error_body(
        register(client, headers, ticket_id, solution_text="Otra"),
        409,
        "confirmed_resolution_exists",
    )

    assert error["details"] == [{"resolution_id": first["resolution_id"]}]


def test_missing_tickets_and_resolutions_are_404(
    client: TestClient, headers: dict[str, str], ticket_id: int
) -> None:
    error_body(client.get(url(ticket_id), headers=headers), 404, "resolution_not_found")
    error_body(correct(client, headers, ticket_id, 1), 404, "resolution_not_found")
    error_body(client.get(url(999_999), headers=headers), 404, "ticket_not_found")
    error_body(register(client, headers, 999_999), 404, "ticket_not_found")
    error_body(correct(client, headers, 999_999, 1), 404, "ticket_not_found")


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"solution_text": None}, "body.solution_text"),
        ({"solution_text": ""}, "body.solution_text"),
        ({"solution_text": "   "}, "body.solution_text"),
        ({"solution_text": "s" * 20_001}, "body.solution_text"),
        ({"diagnosis": "d" * 20_001}, "body.diagnosis"),
        ({"steps_text": "p" * 20_001}, "body.steps_text"),
        ({"references_text": "r" * 20_001}, "body.references_text"),
    ],
    ids=["null", "empty", "blank", "solution-long", "diagnosis-long", "steps-long", "refs-long"],
)
def test_invalid_registrations_are_422_without_echo_or_persistence(
    client: TestClient,
    headers: dict[str, str],
    ticket_id: int,
    deps: AppDependencies,
    body: dict[str, Any],
    field: str,
) -> None:
    error = error_body(register(client, headers, ticket_id, **body), 422, "validation_error")

    assert field in {detail["field"] for detail in error["details"]}
    assert "s" * 50 not in str(error) and "Renovar" not in str(error)
    assert confirmed_rows(deps.engine) == []


# --- Corrección ------------------------------------------------------------------------------


def test_correction_returns_200_with_the_new_current_version_and_history(
    client: TestClient, headers: dict[str, str], ticket_id: int, deps: AppDependencies
) -> None:
    register(client, headers, ticket_id)
    corrector = create_user(deps, "luis.tecnico", display_name="Luis Técnico")
    corrector_headers = bearer(login(client, "luis.tecnico"))

    response = correct(
        client,
        corrector_headers,
        ticket_id,
        1,
        solution_text="Renovar el certificado y reiniciar el equipo.",
        diagnosis=None,
        references_text=None,
        change_reason=f"Faltaba el reinicio. {SECRET}",
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["indexing"]["status"] == "disabled"
    resolution = body["resolution"]
    assert resolution["current_version_no"] == 2
    current, previous = resolution["versions"]
    assert (current["version_no"], current["is_current"]) == (2, True)
    assert current["created_by"] == {"id": corrector, "display_name": "Luis Técnico"}
    assert SECRET_VALUE not in current["change_reason"]
    assert (current["diagnosis"], current["references_text"]) == (None, None)
    assert (previous["version_no"], previous["is_current"]) == (1, False)
    assert previous["superseded_at"] is not None
    assert previous["solution_text"] == BODY["solution_text"]
    assert client.get(url(ticket_id), headers=headers).json() == resolution


def test_a_stale_expected_version_is_409_version_conflict(
    client: TestClient, headers: dict[str, str], ticket_id: int, deps: AppDependencies
) -> None:
    register(client, headers, ticket_id)
    assert correct(client, headers, ticket_id, 1).status_code == 200
    before = confirmed_rows(deps.engine)

    error = error_body(correct(client, headers, ticket_id, 1), 409, "version_conflict")

    assert error["details"] == [{"current_version_no": 2}]
    assert confirmed_rows(deps.engine) == before


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"change_reason": None}, "body.change_reason"),
        ({"change_reason": ""}, "body.change_reason"),
        ({"change_reason": "  "}, "body.change_reason"),
        ({"change_reason": "m" * 501}, "body.change_reason"),
        ({"expected_version_no": None}, "body.expected_version_no"),
        ({"expected_version_no": 0}, "body.expected_version_no"),
        ({"solution_text": ""}, "body.solution_text"),
    ],
    ids=["no-reason", "empty-reason", "blank-reason", "long-reason", "no-version", "zero", "empty"],
)
def test_invalid_corrections_are_422_and_change_nothing(
    client: TestClient,
    headers: dict[str, str],
    ticket_id: int,
    deps: AppDependencies,
    body: dict[str, Any],
    field: str,
) -> None:
    register(client, headers, ticket_id)
    before = confirmed_rows(deps.engine)

    error = error_body(correct(client, headers, ticket_id, 1, **body), 422, "validation_error")

    assert field in {detail["field"] for detail in error["details"]}
    assert "m" * 50 not in str(error)
    assert confirmed_rows(deps.engine) == before


# --- Proveedores ------------------------------------------------------------------------------


def test_reads_and_writes_call_no_llm_and_no_embeddings_when_disabled(
    client: TestClient,
    headers: dict[str, str],
    ticket_id: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    register(client, headers, ticket_id)
    correct(client, headers, ticket_id, 1)
    client.get(url(ticket_id), headers=headers)
    client.get(f"{API}/tickets/{ticket_id}", headers=headers)

    logs = rendered_logs(caplog.records)
    assert "llm_call" not in logs and "embedding_call" not in logs


def test_embedding_calls_happen_only_when_registering_or_correcting(
    make_deps: Callable[..., Any], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    deps: AppDependencies = make_deps(unreachable_embedding_provider())
    create_user(deps)
    import_json(deps, tmp_path, [build_ticket("INC-OPEN", status="New")])
    ticket_id = ticket_id_of(deps.engine, "INC-OPEN")
    client = make_client(deps)
    headers = bearer(login(client))
    caplog.set_level(logging.DEBUG)

    caplog.clear()
    client.get(f"{API}/tickets/{ticket_id}", headers=headers)
    assert "embedding_call" not in rendered_logs(caplog.records)

    caplog.clear()
    created = register(client, headers, ticket_id)
    assert created.status_code == 201
    assert created.json()["indexing"]["status"] == "pending"
    assert created.json()["indexing"]["code"] is not None
    assert "embedding_call" in rendered_logs(caplog.records)

    caplog.clear()
    client.get(url(ticket_id), headers=headers)
    assert "embedding_call" not in rendered_logs(caplog.records)

    caplog.clear()
    corrected = correct(client, headers, ticket_id, 1)
    assert corrected.status_code == 200
    assert corrected.json()["indexing"]["status"] == "pending"
    assert "embedding_call" in rendered_logs(caplog.records)
    assert "llm_call" not in rendered_logs(caplog.records)
    assert len(confirmed_rows(deps.engine)) == 2
