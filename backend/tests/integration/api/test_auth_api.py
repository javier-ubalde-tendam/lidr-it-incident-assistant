"""API de autenticación con `TestClient` y PostgreSQL real (api-rest.md §1–§2; FR-001, FR-002).

Credenciales y tokens ficticios; los textos de los logs y las respuestas no deben contener
contraseñas, *hashes*, cabeceras `Authorization` ni tokens de sesión.
"""

import hashlib
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import Settings
from tests.support.auth import (
    API,
    DEFAULT_DISPLAY_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_USERNAME,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    rendered_logs,
    set_user_active,
)
from tests.support.importing import rows

pytestmark = pytest.mark.req("002:FR-001", "002:FR-002", "002:FR-041", "RA-02", "MVP-15")

NOT_AUTHENTICATED = {
    "code": "not_authenticated",
    "message": "Debes identificarte para continuar.",
    "details": [],
}


@pytest.fixture
def client(deps: AppDependencies) -> TestClient:
    create_user(deps)
    return make_client(deps)


def test_login_returns_an_opaque_bearer_token_expiry_and_the_visible_identity(
    deps: AppDependencies, client: TestClient
) -> None:
    response = client.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD}
    )

    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["access_token", "token_type", "expires_at", "user"]
    assert body["token_type"] == "bearer" and len(body["access_token"]) >= 43
    assert body["expires_at"].endswith("Z") or body["expires_at"].endswith("+00:00")
    assert body["user"] == {
        "id": 1,
        "username": DEFAULT_USERNAME,
        "display_name": DEFAULT_DISPLAY_NAME,
    }
    assert "password" not in response.text.lower() and "scrypt" not in response.text


def test_wrong_password_and_unknown_user_return_the_same_generic_401(
    client: TestClient,
) -> None:
    wrong = client.post(f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": "x"})
    unknown = client.post(
        f"{API}/auth/login", json={"username": "nadie.registrado", "password": DEFAULT_PASSWORD}
    )

    first = error_body(wrong, 401, "invalid_credentials")
    second = error_body(unknown, 401, "invalid_credentials")
    assert first == second
    assert first["message"] == "Credenciales no válidas."
    assert DEFAULT_USERNAME not in wrong.text


def test_a_deactivated_user_cannot_log_in_and_gets_the_same_generic_error(
    deps: AppDependencies, client: TestClient
) -> None:
    set_user_active(deps, DEFAULT_USERNAME, active=False)

    response = client.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD}
    )

    assert error_body(response, 401, "invalid_credentials")["message"] == "Credenciales no válidas."


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"username": DEFAULT_USERNAME},
        {"password": DEFAULT_PASSWORD},
        {"username": "", "password": DEFAULT_PASSWORD},
        {"username": DEFAULT_USERNAME, "password": ""},
        {"username": DEFAULT_USERNAME, "password": "p" * 257},
        {"username": "x" * 65, "password": DEFAULT_PASSWORD},
    ],
)
def test_invalid_login_bodies_are_422_without_echoing_received_values(
    client: TestClient, body: dict[str, str]
) -> None:
    response = client.post(f"{API}/auth/login", json=body)

    error = error_body(response, 422, "validation_error")
    assert all(set(detail) == {"field", "code"} for detail in error["details"])
    assert "p" * 257 not in response.text


def test_the_login_body_does_not_accept_authorship_or_extra_fields(client: TestClient) -> None:
    response = client.post(
        f"{API}/auth/login",
        json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD, "user_id": 99},
    )

    error_body(response, 422, "validation_error")


def test_me_returns_the_authenticated_identity(client: TestClient) -> None:
    token = login(client)

    response = client.get(f"{API}/auth/me", headers=bearer(token))

    assert response.status_code == 200
    assert response.json() == {
        "id": 1,
        "username": DEFAULT_USERNAME,
        "display_name": DEFAULT_DISPLAY_NAME,
    }


def test_logout_revokes_the_current_session_only(client: TestClient) -> None:
    first, second = login(client), login(client)

    response = client.post(f"{API}/auth/logout", headers=bearer(first))

    assert (response.status_code, response.content) == (204, b"")
    assert client.get(f"{API}/auth/me", headers=bearer(first)).status_code == 401
    assert client.get(f"{API}/auth/me", headers=bearer(second)).status_code == 200


def test_every_rejection_cause_gets_the_same_single_not_authenticated_error(
    deps: AppDependencies, client: TestClient, db_engine: Engine
) -> None:
    revoked = login(client)
    client.post(f"{API}/auth/logout", headers=bearer(revoked))
    expired = login(client)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE user_sessions SET created_at = now() - interval '2 hours', "
                "expires_at = now() - interval '1 hour' "
                "WHERE token_hash = :hash"
            ),
            {"hash": hashlib.sha256(expired.encode()).hexdigest()},
        )
    create_user(deps, "luis.tecnico", display_name="Luis Técnico")
    deactivated = login(client, "luis.tecnico")
    set_user_active(deps, "luis.tecnico", active=False)

    attempts = {
        "missing": {},
        "empty": {"Authorization": ""},
        "wrong_scheme": {"Authorization": f"Basic {login(client)}"},
        "no_token": {"Authorization": "Bearer"},
        "garbage": bearer("token-inexistente"),
        "revoked": bearer(revoked),
        "expired": bearer(expired),
        "deactivated": bearer(deactivated),
    }

    errors = {}
    for name, headers in attempts.items():
        response = client.get(f"{API}/auth/me", headers=headers)
        assert error_body(response, 401, "not_authenticated") == NOT_AUTHENTICATED, name
        errors[name] = response.text
    assert len(set(errors.values())) == 1


def test_logout_without_a_valid_session_is_not_authenticated(client: TestClient) -> None:
    response = client.post(f"{API}/auth/logout", headers=bearer("token-inexistente"))

    error_body(response, 401, "not_authenticated")


def test_the_http_log_records_the_authenticated_user_but_no_secret(
    deps: AppDependencies, client: TestClient, caplog: pytest.LogCaptureFixture, db_engine: Engine
) -> None:
    caplog.set_level(logging.DEBUG)

    token = login(client)
    client.get(f"{API}/auth/me", headers=bearer(token))
    client.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": "mala-clave-01"}
    )
    client.get(f"{API}/auth/me", headers=bearer("token-inexistente-777"))

    http = [r for r in caplog.records if r.getMessage() == "http_request"]
    assert [
        (r.__dict__["method"], r.__dict__["route"], r.__dict__["http_status"]) for r in http
    ] == [
        ("POST", "/api/v1/auth/login", 200),
        ("GET", "/api/v1/auth/me", 200),
        ("POST", "/api/v1/auth/login", 401),
        ("GET", "/api/v1/auth/me", 401),
    ]
    assert [r.__dict__["user_id"] for r in http] == [None, 1, None, None]
    stored_hash = rows(db_engine, "SELECT password_hash FROM users")[0]["password_hash"]
    output = rendered_logs(caplog.records)
    forbidden = [DEFAULT_PASSWORD, "mala-clave-01", token, "token-inexistente-777", stored_hash]
    assert [value for value in forbidden if value in output] == []
    assert "authorization" not in output.lower() and "bearer" not in output.lower()


def test_no_llm_or_embedding_provider_events_happen_during_authentication(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    token = login(client)
    client.get(f"{API}/auth/me", headers=bearer(token))
    client.post(f"{API}/auth/logout", headers=bearer(token))

    assert [r for r in caplog.records if r.getMessage() in {"llm_call", "embedding_call"}] == []


def test_the_openapi_document_describes_the_authentication_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert set(paths[f"{API}/auth/login"]) == {"post"}
    assert set(paths[f"{API}/auth/logout"]) == {"post"}
    assert set(paths[f"{API}/auth/me"]) == {"get"}


def test_an_unavailable_database_is_503_without_driver_details() -> None:
    settings = Settings(  # type: ignore[call-arg]
        database_url="postgresql+psycopg://usuario:clave@127.0.0.1:1/inexistente",
        embedding_provider="none",
    )
    unavailable = build_dependencies(settings)
    try:
        response = make_client(unavailable).post(
            f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD}
        )
    finally:
        unavailable.close()

    error = error_body(response, 503, "database_unavailable")
    assert error["message"] == "El almacén de datos no está disponible."
    assert "clave" not in response.text and "127.0.0.1" not in response.text
