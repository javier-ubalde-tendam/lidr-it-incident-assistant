"""Tipos comunes de los esquemas de la API (contracts/api-rest.md §1)."""

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


# Fechas ISO-8601 siempre en UTC, con independencia de la zona de la sesión de la base de datos.
UtcDatetime = Annotated[datetime, AfterValidator(_to_utc)]


class ApiModel(BaseModel):
    """Respuesta construida desde las vistas (dataclasses) de los servicios."""

    model_config = ConfigDict(from_attributes=True)


class UserRefOut(ApiModel):
    id: int
    display_name: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]]


class ErrorResponse(BaseModel):
    error: ErrorBody


Responses = dict[int | str, dict[str, Any]]
UNAUTHENTICATED: Responses = {401: {"model": ErrorResponse}}
UNAUTHENTICATED_OR_MISSING: Responses = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
}
