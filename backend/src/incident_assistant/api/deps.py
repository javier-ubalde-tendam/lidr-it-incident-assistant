"""Dependencias de FastAPI: composición de servicios e identidad autenticada (R-13, R-16).

`current_user` es la única fuente de identidad de la API: valida el token `Bearer`, la caducidad, la
revocación y que el usuario siga activo, y siempre responde con el mismo `401 not_authenticated`
(FR-001, FR-002). Los servicios gestionan sus propias sesiones de base de datos, por lo que las
rutas no abren sesiones SQLAlchemy.
"""

import threading
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from incident_assistant.api.errors import ApiError
from incident_assistant.auth.service import AuthenticatedUser, NotAuthenticated
from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import Settings
from incident_assistant.logging_setup import configure_logging

_bearer_scheme = HTTPBearer(auto_error=False, description="Token opaco de `POST /auth/login`.")


class DependencyProvider:
    """Entrega las dependencias de la aplicación; las construye al primer uso si no se inyectan.

    La API arranca sin base de datos ni configuración completa (p. ej. para `/health` y para
    generar el esquema OpenAPI); la composición real ocurre en la primera operación de negocio.
    """

    def __init__(self, dependencies: AppDependencies | None = None) -> None:
        self._dependencies = dependencies
        self._owned = dependencies is None
        self._lock = threading.Lock()

    def get(self) -> AppDependencies:
        if self._dependencies is None:
            with self._lock:
                if self._dependencies is None:
                    settings = Settings()  # type: ignore[call-arg]
                    configure_logging(settings.log_level, settings.log_format)
                    self._dependencies = build_dependencies(settings)
        return self._dependencies

    def close(self) -> None:
        if self._owned and self._dependencies is not None:
            self._dependencies.close()


def get_dependencies(request: Request) -> AppDependencies:
    provider: DependencyProvider = request.app.state.dependency_provider
    return provider.get()


def not_authenticated() -> ApiError:
    return ApiError(401, "not_authenticated", str(NotAuthenticated()))


def bearer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> str:
    if credentials is None:
        raise not_authenticated()
    return credentials.credentials


def current_user(
    request: Request,
    token: Annotated[str, Depends(bearer_token)],
    dependencies: Annotated[AppDependencies, Depends(get_dependencies)],
) -> AuthenticatedUser:
    try:
        user = dependencies.auth_service.authenticate(token)
    except NotAuthenticated:
        raise not_authenticated() from None
    request.state.user_id = user.id
    return user


Dependencies = Annotated[AppDependencies, Depends(get_dependencies)]
CurrentUser = Annotated[AuthenticatedUser, Depends(current_user)]
Token = Annotated[str, Depends(bearer_token)]
