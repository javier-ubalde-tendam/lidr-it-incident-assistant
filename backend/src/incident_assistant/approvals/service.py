"""`ApprovalService`: decisión humana sobre la propuesta de equipo (T034; FR-030–FR-032; AC-03).

Registra una aprobación, modificación o rechazo de la propuesta de equipo del Triage. Solo escribe
en `approval_decisions`: no modifica el ticket, el análisis ni sus resultados y no invoca LLM,
embeddings ni sistemas externos (FR-032). La unicidad por análisis y la inmutabilidad las
garantiza la base de datos; aquí se traduce la violación de unicidad (doble envío o concurrencia)
en `DecisionAlreadyExists`.

Los equipos se comparan con la normalización del catálogo (`btrim`, sin equivalencias adicionales,
research R-12) y se validan contra el catálogo **vigente**, también al aprobar. El comentario se
recorta, se limita a 2 000 caracteres y se le enmascaran los secretos antes de persistirse.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.approvals.views import DecisionView, decision_for_analysis
from incident_assistant.db.models import Analysis, ApprovalDecision
from incident_assistant.db.models.approvals import COMMENT_MAX_LENGTH, DECISIONS
from incident_assistant.orchestration.queries import AnalysisNotFound
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.catalog import CatalogService
from incident_assistant.tickets.views import UserRef

UNIQUE_ANALYSIS_CONSTRAINT = "uq_approval_decisions_analysis_id"


class NoValidProposal(Exception):
    """El análisis no tiene una propuesta de equipo válida sobre la que decidir."""


class DecisionAlreadyExists(Exception):
    def __init__(self, decision_id: int) -> None:
        super().__init__(decision_id)
        self.decision_id = decision_id


class InvalidDecision(ValueError):
    """Decisión inválida; `field` y `code` no contienen nunca valores recibidos."""

    def __init__(self, field: str, code: str) -> None:
        super().__init__(f"{field}:{code}")
        self.field = field
        self.code = code


@dataclass(frozen=True)
class _Proposal:
    team: str
    category: str | None
    priority: str | None


def _trimmed(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip(" ")
    return text or None


def _label(result: dict[str, Any], key: str) -> str | None:
    entry = result.get(key)
    return _trimmed(entry.get("value")) if isinstance(entry, dict) else None


class ApprovalService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        catalog: CatalogService,
        protector: DataProtector | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._catalog = catalog
        self._protector = protector or DataProtector()

    def get_for_analysis(self, analysis_id: int) -> DecisionView | None:
        with self._session_factory() as session:
            return decision_for_analysis(session, analysis_id)

    def decide(
        self,
        analysis_id: int,
        decision: str,
        *,
        author: UserRef,
        final_team: str | None = None,
        comment: str | None = None,
    ) -> DecisionView:
        """Registra la decisión del usuario autenticado `author` sobre el análisis."""
        if decision not in DECISIONS:
            raise InvalidDecision("decision", "invalid_choice")
        with self._session_factory() as session:
            analysis = session.get(Analysis, analysis_id)
            if analysis is None:
                raise AnalysisNotFound(analysis_id)
            existing = decision_for_analysis(session, analysis_id)
            if existing is not None:
                raise DecisionAlreadyExists(existing.id)
            proposal = self._proposal(analysis)
            ticket_id = analysis.ticket_id
        final, text = self._validated(decision, proposal, final_team, comment)
        row = ApprovalDecision(
            analysis_id=analysis_id,
            ticket_id=ticket_id,
            decided_by_user_id=author.id,
            decided_at=datetime.now(UTC),
            decision=decision,
            proposed_team=proposal.team,
            proposed_category=proposal.category,
            proposed_priority=proposal.priority,
            final_team=final,
            comment=text,
        )
        with self._session_factory() as session:
            try:
                with session.begin():
                    session.add(row)
                    session.flush()
            except IntegrityError as error:
                if not _is_duplicate(error):
                    raise
                winner = decision_for_analysis(session, analysis_id)
                if winner is None:
                    raise
                raise DecisionAlreadyExists(winner.id) from None
            return DecisionView(
                id=row.id,
                analysis_id=analysis_id,
                ticket_id=ticket_id,
                decision=decision,
                proposed_team=proposal.team,
                proposed_category=proposal.category,
                proposed_priority=proposal.priority,
                final_team=final,
                comment=text,
                decided_by=author,
                decided_at=row.decided_at,
            )

    @staticmethod
    def _proposal(analysis: Analysis) -> _Proposal:
        result = analysis.triage_result
        if not analysis.has_valid_team_proposal or not isinstance(result, dict):
            raise NoValidProposal()
        team = _label(result, "team")
        if team is None:
            raise NoValidProposal()
        return _Proposal(team, _label(result, "category"), _label(result, "priority"))

    def _validated(
        self, decision: str, proposal: _Proposal, final_team: str | None, comment: str | None
    ) -> tuple[str | None, str | None]:
        text = self._comment(decision, comment)
        requested = _trimmed(final_team)
        teams = {entry.value for entry in self._catalog.current().teams}
        if decision == "approved":
            if requested is not None and requested != proposal.team:
                raise InvalidDecision("final_team", "must_match_proposal")
            if proposal.team not in teams:
                raise InvalidDecision("final_team", "team_not_in_catalog")
            return proposal.team, text
        if decision == "modified":
            if requested is None:
                raise InvalidDecision("final_team", "required")
            if requested == proposal.team:
                raise InvalidDecision("final_team", "must_differ_from_proposal")
            if requested not in teams:
                raise InvalidDecision("final_team", "team_not_in_catalog")
            return requested, text
        if requested is not None:
            raise InvalidDecision("final_team", "not_allowed")
        return None, text

    def _comment(self, decision: str, comment: str | None) -> str | None:
        text = (comment or "").strip()
        if len(text) > COMMENT_MAX_LENGTH:
            raise InvalidDecision("comment", "too_long")
        if not text:
            if decision != "approved":
                raise InvalidDecision("comment", "required")
            return None
        masked = self._protector.mask_secrets(text).text
        if len(masked) > COMMENT_MAX_LENGTH:
            raise InvalidDecision("comment", "too_long")
        return masked


def _is_duplicate(error: IntegrityError) -> bool:
    diagnostics = getattr(error.orig, "diag", None)
    return getattr(diagnostics, "constraint_name", None) == UNIQUE_ANALYSIS_CONSTRAINT
