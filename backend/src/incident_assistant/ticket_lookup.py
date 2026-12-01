"""Resolución de tickets por ID o por clave de origen, solo lectura.

Compartida por `RetrievalService`, `ResolutionService` y las CLIs para no duplicar la consulta
de identidad (`source_system:external_id`).
"""

from dataclasses import dataclass

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models.tickets import Ticket


@dataclass(frozen=True)
class TicketRef:
    ticket_id: int
    source_key: str


class TicketLookup:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def by_id(self, ticket_id: int) -> TicketRef | None:
        return self._find(Ticket.id == ticket_id)

    def by_source_key(self, source_system: str, external_id: str) -> TicketRef | None:
        return self._find(Ticket.source_system == source_system, Ticket.external_id == external_id)

    def _find(self, *conditions: ColumnElement[bool]) -> TicketRef | None:
        statement = select(Ticket.id, Ticket.source_system, Ticket.external_id).where(*conditions)
        with self._session_factory() as session:
            row = session.execute(statement).one_or_none()
        if row is None:
            return None
        return TicketRef(row.id, f"{row.source_system}:{row.external_id}")
