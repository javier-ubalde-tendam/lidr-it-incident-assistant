"""Rutas de autenticación (contracts/api-rest.md §2; FR-001)."""

from fastapi import APIRouter, Response, status

from incident_assistant.api.deps import CurrentUser, Dependencies, Token
from incident_assistant.api.errors import ApiError
from incident_assistant.api.schemas.auth import LoginRequest, LoginResponse, UserOut
from incident_assistant.api.schemas.common import UNAUTHENTICATED
from incident_assistant.auth.service import InvalidCredentials

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", responses=UNAUTHENTICATED)
def login(body: LoginRequest, dependencies: Dependencies) -> LoginResponse:
    try:
        result = dependencies.auth_service.login(body.username, body.password)
    except InvalidCredentials as error:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "invalid_credentials", str(error)) from None
    return LoginResponse.model_validate(result)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=UNAUTHENTICATED)
def logout(_user: CurrentUser, token: Token, dependencies: Dependencies) -> Response:
    dependencies.auth_service.logout(token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", responses=UNAUTHENTICATED)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
