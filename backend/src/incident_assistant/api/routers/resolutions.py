"""Resoluciones confirmadas por técnico (Flujo D; api-rest.md §7; FR-033–FR-037).

Sin LLM ni capas de IA: delega en `ResolutionService`, que puede invocar el proveedor de embeddings
solo al registrar o corregir (indexación selectiva de descripción y resumen tras el commit). El
autor es siempre el usuario autenticado; el cuerpo no acepta campos de autoría.
"""

from typing import Annotated

from fastapi import APIRouter, Path

from incident_assistant.api.deps import CurrentUser, Dependencies
from incident_assistant.api.errors import ApiError
from incident_assistant.api.schemas.common import UNAUTHENTICATED_OR_MISSING, ErrorResponse
from incident_assistant.api.schemas.resolutions import (
    ConfirmedResolutionOut,
    ResolutionCorrectionRequest,
    ResolutionCreateRequest,
    ResolutionWriteOut,
    resolution_out,
    write_out,
)
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.resolutions.service import (
    ConfirmedResolutionExists,
    InvalidResolution,
    ResolutionDraft,
    ResolutionNotFound,
    VersionConflict,
)
from incident_assistant.tickets.views import UserRef

router = APIRouter(prefix="/api/v1/tickets", tags=["resolutions"])

MAX_TICKET_ID = 2**63 - 1
TicketId = Annotated[int, Path(ge=1, le=MAX_TICKET_ID)]
TICKET_NOT_FOUND = "El ticket no existe."
RESOLUTION_NOT_FOUND = "El ticket no tiene resolución confirmada."
ALREADY_CONFIRMED = "El ticket ya tiene una resolución confirmada."
VERSION_CONFLICT = "La resolución ha cambiado desde que se consultó."
INVALID_RESOLUTION = "La resolución no es válida."
WRITE_RESPONSES = {
    **UNAUTHENTICATED_OR_MISSING,
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


def _draft(body: ResolutionCreateRequest) -> ResolutionDraft:
    return ResolutionDraft(
        solution_text=body.solution_text,
        diagnosis=body.diagnosis,
        steps_text=body.steps_text,
        references_text=body.references_text,
    )


def _invalid(error: InvalidResolution) -> ApiError:
    return ApiError(
        422,
        "validation_error",
        INVALID_RESOLUTION,
        [{"field": f"body.{error.field}", "code": error.code}],
    )


@router.get("/{ticket_id}/resolution", responses=UNAUTHENTICATED_OR_MISSING)
def get_resolution(
    ticket_id: TicketId, _user: CurrentUser, dependencies: Dependencies
) -> ConfirmedResolutionOut:
    try:
        view = dependencies.resolution_service.get_confirmed(ticket_id)
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    except ResolutionNotFound:
        raise ApiError(404, "resolution_not_found", RESOLUTION_NOT_FOUND) from None
    return resolution_out(view)


@router.post("/{ticket_id}/resolution", status_code=201, responses=WRITE_RESPONSES)
def register_resolution(
    ticket_id: TicketId,
    body: ResolutionCreateRequest,
    user: CurrentUser,
    dependencies: Dependencies,
) -> ResolutionWriteOut:
    try:
        result = dependencies.resolution_service.register_confirmed(
            ticket_id, _draft(body), author=UserRef(user.id, user.display_name)
        )
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    except ConfirmedResolutionExists as existing:
        raise ApiError(
            409,
            "confirmed_resolution_exists",
            ALREADY_CONFIRMED,
            [{"resolution_id": existing.resolution_id}],
        ) from None
    except InvalidResolution as invalid:
        raise _invalid(invalid) from None
    return write_out(result)


@router.put("/{ticket_id}/resolution", responses=WRITE_RESPONSES)
def correct_resolution(
    ticket_id: TicketId,
    body: ResolutionCorrectionRequest,
    user: CurrentUser,
    dependencies: Dependencies,
) -> ResolutionWriteOut:
    try:
        result = dependencies.resolution_service.correct_confirmed(
            ticket_id,
            _draft(body),
            expected_version_no=body.expected_version_no,
            change_reason=body.change_reason,
            author=UserRef(user.id, user.display_name),
        )
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    except ResolutionNotFound:
        raise ApiError(404, "resolution_not_found", RESOLUTION_NOT_FOUND) from None
    except VersionConflict as conflict:
        raise ApiError(
            409,
            "version_conflict",
            VERSION_CONFLICT,
            [{"current_version_no": conflict.current_version_no}],
        ) from None
    except InvalidResolution as invalid:
        raise _invalid(invalid) from None
    return write_out(result)
