"""Utilidades de pruebas para autenticación y API; credenciales y datos ficticios.

Los usuarios de las pruebas se crean con un coste de `scrypt` reducido: la verificación usa los
parámetros del propio *hash* (R-13), de modo que el login real funciona sin pagar 128 MiB por
cada usuario sembrado. El coste aprobado se comprueba en `test_hashing.py` y `test_manage_users.py`.
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from incident_assistant.api.app import create_app
from incident_assistant.auth.hashing import ScryptParams, hash_password
from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.users import User
from incident_assistant.logging_setup import JsonFormatter

FAST_SCRYPT = ScryptParams(n=2**12, r=8, p=1)
DEFAULT_USERNAME = "ana.tecnica"
DEFAULT_PASSWORD = "clave-ficticia-demo-01"
DEFAULT_DISPLAY_NAME = "Ana Técnica"
API = "/api/v1"


def create_user(
    deps: AppDependencies,
    username: str = DEFAULT_USERNAME,
    *,
    password: str = DEFAULT_PASSWORD,
    display_name: str = DEFAULT_DISPLAY_NAME,
    active: bool = True,
) -> int:
    with deps.session_factory.begin() as session:
        user = User(
            username=username,
            display_name=display_name,
            password_hash=hash_password(password, FAST_SCRYPT),
            is_active=active,
            deactivated_at=None if active else datetime.now(UTC),
        )
        session.add(user)
        session.flush()
        return int(user.id)


def set_user_active(deps: AppDependencies, username: str, *, active: bool) -> None:
    with deps.session_factory.begin() as session:
        user = session.execute(select(User).where(User.username == username)).scalar_one()
        user.is_active = active
        user.deactivated_at = None if active else datetime.now(UTC)


def make_client(deps: AppDependencies) -> TestClient:
    return TestClient(create_app(deps), raise_server_exceptions=False)


def login(
    client: TestClient, username: str = DEFAULT_USERNAME, password: str = DEFAULT_PASSWORD
) -> str:
    response = client.post(f"{API}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def rendered_logs(records: Sequence[logging.LogRecord]) -> str:
    """Los registros de la aplicación tal como los emitiría el formateador JSON.

    Se excluyen los de bibliotecas (p. ej. `httpx`, que registra la URL de las peticiones del
    cliente de pruebas): lo que se verifica es lo que la aplicación escribe en sus logs.
    """
    formatter = JsonFormatter()
    return "\n".join(
        f"{formatter.format(record)}\n{record.__dict__!r}"
        for record in records
        if record.name.startswith("incident_assistant")
    )


def error_body(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body = response.json()
    assert list(body) == ["error"]
    assert body["error"]["code"] == code
    return dict(body["error"])
