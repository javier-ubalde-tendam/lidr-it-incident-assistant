"""Siembra de análisis para las pruebas de decisión humana (T034, T035, T037).

Inserta directamente en la base de datos (sin orquestador, sin LLM y sin embeddings): tickets con
equipos en el catálogo vigente y un análisis con o sin propuesta de equipo válida. No consume
ningún proveedor de IA.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import null

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import Analysis
from tests.support.builders import seed_ticket

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)
FINGERPRINT = "a" * 64
PROPOSED_TEAM = "Network Support"
OTHER_TEAM = "Service Desk"
CATALOG_TEAMS = (PROPOSED_TEAM, OTHER_TEAM)


@dataclass(frozen=True)
class SeededDecisionTarget:
    ticket_id: int
    analysis_id: int


def triage_with_team(team: str = PROPOSED_TEAM) -> dict[str, Any]:
    return {
        "summary": "La VPN no conecta desde la oficina.",
        "category": {"value": "Red", "justification": "Síntomas de red."},
        "priority": {"value": "2 - High", "justification": "Afecta a varios usuarios."},
        "team": {"value": team, "justification": "Antecedente similar."},
        "precedent_ticket_ids": [],
        "uncertainties": [],
        "missing_information": [],
    }


def seed_catalog_teams(deps: AppDependencies, teams: tuple[str, ...] = CATALOG_TEAMS) -> None:
    """Un ticket por equipo: el catálogo vigente se deriva de `assignment_group`."""
    with deps.session_factory.begin() as session:
        for index, team in enumerate(teams):
            seed_ticket(session, f"CAT{index:07d}", assignment_group=team)


def seed_decision_target(
    deps: AppDependencies,
    user_id: int,
    *,
    external_id: str = "INC0000001",
    team: str | None = PROPOSED_TEAM,
    valid_proposal: bool = True,
    ticket_fields: dict[str, Any] | None = None,
) -> SeededDecisionTarget:
    """Ticket analizado y su análisis terminado (con la propuesta de equipo indicada)."""
    with deps.session_factory.begin() as session:
        ticket = seed_ticket(
            session, external_id, status="new", **(ticket_fields or {"category": "Red"})
        )
        analysis = Analysis(
            ticket_id=ticket.id,
            requested_by_user_id=user_id,
            status="completed" if valid_proposal else "failed",
            requested_at=NOW,
            finished_at=NOW,
            duration_ms=1000,
            execution_token=uuid.uuid4(),
            ticket_fingerprint=ticket.source_fingerprint,
            history_fingerprint=FINGERPRINT,
            triage_status="completed" if valid_proposal else "failed",
            triage_reason=None if valid_proposal else "llm_unavailable",
            triage_result=triage_with_team(team or "") if valid_proposal else null(),
            has_valid_team_proposal=valid_proposal,
            investigation_status="skipped",
            config_snapshot={},
        )
        session.add(analysis)
        session.flush()
        return SeededDecisionTarget(ticket.id, analysis.id)


def add_analysis(
    deps: AppDependencies,
    user_id: int,
    ticket_id: int,
    *,
    team: str = PROPOSED_TEAM,
    valid_proposal: bool = True,
) -> int:
    """Otro análisis sobre un ticket ya existente (sembrado o importado con la CLI de 001)."""
    with deps.session_factory.begin() as session:
        analysis = Analysis(
            ticket_id=ticket_id,
            requested_by_user_id=user_id,
            status="completed" if valid_proposal else "failed",
            requested_at=NOW + timedelta(minutes=5),
            finished_at=NOW + timedelta(minutes=5),
            duration_ms=1000,
            execution_token=uuid.uuid4(),
            ticket_fingerprint=FINGERPRINT,
            history_fingerprint=FINGERPRINT,
            triage_status="completed" if valid_proposal else "failed",
            triage_reason=None if valid_proposal else "llm_unavailable",
            triage_result=triage_with_team(team) if valid_proposal else null(),
            has_valid_team_proposal=valid_proposal,
            investigation_status="skipped",
            config_snapshot={},
        )
        session.add(analysis)
        session.flush()
        return int(analysis.id)
