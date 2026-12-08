"""Repositorio de tickets: upsert por clave de origen y lectura del estado almacenado.

Implementa `StoredStateReader` (lecturas con sesiones propias de solo lectura) y ofrece las
escrituras que `ImportApplier` ejecuta dentro de la transacción de cada ticket (FR-006, FR-007,
FR-018). La identidad interna del ticket (`id`) nunca cambia en una actualización.
"""

import uuid
from collections.abc import Collection, Iterator, Sequence
from typing import Any

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models.tickets import Ticket
from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.domain.enums import TicketStatus
from incident_assistant.ingestion.planner import StoredTicketState, TicketPlan
from incident_assistant.ingestion.records import SourceKey
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.repositories.resolutions import ResolutionRepository

IDENTITY_CONSTRAINT = "uq_tickets_source_system_external_id"
CHUNK_SIZE = 500


def _chunks[T](items: Sequence[T]) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), CHUNK_SIZE):
        yield items[start : start + CHUNK_SIZE]


class TicketRepository:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        journal: JournalRepository | None = None,
        resolutions: ResolutionRepository | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._journal = journal or JournalRepository()
        self._resolutions = resolutions or ResolutionRepository()

    # --- Lectura: puerto `StoredStateReader` --------------------------------------------------

    def existing_ticket_keys(self, keys: Collection[SourceKey]) -> set[SourceKey]:
        found: set[SourceKey] = set()
        with self._session_factory() as session:
            for chunk in _chunks(list(keys)):
                statement = select(Ticket.source_system, Ticket.external_id).where(
                    tuple_(Ticket.source_system, Ticket.external_id).in_(
                        [tuple(key) for key in chunk]
                    )
                )
                found.update(SourceKey(*row) for row in session.execute(statement))
        return found

    def load_ticket_states(self, keys: Collection[SourceKey]) -> dict[SourceKey, StoredTicketState]:
        states: dict[SourceKey, StoredTicketState] = {}
        with self._session_factory() as session:
            for chunk in _chunks(list(keys)):
                statement = select(Ticket).where(
                    tuple_(Ticket.source_system, Ticket.external_id).in_(
                        [tuple(key) for key in chunk]
                    )
                )
                tickets = session.execute(statement).scalars().all()
                ids = [ticket.id for ticket in tickets]
                journal = self._journal.load_for_tickets(session, ids)
                resolutions = self._resolutions.load_imported_for_tickets(session, ids)
                for ticket in tickets:
                    states[SourceKey(ticket.source_system, ticket.external_id)] = StoredTicketState(
                        id=ticket.id,
                        source_fingerprint=ticket.source_fingerprint,
                        is_search_eligible=ticket.is_search_eligible,
                        protection_categories=tuple(ticket.protection_categories),
                        journal=journal.get(ticket.id, ()),
                        resolutions=resolutions.get(ticket.id, ()),
                    )
        return states

    def has_technician_confirmed(self, ticket_id: int) -> bool:
        with self._session_factory() as session:
            return self._resolutions.has_technician_confirmed(session, ticket_id)

    def refresh_eligibility(
        self, ticket_id: int, policy: EligibilityPolicy, *, session: Session | None = None
    ) -> bool | None:
        """Recalcula y persiste la elegibilidad de un ticket ya almacenado (Flujo D).

        Devuelve `None` si el ticket no existe; en otro caso, la elegibilidad resultante. Con
        `session` se ejecuta dentro de esa transacción (alta o corrección de una resolución
        confirmada, que ya bloquea el ticket); sin ella, en una transacción propia.
        """
        if session is not None:
            return self._refresh_eligibility(session, ticket_id, policy)
        with self._session_factory.begin() as own_session:
            return self._refresh_eligibility(own_session, ticket_id, policy)

    def _refresh_eligibility(
        self, session: Session, ticket_id: int, policy: EligibilityPolicy
    ) -> bool | None:
        row = session.execute(
            select(Ticket.status, Ticket.description, Ticket.is_search_eligible)
            .where(Ticket.id == ticket_id)
            .with_for_update()
        ).one_or_none()
        if row is None:
            return None
        eligible = policy.is_eligible(
            status=TicketStatus(row.status),
            description=row.description,
            has_technician_confirmed_resolution=self._resolutions.has_technician_confirmed(
                session, ticket_id
            ),
        )
        if eligible != row.is_search_eligible:
            session.execute(
                update(Ticket)
                .where(Ticket.id == ticket_id)
                .values(
                    is_search_eligible=eligible,
                    eligibility_changed_at=func.now(),
                    updated_at=func.now(),
                )
            )
        return eligible

    # --- Escritura dentro de la transacción del ticket ------------------------------------------

    def write(self, session: Session, plan: TicketPlan, job_id: uuid.UUID) -> int:
        """Alta o actualización de los campos del ticket; devuelve su identidad interna.

        Las altas usan `INSERT … ON CONFLICT` sobre la clave de origen: si otra ejecución creó el
        ticket entre la planificación y la aplicación, se actualiza conservando su `id`.
        Las actualizaciones usan `UPDATE` por `id` para no consumir secuencias.
        """
        ticket = plan.ticket
        assert ticket is not None
        values: dict[str, Any] = {
            "short_description": ticket.short_description,
            "description": ticket.description,
            "summary": ticket.summary,
            "source_status": ticket.source_status,
            "status": ticket.status.value,
            "category": ticket.category,
            "priority": ticket.priority,
            "assignment_group": ticket.assignment_group,
            "opened_at": ticket.opened_at,
            "resolved_at": ticket.resolved_at,
            "closed_at": ticket.closed_at,
            "source_fingerprint": ticket.source_fingerprint,
            "data_protection_applied": plan.data_protection_applied,
            "protection_categories": list(plan.protection_categories),
            "is_search_eligible": plan.is_search_eligible,
        }
        if plan.eligibility_changed:
            values["eligibility_changed_at"] = func.now()
        if plan.stored_id is not None:
            session.execute(
                update(Ticket)
                .where(Ticket.id == plan.stored_id)
                .values(**values, updated_by_job_id=job_id, updated_at=func.now())
            )
            return plan.stored_id
        insertion = insert(Ticket).values(
            source_system=ticket.key.source_system,
            external_id=ticket.key.external_id,
            **values,
            created_by_job_id=job_id,
            updated_by_job_id=job_id,
        )
        upsert = insertion.on_conflict_do_update(
            constraint=IDENTITY_CONSTRAINT,
            set_={
                **{name: insertion.excluded[name] for name in values},
                "updated_by_job_id": job_id,
                "updated_at": func.now(),
            },
        ).returning(Ticket.id)
        return int(session.execute(upsert).scalar_one())

    def update_protection(self, session: Session, plan: TicketPlan, job_id: uuid.UUID) -> None:
        """Marca de protección de un ticket que solo recibe hijos en este lote."""
        assert plan.stored_id is not None
        session.execute(
            update(Ticket)
            .where(Ticket.id == plan.stored_id)
            .values(
                data_protection_applied=plan.data_protection_applied,
                protection_categories=list(plan.protection_categories),
                updated_by_job_id=job_id,
                updated_at=func.now(),
            )
        )

    def touch(self, session: Session, ticket_id: int, job_id: uuid.UUID) -> None:
        """Registra el lote que modificó los hijos del ticket sin reescribir sus campos."""
        session.execute(
            update(Ticket)
            .where(Ticket.id == ticket_id)
            .values(updated_by_job_id=job_id, updated_at=func.now())
        )
