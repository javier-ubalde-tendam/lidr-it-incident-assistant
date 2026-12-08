"""Esquemas de las resoluciones confirmadas por técnico (contracts/api-rest.md §7).

Los cuerpos no admiten campos de autoría ni ningún otro campo desconocido: el autor es siempre el
usuario autenticado (FR-035). Límites del contrato: solución 1–20 000, resto ≤ 20 000, motivo de
corrección 1–500 (data-model.md §5).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.api.schemas.common import ApiModel, UserRefOut, UtcDatetime
from incident_assistant.resolutions.views import ConfirmedResolutionView, ConfirmedResolutionWrite

TEXT_MAX_LENGTH = 20_000
CHANGE_REASON_MAX_LENGTH = 500
VERSION_MAX = 2**31 - 1


class ResolutionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    solution_text: str = Field(min_length=1, max_length=TEXT_MAX_LENGTH)
    diagnosis: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    steps_text: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    references_text: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)


class ResolutionCorrectionRequest(ResolutionCreateRequest):
    expected_version_no: int = Field(ge=1, le=VERSION_MAX)
    change_reason: str = Field(min_length=1, max_length=CHANGE_REASON_MAX_LENGTH)


class ConfirmedVersionOut(ApiModel):
    version_no: int
    is_current: bool
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    change_reason: str | None
    created_by: UserRefOut | None
    created_at: UtcDatetime
    superseded_at: UtcDatetime | None


class ConfirmedResolutionOut(ApiModel):
    resolution_id: int
    ticket_id: int
    provenance: Literal["technician_confirmed"]
    validation_status: Literal["technician_confirmed"]
    current_version_no: int
    versions: list[ConfirmedVersionOut]


class IndexingOut(ApiModel):
    status: Literal["indexed", "unchanged", "pending", "disabled"]
    eligible: bool
    code: str | None


class ResolutionWriteOut(ApiModel):
    resolution: ConfirmedResolutionOut
    indexing: IndexingOut


def resolution_out(view: ConfirmedResolutionView) -> ConfirmedResolutionOut:
    return ConfirmedResolutionOut.model_validate(view)


def write_out(result: ConfirmedResolutionWrite) -> ResolutionWriteOut:
    return ResolutionWriteOut.model_validate(result)
