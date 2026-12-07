"""Esquemas de la decisión de asignación (contracts/api-rest.md §6).

El cuerpo no admite campos de autoría ni ningún otro campo desconocido (FR-002): el autor es
siempre el usuario autenticado. El límite del comentario es el del contrato (2 000 caracteres).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.api.schemas.common import ApiModel, UserRefOut, UtcDatetime
from incident_assistant.approvals.views import DecisionView

COMMENT_MAX_LENGTH = 2000
TEAM_MAX_LENGTH = 255


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "modified", "rejected"]
    final_team: str | None = Field(default=None, max_length=TEAM_MAX_LENGTH)
    comment: str | None = Field(default=None, max_length=COMMENT_MAX_LENGTH)


class ProposedOut(ApiModel):
    team: str
    category: str | None
    priority: str | None


class DecisionOut(ApiModel):
    id: int
    analysis_id: int
    ticket_id: int
    decision: str
    proposed: ProposedOut
    final_team: str | None
    comment: str | None
    decided_by: UserRefOut
    decided_at: UtcDatetime


class LatestDecisionOut(ApiModel):
    decision: str
    final_team: str | None
    decided_at: UtcDatetime
    decided_by: UserRefOut


def decision_out(view: DecisionView | None) -> DecisionOut | None:
    if view is None:
        return None
    return DecisionOut(
        id=view.id,
        analysis_id=view.analysis_id,
        ticket_id=view.ticket_id,
        decision=view.decision,
        proposed=ProposedOut(
            team=view.proposed_team,
            category=view.proposed_category,
            priority=view.proposed_priority,
        ),
        final_team=view.final_team,
        comment=view.comment,
        decided_by=UserRefOut(id=view.decided_by.id, display_name=view.decided_by.display_name),
        decided_at=view.decided_at,
    )
