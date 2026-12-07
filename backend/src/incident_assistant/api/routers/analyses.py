"""Rutas de análisis (Flujo B, IA) y trazas (api-rest.md §5; FR-008, FR-010, FR-012, FR-042).

`POST /tickets/{ticket_id}/analyze` es la única ruta que invoca al LLM: ejecuta el workflow de forma
síncrona y acotada y responde `201` con el detalle (también si el estado final es `failed`).
Las lecturas proyectan lo persistido, sin proveedores.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Path, Query

from incident_assistant.api.deps import CurrentUser, Dependencies
from incident_assistant.api.errors import ApiError
from incident_assistant.api.schemas.analyses import (
    AnalysisDetailOut,
    AnalysisSummaryOut,
    AnalysisTraceOut,
)
from incident_assistant.api.schemas.common import UNAUTHENTICATED_OR_MISSING, ErrorResponse
from incident_assistant.api.schemas.decisions import decision_out
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.orchestration.audit import StaleExecution
from incident_assistant.orchestration.queries import AnalysisDetailView, AnalysisNotFound
from incident_assistant.orchestration.repository import AnalysisInProgress
from incident_assistant.tickets.views import UserRef

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["analyses"])

MAX_ID = 2**63 - 1
TicketId = Annotated[int, Path(ge=1, le=MAX_ID)]
AnalysisId = Annotated[int, Path(ge=1, le=MAX_ID)]
TICKET_NOT_FOUND = "El ticket no existe."
ANALYSIS_NOT_FOUND = "El análisis no existe."
IN_PROGRESS = "Ya hay un análisis en curso para el ticket."
LLM_NOT_CONFIGURED = "El análisis no está disponible: no hay un modelo de lenguaje configurado."
ANALYZE_RESPONSES = {
    **UNAUTHENTICATED_OR_MISSING,
    409: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


def _detail_out(view: AnalysisDetailView) -> AnalysisDetailOut:
    summary = view.summary
    return AnalysisDetailOut.model_validate(
        {
            "id": summary.id,
            "ticket_id": summary.ticket_id,
            "status": summary.status,
            "status_reason": summary.status_reason,
            "requested_by": summary.requested_by,
            "requested_at": summary.requested_at,
            "finished_at": summary.finished_at,
            "duration_ms": summary.duration_ms,
            "ticket_changed_since_analysis": summary.ticket_changed_since_analysis,
            "changed_parts": summary.changed_parts,
            "triage": view.triage,
            "investigation": view.investigation,
            "sources": view.sources,
            "decision": decision_out(view.decision),
            "usage": view.usage,
        }
    )


@router.post("/tickets/{ticket_id}/analyze", status_code=201, responses=ANALYZE_RESPONSES)
def analyze_ticket(
    ticket_id: TicketId, user: CurrentUser, dependencies: Dependencies
) -> AnalysisDetailOut:
    queries = dependencies.analysis_query_service
    try:
        queries.ensure_ticket(ticket_id)
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    orchestrator = dependencies.analysis_orchestrator
    if orchestrator is None:
        raise ApiError(503, "llm_not_configured", LLM_NOT_CONFIGURED)
    try:
        outcome = orchestrator.analyze(ticket_id, UserRef(user.id, user.display_name))
        analysis_id = outcome.analysis_id
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    except AnalysisInProgress as running:
        raise ApiError(
            409, "analysis_in_progress", IN_PROGRESS, [{"analysis_id": running.analysis_id}]
        ) from None
    except StaleExecution as stale:
        # La ejecución perdió la propiedad (la recuperación cerró el análisis): se describe el
        # análisis concreto que se perdió, ya cerrado como `failed`/`interrupted`.
        logger.warning("analysis_response_superseded", extra={"ticket_id": ticket_id})
        if stale.analysis_id is None:
            raise
        analysis_id = stale.analysis_id
    return _detail_out(queries.get_detail(analysis_id))


@router.get(
    "/tickets/{ticket_id}/analyses",
    responses=UNAUTHENTICATED_OR_MISSING,
)
def list_ticket_analyses(
    ticket_id: TicketId,
    _user: CurrentUser,
    dependencies: Dependencies,
    latest: Annotated[bool, Query()] = False,
) -> list[AnalysisSummaryOut]:
    try:
        views = dependencies.analysis_query_service.list_for_ticket(ticket_id, latest=latest)
    except TicketNotFound:
        raise ApiError(404, "ticket_not_found", TICKET_NOT_FOUND) from None
    return [AnalysisSummaryOut.model_validate(view) for view in views]


@router.get("/analyses/{analysis_id}", responses=UNAUTHENTICATED_OR_MISSING)
def get_analysis(
    analysis_id: AnalysisId, _user: CurrentUser, dependencies: Dependencies
) -> AnalysisDetailOut:
    try:
        view = dependencies.analysis_query_service.get_detail(analysis_id)
    except AnalysisNotFound:
        raise ApiError(404, "analysis_not_found", ANALYSIS_NOT_FOUND) from None
    return _detail_out(view)


@router.get("/analyses/{analysis_id}/trace", responses=UNAUTHENTICATED_OR_MISSING)
def get_analysis_trace(
    analysis_id: AnalysisId, _user: CurrentUser, dependencies: Dependencies
) -> AnalysisTraceOut:
    try:
        view = dependencies.analysis_query_service.get_trace(analysis_id)
    except AnalysisNotFound:
        raise ApiError(404, "analysis_not_found", ANALYSIS_NOT_FOUND) from None
    return AnalysisTraceOut.model_validate(view)
