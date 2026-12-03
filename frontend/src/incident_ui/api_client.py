"""Único acceso del frontend a los datos: cliente HTTP de la API REST (R-17, FR-039).

Sin estado: el token lo aporta cada llamada (vive solo en `st.session_state`). Los errores se
tipan a partir del formato único de la API y exponen un mensaje comprensible, sin detalles
internos del servidor ni del transporte.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx

from incident_ui.config import Settings
from incident_ui.models import Catalog, LoginResult, TicketDetail, TicketPage

API_PREFIX = "/api/v1"

SESSION_ENDED_MESSAGE = "Su sesión ha caducado o ya no es válida. Identifíquese de nuevo."
UNAVAILABLE_MESSAGE = "No se puede contactar con el servicio. Inténtelo de nuevo en unos instantes."
SERVER_ERROR_MESSAGE = "El servicio ha tenido un problema temporal. Inténtelo de nuevo."
GENERIC_ERROR_MESSAGE = "No se ha podido completar la operación."

T = TypeVar("T")


class ApiClientError(Exception):
    """Error de la comunicación con la API; `user_message` es seguro para mostrarlo."""

    user_message = GENERIC_ERROR_MESSAGE

    def __init__(self) -> None:
        super().__init__(self.user_message)


class NotAuthenticated(ApiClientError):
    """401 en una operación autenticada: sesión caducada, revocada o usuario desactivado."""

    user_message = SESSION_ENDED_MESSAGE


class ApiUnavailable(ApiClientError):
    """Fallo de red, tiempo agotado o respuesta que no cumple el contrato."""

    user_message = UNAVAILABLE_MESSAGE


class ApiError(ApiClientError):
    """Error con el formato único de la API (`{"error": {"code", "message", "details"}}`)."""

    def __init__(self, status: int, code: str, message: str | None) -> None:
        self.status = status
        self.code = code
        self.message = message
        self.user_message = (
            SERVER_ERROR_MESSAGE if status >= 500 else (message or GENERIC_ERROR_MESSAGE)
        )
        super().__init__()


@dataclass(frozen=True)
class TicketFilters:
    q: str | None = None
    status: str | None = None
    priority: str | None = None
    category: str | None = None
    team: str | None = None
    has_analysis: bool | None = None

    def as_params(self) -> dict[str, str]:
        params = {
            "q": self.q,
            "status": self.status,
            "priority": self.priority,
            "category": self.category,
            "team": self.team,
        }
        selected = {key: value for key, value in params.items() if value and value.strip()}
        if self.has_analysis is not None:
            selected["has_analysis"] = "true" if self.has_analysis else "false"
        return selected


class ApiClient:
    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def login(self, username: str, password: str) -> LoginResult:
        response = self._send(
            "POST", "/auth/login", json_body={"username": username, "password": password}
        )
        return self._parse(response, LoginResult.parse)

    def logout(self, token: str) -> None:
        self._send("POST", "/auth/logout", token=token)

    def catalog(self, token: str) -> Catalog:
        return self._parse(self._send("GET", "/catalog", token=token), Catalog.parse)

    def list_tickets(
        self, token: str, filters: TicketFilters, *, page: int, page_size: int
    ) -> TicketPage:
        params = {**filters.as_params(), "page": str(page), "page_size": str(page_size)}
        response = self._send("GET", "/tickets", token=token, params=params)
        return self._parse(response, TicketPage.parse)

    def get_ticket(self, token: str, ticket_id: int) -> TicketDetail:
        response = self._send("GET", f"/tickets/{ticket_id}", token=token)
        return self._parse(response, TicketDetail.parse)

    def _send(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        params: Mapping[str, str] | None = None,
        json_body: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        headers = {"Accept": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with httpx.Client(
                base_url=self._settings.api_base_url,
                timeout=self._settings.request_timeout,
                transport=self._transport,
            ) as http:
                response = http.request(
                    method, f"{API_PREFIX}{path}", headers=headers, params=params, json=json_body
                )
        except httpx.HTTPError:
            raise ApiUnavailable() from None
        if response.is_success:
            return response
        if response.status_code == 401 and token is not None:
            raise NotAuthenticated()
        raise self._error(response)

    @staticmethod
    def _error(response: httpx.Response) -> ApiError:
        code, message = "unexpected_response", None
        try:
            error = response.json()["error"]
            code, message = str(error["code"]), error.get("message")
        except ValueError, KeyError, TypeError:
            pass
        return ApiError(response.status_code, code, message if isinstance(message, str) else None)

    @staticmethod
    def _parse(response: httpx.Response, parser: Callable[[Any], T]) -> T:
        try:
            return parser(response.json())
        except ValueError, KeyError, TypeError:
            raise ApiUnavailable() from None
