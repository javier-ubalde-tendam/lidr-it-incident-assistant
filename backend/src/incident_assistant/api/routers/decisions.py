"""Decisión de asignación humana (HITL; api-rest.md §6; FR-030–FR-032).

Sin LLM ni proveedores de IA: delega en `ApprovalService`, que solo escribe `approval_decisions`.
El autor es siempre el usuario autenticado; el cuerpo no acepta campos de autoría.
"""

from typing import Annotated

from fastapi import APIRouter, Path

from incident_assistant.api.deps import CurrentUser, Dependencies
from incident_assistant.api.errors import ApiError
from incident_assistant.api.schemas.common import UNAUTHENTICATED_OR_MISSING, ErrorResponse
from incident_assistant.api.schemas.decisions import DecisionOut, DecisionRequest, decision_out
from incident_assistant.approvals.service import (
    DecisionAlreadyExists,
    InvalidDecision,
    NoValidProposal,
)
from incident_assistant.orchestration.queries import AnalysisNotFound
from incident_assistant.tickets.views import UserRef

router = APIRouter(prefix="/api/v1", tags=["decisions"])

MAX_ID = 2**63 - 1
AnalysisId = Annotated[int, Path(ge=1, le=MAX_ID)]
ANALYSIS_NOT_FOUND = "El análisis no existe."
NO_VALID_PROPOSAL = "El análisis no tiene una propuesta de equipo válida."
ALREADY_DECIDED = "El análisis ya tiene una decisión."
INVALID_DECISION = "La decisión no es válida."
DECISION_RESPONSES = {
    **UNAUTHENTICATED_OR_MISSING,
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}


@router.post(
    "/analyses/{analysis_id}/decision",
    status_code=201,
    responses=DECISION_RESPONSES,
)
def decide(
    analysis_id: AnalysisId,
    body: DecisionRequest,
    user: CurrentUser,
    dependencies: Dependencies,
) -> DecisionOut:
    try:
        view = dependencies.approval_service.decide(
            analysis_id,
            body.decision,
            author=UserRef(user.id, user.display_name),
            final_team=body.final_team,
            comment=body.comment,
        )
    except AnalysisNotFound:
        raise ApiError(404, "analysis_not_found", ANALYSIS_NOT_FOUND) from None
    except DecisionAlreadyExists as existing:
        raise ApiError(
            409, "decision_already_exists", ALREADY_DECIDED, [{"decision_id": existing.decision_id}]
        ) from None
    except NoValidProposal:
        raise ApiError(409, "no_valid_proposal", NO_VALID_PROPOSAL) from None
    except InvalidDecision as invalid:
        raise ApiError(
            422,
            "validation_error",
            INVALID_DECISION,
            [{"field": f"body.{invalid.field}", "code": invalid.code}],
        ) from None
    result = decision_out(view)
    assert result is not None
    return result
