"""Rutas de consulta de tickets, sin LLM ni proveedores de IA (api-rest.md §4; FR-005–FR-007)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query

from incident_assistant.api.deps import CurrentUser, Dependencies
from incident_assistant.api.errors import ApiError
from incident_assistant.api.schemas.common import UNAUTHENTICATED, UNAUTHENTICATED_OR_MISSING
from incident_assistant.api.schemas.tickets import TicketDetailOut, TicketPageOut
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.tickets.query_service import (
    DEFAULT_PAGE_SIZE,
    PAGE_SIZE_MAX,
    QUERY_MAX_LENGTH,
    TicketFilters,
)

router = APIRouter(prefix="/api/v1/tickets", tags=["tickets"])

TicketStatus = Literal["new", "in_progress", "on_hold", "resolved", "closed", "canceled"]
MAX_PAGE = 2**31 - 1
MAX_TICKET_ID = 2**63 - 1
TICKET_NOT_FOUND = "El ticket no existe."


@router.get("", responses=UNAUTHENTICATED)
def list_tickets(
    _user: CurrentUser,
    dependencies: Dependencies,
    q: Annotated[str | None, Query(max_length=QUERY_MAX_LENGTH)] = None,
    status: TicketStatus | None = None,
    priority: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    category: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
    team: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
    has_analysis: bool | None = None,
    page: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 1,
    page_size: Annotated[int, Query(ge=1, le=PAGE_SIZE_MAX)] = DEFAULT_PAGE_SIZE,
) -> TicketPageOut:
    filters = TicketFilters(
        q=q,
        status=status,
        priority=priority,
        category=category,
        team=team,
        has_analysis=has_analysis,
    )
    result = dependencies.ticket_query_service.list_tickets(filters, page=page, page_size=page_size)
    return TicketPageOut.model_validate(result)


@router.get("/{ticket_id}", responses=UNAUTHENTICATED_OR_MISSING)
def get_ticket(
    ticket_id: Annotated[int, Path(ge=1, le=MAX_TICKET_ID)],
    _user: CurrentUser,
    dependencies: Dependencies,
) -> TicketDetailOut:
    try:
        detail = dependencies.ticket_query_service.get_detail(ticket_id)
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    return TicketDetailOut.model_validate(detail)
