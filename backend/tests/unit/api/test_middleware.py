"""Log HTTP con la plantilla de ruta, nunca la URL con parámetros (R-18; FR-029; AC-05)."""

import json
import logging
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from incident_assistant.api.errors import ApiError, register_error_handlers
from incident_assistant.api.middleware import RequestLoggingMiddleware
from incident_assistant.logging_setup import JsonFormatter

pytestmark = pytest.mark.req("002:FR-029", "002:FR-043", "AC-05")

SECRET = "valor-secreto-del-usuario-8431"
HTTP_LOGGER = "incident_assistant.api.middleware"


def make_client() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/items/{item_id}")
    def item(
        item_id: int, request: Request, q: str | None = None, as_user: int | None = None
    ) -> int:
        if as_user is not None:
            request.state.user_id = as_user
        return item_id

    @app.get("/missing")
    def missing() -> None:
        raise ApiError(404, "ticket_not_found", "El ticket no existe.")

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError(SECRET)

    return TestClient(app)


def http_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == HTTP_LOGGER and r.getMessage() == "http_request"]


def rendered(record: logging.LogRecord) -> str:
    return JsonFormatter().format(record)


def test_each_request_logs_method_route_template_status_and_duration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    response = make_client().get(f"/items/42?q={SECRET}")

    assert response.status_code == 200
    (record,) = http_records(caplog)
    fields: dict[str, Any] = record.__dict__
    assert (fields["method"], fields["route"], fields["http_status"]) == (
        "GET",
        "/items/{item_id}",
        200,
    )
    assert isinstance(fields["duration_ms"], int) and fields["duration_ms"] >= 0
    payload = json.loads(rendered(record))
    for volatile in ("timestamp", "duration_ms"):  # valores variables que pueden contener "42"
        payload.pop(volatile, None)
    output = json.dumps(payload)
    assert "42" not in output and SECRET not in output and "?q=" not in output


def test_domain_errors_are_logged_with_their_http_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    make_client().get("/missing")

    (record,) = http_records(caplog)
    assert record.__dict__["http_status"] == 404


def test_unmatched_routes_never_log_the_raw_path(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    make_client().get(f"/no-existe/{SECRET}")

    (record,) = http_records(caplog)
    assert (record.__dict__["route"], record.__dict__["http_status"]) == ("unmatched", 404)
    assert SECRET not in rendered(record)
    assert all(SECRET not in rendered(r) for r in caplog.records if r.name == HTTP_LOGGER)


def test_the_authenticated_user_id_is_logged_when_known(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    make_client().get("/items/1", params={"as_user": 9})

    (record,) = http_records(caplog)
    assert record.__dict__["user_id"] == 9


def test_unexpected_errors_return_500_and_are_logged_without_the_exception_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    response = make_client().get("/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "Error interno del servidor.",
            "details": [],
        }
    }
    (record,) = http_records(caplog)
    assert record.__dict__["http_status"] == 500
    failures = [r for r in caplog.records if r.getMessage() == "unhandled_exception"]
    assert [r.__dict__["code"] for r in failures] == ["unexpected_error"]
    assert failures[0].__dict__["status"] == "RuntimeError"
    assert SECRET not in caplog.text
    assert all(SECRET not in rendered(r) for r in caplog.records)
