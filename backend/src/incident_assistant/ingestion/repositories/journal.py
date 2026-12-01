"""Repositorio del historial de tickets (data-model.md §2.2; FR-012).

Identidad de una entrada: su `external_id` o, si no lo tiene, ticket + fecha + huella del contenido.
Una entrada con `external_id` existente y contenido distinto se actualiza en el sitio (P-09).
Los métodos reciben la `Session` de la transacción del ticket (FR-018).
"""

import uuid
from collections import defaultdict
from collections.abc import Collection

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from incident_assistant.db.models.tickets import TicketJournalEntry
from incident_assistant.ingestion.planner import StoredJournalEntry
from incident_assistant.ingestion.validation import ValidatedHistoryEntry


class JournalRepository:
    def load_for_tickets(
        self, session: Session, ticket_ids: Collection[int]
    ) -> dict[int, tuple[StoredJournalEntry, ...]]:
        entries: dict[int, list[StoredJournalEntry]] = defaultdict(list)
        statement = (
            select(
                TicketJournalEntry.id,
                TicketJournalEntry.ticket_id,
                TicketJournalEntry.external_id,
                TicketJournalEntry.entry_at,
                TicketJournalEntry.author,
                TicketJournalEntry.entry_type,
                TicketJournalEntry.content_hash,
            )
            .where(TicketJournalEntry.ticket_id.in_(ticket_ids))
            .order_by(TicketJournalEntry.id)
        )
        for row in session.execute(statement):
            entries[row.ticket_id].append(
                StoredJournalEntry(
                    id=row.id,
                    external_id=row.external_id,
                    entry_at=row.entry_at,
                    author=row.author,
                    entry_type=row.entry_type,
                    content_hash=row.content_hash,
                )
            )
        return {ticket_id: tuple(items) for ticket_id, items in entries.items()}

    def insert(
        self, session: Session, ticket_id: int, entry: ValidatedHistoryEntry, job_id: uuid.UUID
    ) -> None:
        session.execute(
            insert(TicketJournalEntry).values(
                ticket_id=ticket_id,
                external_id=entry.external_id,
                entry_type=entry.entry_type,
                author=entry.author,
                entry_at=entry.entry_at,
                content=entry.content,
                content_hash=entry.content_hash,
                created_by_job_id=job_id,
                updated_by_job_id=job_id,
            )
        )

    def update(
        self, session: Session, entry_id: int, entry: ValidatedHistoryEntry, job_id: uuid.UUID
    ) -> None:
        session.execute(
            update(TicketJournalEntry)
            .where(TicketJournalEntry.id == entry_id)
            .values(
                entry_type=entry.entry_type,
                author=entry.author,
                entry_at=entry.entry_at,
                content=entry.content,
                content_hash=entry.content_hash,
                updated_by_job_id=job_id,
                updated_at=func.now(),
            )
        )
