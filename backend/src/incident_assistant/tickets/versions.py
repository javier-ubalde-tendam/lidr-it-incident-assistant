"""Versión actual de un ticket y detección de cambios respecto a un análisis (FR-012; api-rest §4).

Un análisis captura `tickets.source_fingerprint` (campos de origen) y la huella del historial al
crearse. El ticket «ha cambiado» si alguna de las dos difiere de la actual; `changed_parts` indica
cuál (`ticket`, `history`). Una única definición que comparten el alta del análisis y las lecturas.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from incident_assistant.db.models import Ticket, TicketJournalEntry
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.domain.fingerprints import history_fingerprint


def current_versions(session: Session, ticket_id: int) -> tuple[str, str]:
    """Huella de los campos de origen y del historial; `TicketNotFound` si no existe."""
    source_fingerprint = session.execute(
        select(Ticket.source_fingerprint).where(Ticket.id == ticket_id)
    ).scalar_one_or_none()
    if source_fingerprint is None:
        raise TicketNotFound(ticket_id)
    entries = session.execute(
        select(TicketJournalEntry.id, TicketJournalEntry.content_hash)
        .where(TicketJournalEntry.ticket_id == ticket_id)
        .order_by(TicketJournalEntry.id)
    ).all()
    return source_fingerprint, history_fingerprint((row.id, row.content_hash) for row in entries)


def changed_parts(
    session: Session, ticket_id: int, analyzed_ticket: str, analyzed_history: str
) -> list[str]:
    """Partes del ticket cambiadas desde el análisis, en orden estable (`[]` si no cambió)."""
    ticket_now, history_now = current_versions(session, ticket_id)
    parts: list[str] = []
    if ticket_now.strip() != analyzed_ticket.strip():
        parts.append("ticket")
    if history_now.strip() != analyzed_history.strip():
        parts.append("history")
    return parts
