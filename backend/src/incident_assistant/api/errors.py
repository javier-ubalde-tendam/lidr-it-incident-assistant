"""Formato único de error de la API (contracts/api-rest.md §1; FR-029, FR-043; AC-05).

Toda respuesta de error es `{"error": {"code", "message", "details"}}`. Los mensajes son textos
fijos: nunca incluyen valores recibidos, sentencias SQL, mensajes del controlador ni excepciones.
"""

import logging
import re
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from incident_assistant.logging_setup import unexpected_error_fields

logger = logging.getLogger(__name__)

INTERNAL_ERROR = "internal_error"
INTERNAL_ERROR_MESSAGE = "Error interno del servidor."
VALIDATION_MESSAGE = "La petición no es válida."
DATABASE_UNAVAILABLE_MESSAGE = "El almacén de datos no está disponible."
HTTP_ERRORS = {
    status.HTTP_404_NOT_FOUND: ("not_found", "El recurso no existe."),
    status.HTTP_405_METHOD_NOT_ALLOWED: ("method_not_allowed", "Método no permitido."),
}
DEFAULT_HTTP_ERROR = ("http_error", "La petición no se ha podido atender.")

_SAFE_LOCATION_PART = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
UNSAFE_LOCATION_PART = "?"


class ApiError(Exception):
    """Error de negocio con código estable; `details` nunca incluye datos recibidos."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Sequence[dict[str, Any]] = (),
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = list(details)


def error_response(
    status_code: int, code: str, message: str, details: Sequence[dict[str, Any]] = ()
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": list(details)}}
    return JSONResponse(status_code=status_code, content=body)


def internal_error_response() -> JSONResponse:
    return error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, INTERNAL_ERROR, INTERNAL_ERROR_MESSAGE
    )


def _location_part(part: object) -> str:
    if isinstance(part, int):
        return str(part)
    if isinstance(part, str) and _SAFE_LOCATION_PART.match(part):
        return part
    return UNSAFE_LOCATION_PART


def _validation_details(error: RequestValidationError) -> list[dict[str, Any]]:
    details = []
    for item in error.errors():
        code = "required" if item["type"] == "missing" else str(item["type"])
        field = ".".join(_location_part(part) for part in item["loc"])
        details.append({"field": field, "code": code})
    return details


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status_code, error.code, error.message, error.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(
            422,
            "validation_error",
            VALIDATION_MESSAGE,
            _validation_details(error),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, error: StarletteHTTPException) -> JSONResponse:
        code, message = HTTP_ERRORS.get(error.status_code, DEFAULT_HTTP_ERROR)
        return error_response(error.status_code, code, message)

    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    async def database_unavailable(_request: Request, error: Exception) -> JSONResponse:
        logger.error(
            "database_unavailable",
            extra={"error_code": "database_unavailable", "status": type(error).__name__},
        )
        return error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "database_unavailable",
            DATABASE_UNAVAILABLE_MESSAGE,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(_request: Request, error: Exception) -> JSONResponse:
        logger.error("unhandled_exception", extra=unexpected_error_fields(error))
        return internal_error_response()
