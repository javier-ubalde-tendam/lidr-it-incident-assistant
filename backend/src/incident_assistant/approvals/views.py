"""Vistas y lectura de decisiones de asignación (api-rest.md §4–§6; FR-030, FR-031)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from incident_assistant.db.models import ApprovalDecision, User
from incident_assistant.tickets.views import UserRef


@dataclass(frozen=True)
class DecisionView:
    id: int
    analysis_id: int
    ticket_id: int
    decision: str
    proposed_team: str
    proposed_category: str | None
    proposed_priority: str | None
    final_team: str | None
    comment: str | None
    decided_by: UserRef
    decided_at: datetime


def _view(row: ApprovalDecision, author: UserRef) -> DecisionView:
    return DecisionView(
        id=row.id,
        analysis_id=row.analysis_id,
        ticket_id=row.ticket_id,
        decision=row.decision,
        proposed_team=row.proposed_team,
        proposed_category=row.proposed_category,
        proposed_priority=row.proposed_priority,
        final_team=row.final_team,
        comment=row.comment,
        decided_by=author,
        decided_at=row.decided_at,
    )


def _author(session: Session, user_id: int) -> UserRef:
    name = session.execute(select(User.display_name).where(User.id == user_id)).scalar_one()
    return UserRef(user_id, name)


def decision_for_analysis(session: Session, analysis_id: int) -> DecisionView | None:
    row = session.execute(
        select(ApprovalDecision).where(ApprovalDecision.analysis_id == analysis_id)
    ).scalar_one_or_none()
    return None if row is None else _view(row, _author(session, row.decided_by_user_id))


def latest_decision_for_ticket(session: Session, ticket_id: int) -> DecisionView | None:
    row = session.execute(
        select(ApprovalDecision)
        .where(ApprovalDecision.ticket_id == ticket_id)
        .order_by(ApprovalDecision.decided_at.desc(), ApprovalDecision.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return None if row is None else _view(row, _author(session, row.decided_by_user_id))
