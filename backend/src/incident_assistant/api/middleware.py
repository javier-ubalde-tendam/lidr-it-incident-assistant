"""Log HTTP de cada petición con la plantilla de ruta (R-18; FR-029; AC-05).

Registra método, plantilla de ruta (`/api/v1/tickets/{ticket_id}`), estado y duración; nunca la URL
con parámetros de consulta ni identificadores concretos. Las excepciones no controladas se
convierten aquí en `500 internal_error` y se registran solo con su tipo y origen, de modo que ni la
respuesta ni los logs de la API incluyen el mensaje de la excepción.
"""

import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from incident_assistant.api.errors import internal_error_response
from incident_assistant.logging_setup import unexpected_error_fields

logger = logging.getLogger(__name__)

UNMATCHED_ROUTE = "unmatched"
INTERNAL_ERROR_STATUS = 500


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.monotonic()
        response_started = False
        http_status = INTERNAL_ERROR_STATUS

        async def send_and_track(message: Message) -> None:
            nonlocal response_started, http_status
            if message["type"] == "http.response.start":
                response_started = True
                http_status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_and_track)
        except Exception as error:
            logger.error("unhandled_exception", extra=unexpected_error_fields(error))
            if response_started:
                raise
            http_status = INTERNAL_ERROR_STATUS
            await internal_error_response()(scope, receive, send)
        finally:
            self._log(scope, http_status, started)

    @staticmethod
    def _log(scope: Scope, http_status: int, started: float) -> None:
        route = getattr(scope.get("route"), "path", None)
        user_id = (scope.get("state") or {}).get("user_id")
        logger.info(
            "http_request",
            extra={
                "method": scope["method"],
                "route": route if isinstance(route, str) else UNMATCHED_ROUTE,
                "http_status": http_status,
                "user_id": user_id,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
