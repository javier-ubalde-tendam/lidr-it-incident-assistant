"""Formato único de error de la API (contracts/api-rest.md §1; FR-029, FR-043; AC-05)."""

from typing import Any

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from incident_assistant.api.errors import ApiError, register_error_handlers

pytestmark = pytest.mark.req("002:FR-029", "002:FR-043", "AC-05")

SECRET = "valor-secreto-del-usuario-8431"


class Comment(BaseModel):
    comment: str
    rating: int


def make_client() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/missing")
    def missing() -> None:
        raise ApiError(404, "ticket_not_found", "El ticket no existe.")

    @app.get("/conflict")
    def conflict() -> None:
        raise ApiError(
            409, "analysis_in_progress", "Ya hay un análisis en curso.", [{"analysis_id": 5}]
        )

    @app.post("/comments")
    def create(body: Comment) -> Comment:
        return body

    @app.get("/page")
    def page(limit: int = Query(ge=1, le=100)) -> int:
        return limit

    @app.get("/db")
    def database() -> None:
        raise OperationalError(f"SELECT {SECRET}", {}, Exception(SECRET))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError(SECRET)

    return TestClient(app, raise_server_exceptions=False)


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert list(body) == ["error"]
    assert list(body["error"]) == ["code", "message", "details"]
    assert body["error"]["code"] == code
    assert SECRET not in response.text
    return dict(body["error"])


def test_domain_errors_use_the_single_error_format() -> None:
    error = assert_error(make_client().get("/missing"), 404, "ticket_not_found")

    assert error["message"] == "El ticket no existe."
    assert error["details"] == []


def test_domain_errors_can_carry_structured_details() -> None:
    error = assert_error(make_client().get("/conflict"), 409, "analysis_in_progress")

    assert error["details"] == [{"analysis_id": 5}]


def test_validation_errors_are_rewritten_without_echoing_received_values() -> None:
    response = make_client().post("/comments", json={"rating": SECRET})

    error = assert_error(response, 422, "validation_error")
    assert {"field": "body.comment", "code": "required"} in error["details"]
    assert [d["field"] for d in error["details"]] == ["body.comment", "body.rating"]
    assert all(set(detail) == {"field", "code"} for detail in error["details"])


def test_query_validation_errors_report_the_parameter_and_not_its_value() -> None:
    response = make_client().get("/page", params={"limit": "999999"})

    error = assert_error(response, 422, "validation_error")
    assert error["details"] == [{"field": "query.limit", "code": "less_than_equal"}]
    assert "999999" not in response.text


def test_a_malformed_json_body_is_a_validation_error_without_the_body() -> None:
    response = make_client().post(
        "/comments",
        content=f'{{"comment": "{SECRET}", ',
        headers={"content-type": "application/json"},
    )

    error = assert_error(response, 422, "validation_error")
    assert error["details"] and all(set(d) == {"field", "code"} for d in error["details"])


def test_unknown_routes_and_methods_use_the_same_format_without_echoing_the_path() -> None:
    client = make_client()

    unknown = client.get(f"/no-existe/{SECRET}")
    wrong_method = client.post("/missing")

    assert assert_error(unknown, 404, "not_found")["details"] == []
    assert assert_error(wrong_method, 405, "method_not_allowed")["details"] == []


def test_an_unavailable_database_maps_to_503_without_sql_or_driver_details() -> None:
    error = assert_error(make_client().get("/db"), 503, "database_unavailable")

    assert error["details"] == []
    assert "SELECT" not in error["message"]


def test_unexpected_errors_map_to_500_without_internal_details() -> None:
    error = assert_error(make_client().get("/boom"), 500, "internal_error")

    assert error["details"] == []
    assert "RuntimeError" not in error["message"]
