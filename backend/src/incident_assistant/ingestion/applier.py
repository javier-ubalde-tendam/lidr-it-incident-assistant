"""Aplicación del plan de importación: una transacción por ticket (R-11; FR-017, FR-018, FR-022).

Cada ticket (fila, historial, resoluciones y elegibilidad) se confirma por completo o no se escribe:
un error de persistencia lo rechaza (`persistence_error`) y el resto del lote continúa; un error de
conexión con la base de datos es fatal y detiene la ejecución. Las escrituras se limitan al
conjunto permitido de data-model.md §5 (tickets, historial, resoluciones importadas y sus
versiones, y las unidades `index_*`); las resoluciones confirmadas por técnico solo se leen. Si el
texto indexable de un ticket cambia, sus chunks se invalidan en esa misma transacción (FR-029,
FR-030); la generación de embeddings ocurre después, fuera de ella.
"""

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.embeddings.service import EmbeddingService
from incident_assistant.ingestion.issues import Entity, ImportIssue, error_issue
from incident_assistant.ingestion.planner import (
    ChildAction,
    ImportPlan,
    PlanCounts,
    ResolutionAction,
    TicketAction,
    TicketPlan,
    count_plans,
)
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.repositories.resolutions import ResolutionRepository
from incident_assistant.ingestion.repositories.tickets import TicketRepository
from incident_assistant.ingestion.validation import EntityCounts

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FailedTicket:
    plan: TicketPlan
    issue: ImportIssue


@dataclass(frozen=True)
class ApplyResult:
    applied: tuple[TicketPlan, ...]
    failed: tuple[FailedTicket, ...]
    # Tickets del lote persistidos con cambios propios: los que hay que sincronizar con el índice.
    indexable_ids: tuple[int, ...] = ()

    @property
    def counts(self) -> PlanCounts:
        """Recuentos de los tickets efectivamente persistidos (o sin cambios)."""
        return count_plans(self.applied)

    @property
    def rejected(self) -> EntityCounts:
        """Registros que no se persistieron por error de persistencia de su ticket."""
        return EntityCounts(
            tickets=len(self.failed),
            history=sum(len(item.plan.journal) for item in self.failed),
            resolutions=sum(len(item.plan.resolutions) for item in self.failed),
        )

    @property
    def issues(self) -> tuple[ImportIssue, ...]:
        return tuple(item.issue for item in self.failed)


class ApplyAborted(Exception):
    """Error de conexión con la base de datos: la ejecución se detiene (fatal)."""

    def __init__(self, partial: ApplyResult) -> None:
        super().__init__("database_error")
        self.partial = partial


class ImportApplier:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        tickets: TicketRepository,
        journal: JournalRepository,
        resolutions: ResolutionRepository,
        index: EmbeddingService | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tickets = tickets
        self._journal = journal
        self._resolutions = resolutions
        self._index = index

    def apply(self, plan: ImportPlan, job_id: uuid.UUID) -> ApplyResult:
        applied: list[TicketPlan] = []
        failed: list[FailedTicket] = []
        indexable: list[int] = []
        for ticket_plan in plan.tickets:
            if ticket_plan.action is TicketAction.UNCHANGED:
                applied.append(ticket_plan)
                continue
            try:
                with self._session_factory.begin() as session:
                    ticket_id = self._apply_ticket(session, ticket_plan, job_id)
            except OperationalError, InterfaceError:
                raise ApplyAborted(
                    ApplyResult(tuple(applied), tuple(failed), tuple(indexable))
                ) from None
            except SQLAlchemyError as error:
                failed.append(FailedTicket(ticket_plan, _persistence_issue(ticket_plan)))
                logger.warning(
                    "ticket_persistence_failed",
                    extra={
                        "job_id": str(job_id),
                        "source_key": str(ticket_plan.key),
                        "code": "persistence_error",
                        "entity": "ticket",
                        "status": type(error).__name__,
                    },
                )
            else:
                applied.append(ticket_plan)
                if ticket_plan.ticket is not None:
                    indexable.append(ticket_id)
        return ApplyResult(tuple(applied), tuple(failed), tuple(indexable))

    def _apply_ticket(self, session: Session, plan: TicketPlan, job_id: uuid.UUID) -> int:
        if plan.ticket is not None and plan.write_ticket_row:
            ticket_id = self._tickets.write(session, plan, job_id)
            if self._index is not None:
                self._index.stage_ticket(
                    session,
                    ticket_id=ticket_id,
                    description=plan.ticket.description,
                    summary=plan.ticket.summary,
                    eligible=bool(plan.is_search_eligible),
                )
        else:
            assert plan.stored_id is not None
            ticket_id = plan.stored_id
            if plan.protection_changed:
                self._tickets.update_protection(session, plan, job_id)
            elif plan.has_child_changes:
                self._tickets.touch(session, ticket_id, job_id)
        for entry in plan.journal:
            if entry.action is ChildAction.ADD:
                self._journal.insert(session, ticket_id, entry.entry, job_id)
            elif entry.action is ChildAction.UPDATE:
                assert entry.stored_id is not None
                self._journal.update(session, entry.stored_id, entry.entry, job_id)
        for item in plan.resolutions:
            if item.action is ResolutionAction.CREATE:
                self._resolutions.create(
                    session, ticket_id, plan.key.source_system, item.resolution, job_id
                )
            elif item.action is ResolutionAction.NEW_VERSION:
                assert item.stored_id is not None
                self._resolutions.add_version(
                    session, item.stored_id, item.version_no, item.resolution, job_id
                )
        return ticket_id


def _persistence_issue(plan: TicketPlan) -> ImportIssue:
    ticket = plan.ticket
    return error_issue(
        "persistence_error",
        Entity.TICKET,
        file_role=ticket.file_role if ticket else None,
        position=ticket.position if ticket else None,
        source_key=str(plan.key),
    )
