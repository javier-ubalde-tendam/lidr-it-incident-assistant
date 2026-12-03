"""API simulada con `httpx.MockTransport` para las pruebas unitarias del frontend.

Reproduce el contrato de `contracts/api-rest.md` (login, logout, catálogo, listado y detalle) con
datos ficticios en memoria; nunca abre red ni accede a PostgreSQL.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Node

from incident_ui.api_client import ApiClient
from incident_ui.config import Settings

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "incident_ui" / "app.py"
API_BASE_URL = "http://api.test"
TEST_SETTINGS = Settings(api_base_url=API_BASE_URL, request_timeout=15.0, analyze_timeout=150.0)

USERNAME = "ana.tecnica"
PASSWORD = "contrasena-ficticia-123"  # credencial ficticia
DISPLAY_NAME = "Ana Técnica"
TOKEN = "token-ficticio-abc"


def ticket_record(ticket_id: int, **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": ticket_id,
        "source_key": f"demo:INC{ticket_id:04d}",
        "external_id": f"INC{ticket_id:04d}",
        "short_description": f"Incidencia de prueba {ticket_id}",
        "description": f"Descripción original del ticket {ticket_id}.",
        "summary": None,
        "source_status": "Closed",
        "status": "closed",
        "category": "Ticket",
        "priority": "Medium",
        "assignment_group": None,
        "opened_at": "2022-01-05T08:12:55Z",
        "resolved_at": None,
        "closed_at": "2022-01-09T10:00:00Z",
        "is_search_eligible": True,
        "data_protection_applied": False,
    }
    record.update(overrides)
    return record


def list_item(record: dict[str, Any], has_analysis: bool = False) -> dict[str, Any]:
    keys = (
        "id",
        "source_key",
        "external_id",
        "short_description",
        "status",
        "priority",
        "category",
        "assignment_group",
        "opened_at",
    )
    return {**{key: record[key] for key in keys}, "has_analysis": has_analysis}


def imported_resolution(resolution_id: int = 5, **overrides: Any) -> dict[str, Any]:
    resolution: dict[str, Any] = {
        "resolution_id": resolution_id,
        "provenance": "imported",
        "validation_status": "not_validated_by_technician",
        "version_no": 1,
        "solution_text": "Se actualizó la configuración del servidor.",
        "diagnosis": "Configuración obsoleta.",
        "steps_text": None,
        "references_text": None,
        "confirmed_by": None,
        "confirmed_at": None,
    }
    resolution.update(overrides)
    return resolution


def confirmed_resolution(resolution_id: int = 6, **overrides: Any) -> dict[str, Any]:
    return imported_resolution(
        resolution_id,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        solution_text="Reinicio del servicio de VPN.",
        confirmed_by={"id": 2, "display_name": "Luis Soporte"},
        confirmed_at="2026-12-01T09:30:00Z",
        **overrides,
    )


def history_entry(index: int, **overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "entry_type": "comment",
        "author": "others:4ggo",
        "entry_at": f"2022-01-05T08:{index:02d}:00Z",
        "content": f"Comentario número {index}.",
    }
    entry.update(overrides)
    return entry


def ticket_detail(
    record: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    resolutions: list[dict[str, Any]] | None = None,
    history_truncated: bool = False,
) -> dict[str, Any]:
    return {
        "ticket": record,
        "history": history or [],
        "history_truncated": history_truncated,
        "resolutions": resolutions or [],
        "latest_analysis": None,
        "latest_decision": None,
    }


EMPTY_CATALOG: dict[str, Any] = {"categories": [], "priorities": [], "teams": [], "sha256": "0"}


def error_response(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message, "details": []}})


class FakeApi:
    """Servidor simulado con registro de peticiones y fallos configurables."""

    def __init__(
        self,
        records: list[dict[str, Any]] | None = None,
        details: dict[int, dict[str, Any]] | None = None,
        catalog: dict[str, Any] | None = None,
        analysed_ids: set[int] | None = None,
        expires_in: timedelta = timedelta(hours=8),
    ) -> None:
        self.records = records if records is not None else []
        self.details = details or {}
        self.catalog = catalog if catalog is not None else EMPTY_CATALOG
        self.analysed_ids = analysed_ids or set()
        self.expires_in = expires_in
        self.requests: list[httpx.Request] = []
        self.valid_tokens: set[str] = set()
        self.outage: Callable[[httpx.Request], httpx.Response] | None = None

    def client(self) -> ApiClient:
        return ApiClient(TEST_SETTINGS, transport=httpx.MockTransport(self.handle))

    def revoke_sessions(self) -> None:
        self.valid_tokens.clear()

    def calls(self, method: str, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.method == method and r.url.path == f"/api/v1{path}"]

    def list_queries(self) -> list[dict[str, str]]:
        return [dict(r.url.params) for r in self.calls("GET", "/tickets")]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.outage is not None:
            return self.outage(request)
        path = request.url.path.removeprefix("/api/v1")
        if request.method == "POST" and path == "/auth/login":
            return self._login(request)
        if request.headers.get("Authorization") != f"Bearer {TOKEN}" or (
            TOKEN not in self.valid_tokens
        ):
            return error_response(401, "not_authenticated", "Sesión no válida o caducada.")
        if request.method == "POST" and path == "/auth/logout":
            self.valid_tokens.discard(TOKEN)
            return httpx.Response(204)
        if request.method == "GET" and path == "/catalog":
            return httpx.Response(200, json=self.catalog)
        if request.method == "GET" and path == "/tickets":
            return self._list(request)
        match = re.fullmatch(r"/tickets/(\d+)", path)
        if request.method == "GET" and match:
            detail = self.details.get(int(match.group(1)))
            if detail is None:
                return error_response(404, "ticket_not_found", "El ticket no existe.")
            return httpx.Response(200, json=detail)
        return error_response(404, "not_found", "Ruta inexistente.")

    def _login(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body.get("username") != USERNAME or body.get("password") != PASSWORD:
            return error_response(401, "invalid_credentials", "Usuario o contraseña incorrectos.")
        self.valid_tokens.add(TOKEN)
        expires_at = (datetime.now(UTC) + self.expires_in).isoformat().replace("+00:00", "Z")
        return httpx.Response(
            200,
            json={
                "access_token": TOKEN,
                "token_type": "bearer",
                "expires_at": expires_at,
                "user": {"id": 1, "username": USERNAME, "display_name": DISPLAY_NAME},
            },
        )

    def _list(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        selected = self.records
        if text := params.get("q"):
            needle = text.lower()
            selected = [
                r
                for r in selected
                if needle in r["external_id"].lower() or needle in r["short_description"].lower()
            ]
        for field, key in (
            ("status", "status"),
            ("priority", "priority"),
            ("category", "category"),
            ("assignment_group", "team"),
        ):
            if value := params.get(key):
                selected = [r for r in selected if r[field] == value]
        if (flag := params.get("has_analysis")) is not None:
            wanted = flag == "true"
            selected = [r for r in selected if (r["id"] in self.analysed_ids) == wanted]
        page = int(params.get("page", "1"))
        size = int(params.get("page_size", "25"))
        window = selected[(page - 1) * size : page * size]
        items = [list_item(r, r["id"] in self.analysed_ids) for r in window]
        return httpx.Response(
            200, json={"items": items, "page": page, "page_size": size, "total": len(selected)}
        )


def new_app(fake: FakeApi) -> AppTest:
    app = AppTest.from_file(str(APP_FILE), default_timeout=10)
    app.session_state["api_client"] = fake.client()
    return app


def login(app: AppTest) -> AppTest:
    app.run()
    app.text_input(key="login_username").input(USERNAME)
    app.text_input(key="login_password").input(PASSWORD)
    app.button(key="login_submit").click()
    return app.run()


def walk(node: Node) -> list[Any]:
    found: list[Any] = []
    for child in getattr(node, "children", {}).values():
        found.append(child)
        found.extend(walk(child))
    return found


def visible_text(app: AppTest) -> str:
    parts: list[str] = []
    for element in walk(app.main) + walk(app.sidebar):
        if element.type in {"text_input", "password_input"}:
            continue
        for attribute in ("value", "label"):
            value = getattr(element, attribute, None)
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts)


def sidebar_text(app: AppTest) -> str:
    return "\n".join(str(getattr(element, "value", "")) for element in walk(app.sidebar))
