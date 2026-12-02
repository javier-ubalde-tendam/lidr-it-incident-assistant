"""API de catálogo y tickets con `TestClient` y PostgreSQL real (api-rest.md §3–§4; FR-005–FR-007).

Los logs de consulta no contienen textos libres ni eventos de proveedores de IA, y `has_analysis`
se aplica con su semántica real del incremento 1 (CO5).
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.tickets import Ticket, TicketJournalEntry
from tests.support.auth import (
    API,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    rendered_logs,
)
from tests.support.builders import seed_confirmed_resolution, seed_imported_resolution, seed_ticket
from tests.support.route_whitelist import ROUTE_WHITELIST

pytestmark = pytest.mark.req(
    "002:FR-001", "002:FR-005", "002:FR-006", "002:FR-007", "002:FR-018", "002:FR-041", "RA-02"
)

BASE = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
FREE_TEXT = "texto-libre-confidencial-4417"
LIST_KEYS = ["items", "page", "page_size", "total"]
ITEM_KEYS = [
    "id",
    "source_key",
    "external_id",
    "short_description",
    "status",
    "priority",
    "category",
    "assignment_group",
    "opened_at",
    "has_analysis",
]


@pytest.fixture
def client(deps: AppDependencies) -> TestClient:
    create_user(deps)
    return make_client(deps)


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return bearer(login(client))


def seed(deps: AppDependencies, *tickets: dict[str, Any]) -> None:
    with deps.session_factory.begin() as session:
        for index, fields in enumerate(tickets, start=1):
            seed_ticket(session, f"INC{index:07d}", **fields)


@pytest.mark.parametrize("path", ["/catalog", "/tickets", "/tickets/1"])
def test_business_routes_require_a_valid_session(client: TestClient, path: str) -> None:
    anonymous = client.get(f"{API}{path}")
    invalid = client.get(f"{API}{path}", headers=bearer("token-inexistente"))

    assert error_body(anonymous, 401, "not_authenticated")["message"] == (
        "Debes identificarte para continuar."
    )
    assert invalid.json() == anonymous.json()


def test_health_does_not_require_authentication(client: TestClient) -> None:
    assert client.get("/health").status_code in {200, 503}


def test_the_catalog_lists_trimmed_values_with_counts_and_a_fingerprint(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(
        deps,
        {"category": "Red", "priority": "2 - High", "assignment_group": "Network Support"},
        {"category": " Red ", "priority": "2 - High", "assignment_group": "Network Support"},
        {"category": "Software", "priority": "", "assignment_group": None},
    )

    response = client.get(f"{API}/catalog", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["categories", "priorities", "teams", "sha256"]
    assert body["categories"] == [
        {"value": "Red", "ticket_count": 2},
        {"value": "Software", "ticket_count": 1},
    ]
    assert body["priorities"] == [{"value": "2 - High", "ticket_count": 2}]
    assert body["teams"] == [{"value": "Network Support", "ticket_count": 2}]
    assert len(body["sha256"]) == 64


def test_the_list_returns_the_contract_shape_ordered_and_paginated(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(deps, *({"opened_at": BASE + timedelta(minutes=i), "status": "new"} for i in range(5)))

    response = client.get(f"{API}/tickets", params={"page_size": 2, "page": 2}, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert list(body) == LIST_KEYS
    assert (body["page"], body["page_size"], body["total"]) == (2, 2, 5)
    assert [item["external_id"] for item in body["items"]] == ["INC0000003", "INC0000002"]
    assert list(body["items"][0]) == ITEM_KEYS
    assert body["items"][0]["source_key"] == "servicenow-demo:INC0000003"
    assert body["items"][0]["has_analysis"] is False


def test_the_default_page_size_is_25(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(deps, *({} for _ in range(27)))

    body = client.get(f"{API}/tickets", headers=headers).json()

    assert (len(body["items"]), body["page_size"], body["total"]) == (25, 25, 27)


def test_filters_are_applied_with_the_catalog_normalization(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(
        deps,
        {
            "short_description": "VPN no conecta",
            "status": "new",
            "priority": "2 - High",
            "category": " Red ",
            "assignment_group": "NOC",
        },
        {"short_description": "Impresora", "status": "closed", "category": "Hardware"},
    )

    def ids(**params: str) -> list[str]:
        response = client.get(f"{API}/tickets", params=params, headers=headers)
        assert response.status_code == 200
        return [item["external_id"] for item in response.json()["items"]]

    assert ids(q="vpn") == ["INC0000001"]
    assert ids(status="closed") == ["INC0000002"]
    assert ids(category="Red") == ["INC0000001"]
    assert ids(category="red") == []
    assert ids(priority="2 - High", team="NOC", status="new", q="inc0000001") == ["INC0000001"]


def test_has_analysis_is_honoured_and_never_silently_ignored(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(deps, {"status": "new"}, {"status": "closed"})

    def listing(**params: str) -> dict[str, Any]:
        response = client.get(f"{API}/tickets", params=params, headers=headers)
        assert response.status_code == 200
        return dict(response.json())

    assert listing(has_analysis="true") == {"items": [], "page": 1, "page_size": 25, "total": 0}
    assert listing(has_analysis="false")["total"] == 2
    assert listing(has_analysis="false", status="new")["total"] == 1
    assert listing()["total"] == 2
    error_body(
        client.get(f"{API}/tickets", params={"has_analysis": "quizas"}, headers=headers),
        422,
        "validation_error",
    )


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"page": "0"}, "query.page"),
        ({"page_size": "0"}, "query.page_size"),
        ({"page_size": "101"}, "query.page_size"),
        ({"page": "abc"}, "query.page"),
        ({"q": "x" * 201}, "query.q"),
        ({"status": "desconocido"}, "query.status"),
        ({"category": ""}, "query.category"),
    ],
)
def test_invalid_query_parameters_are_422_without_echoing_values(
    client: TestClient, headers: dict[str, str], params: dict[str, str], field: str
) -> None:
    response = client.get(f"{API}/tickets", params=params, headers=headers)

    error = error_body(response, 422, "validation_error")
    assert [detail["field"] for detail in error["details"]] == [field]
    assert "x" * 201 not in response.text and "desconocido" not in response.text


def test_the_detail_returns_original_data_history_resolutions_and_null_derived_sections(
    deps: AppDependencies, client: TestClient, headers: dict[str, str]
) -> None:
    seed(
        deps,
        {
            "short_description": "VPN no conecta",
            "description": "No conecta desde casa.",
            "summary": "Resumen original",
            "category": "Red",
            "opened_at": BASE,
        },
    )
    with deps.session_factory.begin() as session:
        ticket = session.execute(select(Ticket)).scalar_one()
        session.add(
            TicketJournalEntry(
                ticket_id=ticket.id,
                external_id="J-1",
                entry_type="work_note",
                author="Agente SD",
                entry_at=BASE,
                content="Se solicita captura.",
                content_hash="0" * 64,
            )
        )
        seed_imported_resolution(session, ticket, solution_text="Reiniciar el cliente VPN.")
        seed_confirmed_resolution(
            session, ticket, solution_text="Actualizar el cliente.", confirmed_by_user_id=1
        )

    response = client.get(f"{API}/tickets/1", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert list(body) == [
        "ticket",
        "history",
        "history_truncated",
        "resolutions",
        "latest_analysis",
        "latest_decision",
    ]
    assert body["ticket"]["description"] == "No conecta desde casa."
    assert body["ticket"]["summary"] == "Resumen original"
    assert list(body["ticket"]) == [
        "id",
        "source_key",
        "external_id",
        "short_description",
        "description",
        "summary",
        "source_status",
        "status",
        "category",
        "priority",
        "assignment_group",
        "opened_at",
        "resolved_at",
        "closed_at",
        "is_search_eligible",
        "data_protection_applied",
    ]
    assert body["history"] == [
        {
            "entry_type": "work_note",
            "author": "Agente SD",
            "entry_at": "2026-11-01T08:00:00Z",
            "content": "Se solicita captura.",
        }
    ]
    assert body["history_truncated"] is False
    confirmed, imported = body["resolutions"]
    assert (confirmed["provenance"], confirmed["validation_status"]) == (
        "technician_confirmed",
        "technician_confirmed",
    )
    assert confirmed["confirmed_by"] == {"id": 1, "display_name": "Ana Técnica"}
    assert (imported["provenance"], imported["validation_status"]) == (
        "imported",
        "not_validated_by_technician",
    )
    assert imported["confirmed_by"] is None and imported["confirmed_at"] is None
    assert list(imported) == [
        "resolution_id",
        "provenance",
        "validation_status",
        "version_no",
        "solution_text",
        "diagnosis",
        "steps_text",
        "references_text",
        "confirmed_by",
        "confirmed_at",
    ]
    assert (body["latest_analysis"], body["latest_decision"]) == (None, None)


def test_an_unknown_ticket_is_404_with_an_explicit_message(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get(f"{API}/tickets/987654", headers=headers)

    error = error_body(response, 404, "ticket_not_found")
    assert error == {"code": "ticket_not_found", "message": "El ticket no existe.", "details": []}


def test_a_non_numeric_ticket_id_is_a_validation_error(
    client: TestClient, headers: dict[str, str]
) -> None:
    error = error_body(client.get(f"{API}/tickets/abc", headers=headers), 422, "validation_error")

    assert error["details"] == [{"field": "path.ticket_id", "code": "int_parsing"}]


def test_unknown_routes_and_disallowed_methods_use_the_single_error_format(
    client: TestClient, headers: dict[str, str]
) -> None:
    unknown = client.get(f"{API}/no-existe", headers=headers)
    not_allowed = client.post(f"{API}/tickets", headers=headers)
    search = client.get(f"{API}/search", headers=headers)

    assert error_body(unknown, 404, "not_found")["message"] == "El recurso no existe."
    assert error_body(not_allowed, 405, "method_not_allowed")["message"] == "Método no permitido."
    error_body(search, 404, "not_found")


def test_the_openapi_document_matches_the_routes_of_the_increment(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    documented = {(method.upper(), path) for path, item in paths.items() for method in item}
    assert documented == ROUTE_WHITELIST


def test_query_logs_have_route_templates_but_no_free_text_or_ai_provider_events(
    deps: AppDependencies,
    client: TestClient,
    headers: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    seed(deps, {"short_description": FREE_TEXT, "description": FREE_TEXT})
    caplog.clear()
    caplog.set_level(logging.DEBUG)

    client.get(f"{API}/tickets", params={"q": FREE_TEXT}, headers=headers)
    client.get(f"{API}/tickets/1", headers=headers)
    client.get(f"{API}/catalog", headers=headers)

    http = [r for r in caplog.records if r.getMessage() == "http_request"]
    assert [r.__dict__["route"] for r in http] == [
        "/api/v1/tickets",
        "/api/v1/tickets/{ticket_id}",
        "/api/v1/catalog",
    ]
    assert {r.__dict__["user_id"] for r in http} == {1}
    assert [r for r in caplog.records if r.getMessage() in {"llm_call", "embedding_call"}] == []
    assert FREE_TEXT not in rendered_logs(caplog.records)
