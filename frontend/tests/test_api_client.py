import json
from typing import Any

import httpx
import pytest

from fake_api import (
    API_BASE_URL,
    DISPLAY_NAME,
    PASSWORD,
    TEST_SETTINGS,
    TOKEN,
    USERNAME,
    FakeApi,
    confirmed_resolution,
    history_entry,
    imported_resolution,
    ticket_detail,
    ticket_record,
)
from incident_ui.api_client import (
    ApiClient,
    ApiError,
    ApiUnavailable,
    NotAuthenticated,
    TicketFilters,
)
from incident_ui.config import ConfigurationError, Settings, load_settings

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-039")]


def client_with(handler: Any) -> ApiClient:
    return ApiClient(TEST_SETTINGS, transport=httpx.MockTransport(handler))


def json_response(payload: Any, status: int = 200) -> Any:
    return lambda request: httpx.Response(status, json=payload)


def test_empty_configuration_values_fall_back_to_the_defaults() -> None:
    settings = load_settings(
        {"API_BASE_URL": "", "UI_REQUEST_TIMEOUT_SECONDS": "  ", "UI_ANALYZE_TIMEOUT_SECONDS": ""}
    )

    assert settings == Settings("http://api:8000", 15.0, 150.0)
    assert load_settings({}) == settings


def test_configuration_values_are_read_and_normalised() -> None:
    settings = load_settings(
        {
            "API_BASE_URL": "http://localhost:9000/",
            "UI_REQUEST_TIMEOUT_SECONDS": "5",
            "UI_ANALYZE_TIMEOUT_SECONDS": "200.5",
        }
    )

    assert settings == Settings("http://localhost:9000", 5.0, 200.5)


@pytest.mark.parametrize("value", ["abc", "0", "-3", "nan", "inf"])
def test_invalid_timeouts_are_rejected_naming_the_variable(value: str) -> None:
    with pytest.raises(ConfigurationError, match="UI_REQUEST_TIMEOUT_SECONDS"):
        load_settings({"UI_REQUEST_TIMEOUT_SECONDS": value})


def test_login_sends_the_credentials_without_authorization_and_parses_the_session() -> None:
    fake = FakeApi()

    result = fake.client().login(USERNAME, PASSWORD)

    request = fake.requests[0]
    assert (request.method, str(request.url)) == ("POST", f"{API_BASE_URL}/api/v1/auth/login")
    assert json.loads(request.content) == {"username": USERNAME, "password": PASSWORD}
    assert "authorization" not in request.headers
    assert result.access_token == TOKEN
    assert result.user.display_name == DISPLAY_NAME
    assert result.expires_at.tzinfo is not None


def test_wrong_credentials_are_an_api_error_not_a_session_expiry() -> None:
    with pytest.raises(ApiError) as caught:
        FakeApi().client().login(USERNAME, "otra-contrasena")

    assert caught.value.code == "invalid_credentials"
    assert caught.value.status == 401
    assert caught.value.user_message == "Usuario o contraseña incorrectos."


def test_authenticated_calls_send_the_bearer_token() -> None:
    fake = FakeApi(records=[ticket_record(1)])
    client = fake.client()
    token = client.login(USERNAME, PASSWORD).access_token

    client.catalog(token)
    client.list_tickets(token, TicketFilters(), page=1, page_size=25)

    assert [r.headers["Authorization"] for r in fake.requests[1:]] == [f"Bearer {TOKEN}"] * 2


def test_any_401_on_an_authenticated_call_means_the_session_is_gone() -> None:
    fake = FakeApi()
    client = fake.client()

    with pytest.raises(NotAuthenticated):
        client.catalog("token-revocado")
    with pytest.raises(NotAuthenticated):
        client.get_ticket("token-revocado", 1)


def test_logout_revokes_the_session() -> None:
    fake = FakeApi()
    client = fake.client()
    token = client.login(USERNAME, PASSWORD).access_token

    client.logout(token)

    assert len(fake.calls("POST", "/auth/logout")) == 1
    with pytest.raises(NotAuthenticated):
        client.catalog(token)


def test_catalog_is_parsed_with_counts_and_may_be_empty() -> None:
    catalog = {
        "categories": [{"value": "Ticket", "ticket_count": 41}],
        "priorities": [],
        "teams": [],
        "sha256": "abc",
    }

    parsed = client_with(json_response(catalog)).catalog(TOKEN)

    assert [(e.value, e.ticket_count) for e in parsed.categories] == [("Ticket", 41)]
    assert parsed.priorities == () and parsed.teams == ()


def test_list_tickets_sends_only_the_filters_that_were_set() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"items": [], "page": 2, "page_size": 10, "total": 0})

    client = client_with(handler)
    client.list_tickets(TOKEN, TicketFilters(), page=2, page_size=10)
    client.list_tickets(
        TOKEN,
        TicketFilters(
            q="vpn",
            status="closed",
            priority="High",
            category="Ticket",
            team="Red",
            has_analysis=False,
        ),
        page=1,
        page_size=25,
    )

    assert seen[0] == {"page": "2", "page_size": "10"}
    assert seen[1] == {
        "q": "vpn",
        "status": "closed",
        "priority": "High",
        "category": "Ticket",
        "team": "Red",
        "has_analysis": "false",
        "page": "1",
        "page_size": "25",
    }


def test_list_tickets_keeps_null_fields_as_none() -> None:
    record = ticket_record(7, priority=None, category=None, assignment_group=None, opened_at=None)
    fake = FakeApi(records=[record])
    client = fake.client()
    token = client.login(USERNAME, PASSWORD).access_token

    page = client.list_tickets(token, TicketFilters(), page=1, page_size=25)

    item = page.items[0]
    assert (item.priority, item.category, item.assignment_group, item.opened_at) == (
        None,
        None,
        None,
        None,
    )
    assert (page.total, item.external_id, item.has_analysis) == (1, "INC0007", False)


def test_ticket_detail_is_parsed_with_history_and_resolutions() -> None:
    record = ticket_record(3, summary=None, data_protection_applied=True)
    detail = ticket_detail(
        record,
        history=[history_entry(1), history_entry(2, entry_type=None, author=None)],
        resolutions=[imported_resolution(), confirmed_resolution()],
        history_truncated=True,
    )

    parsed = client_with(json_response(detail)).get_ticket(TOKEN, 3)

    assert parsed.ticket.summary is None and parsed.ticket.data_protection_applied
    assert parsed.history_truncated and len(parsed.history) == 2
    assert parsed.history[1].entry_type is None
    assert [r.provenance for r in parsed.resolutions] == ["imported", "technician_confirmed"]
    assert parsed.resolutions[1].confirmed_by is not None
    assert parsed.resolutions[1].confirmed_by.display_name == "Luis Soporte"
    assert parsed.latest_analysis is None and parsed.latest_decision is None


def test_missing_ticket_is_a_typed_error_with_the_backend_message() -> None:
    fake = FakeApi()
    client = fake.client()
    token = client.login(USERNAME, PASSWORD).access_token

    with pytest.raises(ApiError) as caught:
        client.get_ticket(token, 99)

    assert caught.value.code == "ticket_not_found"
    assert caught.value.user_message == "El ticket no existe."


def test_server_failures_never_expose_internal_details() -> None:
    body = {
        "error": {
            "code": "internal_error",
            "message": "Traceback (most recent call last): psycopg.OperationalError",
            "details": [],
        }
    }

    with pytest.raises(ApiError) as caught:
        client_with(json_response(body, 500)).catalog(TOKEN)

    assert caught.value.status == 500
    assert "Traceback" not in caught.value.user_message
    assert "psycopg" not in caught.value.user_message


def test_non_json_error_bodies_are_handled_without_leaking_them() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>Bad gateway nginx/1.2</html>")

    with pytest.raises(ApiError) as caught:
        client_with(handler).catalog(TOKEN)

    assert "nginx" not in caught.value.user_message
    assert caught.value.code == "unexpected_response"


def test_malformed_success_bodies_are_reported_as_unavailable() -> None:
    with pytest.raises(ApiUnavailable):
        client_with(json_response({"unexpected": True})).catalog(TOKEN)


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
    ids=["connect", "timeout"],
)
def test_network_failures_become_a_comprehensible_unavailable_error(
    failure: httpx.HTTPError,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(ApiUnavailable) as caught:
        client_with(handler).catalog(TOKEN)

    assert "refused" not in caught.value.user_message
    assert caught.value.user_message.startswith("No se puede contactar")


def test_requests_use_the_configured_timeout() -> None:
    timeouts: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"])
        return httpx.Response(200, json={"categories": [], "priorities": [], "teams": []})

    client = ApiClient(
        Settings(API_BASE_URL, request_timeout=7.0, analyze_timeout=99.0),
        transport=httpx.MockTransport(handler),
    )
    client.catalog(TOKEN)

    assert set(timeouts[0].values()) == {7.0}


def test_the_token_never_appears_in_error_messages() -> None:
    with pytest.raises(NotAuthenticated) as caught:
        FakeApi().client().catalog(TOKEN)

    assert TOKEN not in caught.value.user_message and TOKEN not in str(caught.value)
