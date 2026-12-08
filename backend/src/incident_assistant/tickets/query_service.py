"""`TicketQueryService`: listado, filtros, paginación y detalle deterministas (FR-005–FR-007).

Solo lectura y sin proveedores de IA. Los filtros de catálogo comparan `btrim(columna)` con el valor
recibido, la misma normalización que `CatalogService` (R-12, D-06). El filtro `has_analysis` nunca
se ignora: `true` devuelve los tickets con al menos un análisis y `false` el resto, combinados con
los demás filtros (T028).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session, sessionmaker

from incident_assistant.approvals.views import latest_decision_for_ticket
from incident_assistant.db.models import Analysis
from incident_assistant.db.models.tickets import Ticket, TicketJournalEntry
from incident_assistant.db.models.users import User
from incident_assistant.db.session import StatementBudget, apply_statement_budget
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.resolutions.service import ResolutionService
from incident_assistant.resolutions.views import ResolutionView
from incident_assistant.tickets.versions import changed_parts
from incident_assistant.tickets.views import (
    HistoricalLabels,
    HistoricalTicket,
    HistoryEntry,
    HistoryPage,
    LatestAnalysis,
    ResolutionSummary,
    TicketDetail,
    TicketListItem,
    TicketPage,
    TicketRecord,
    TicketSnapshot,
    UserRef,
)

HISTORY_LIMIT = 50
QUERY_MAX_LENGTH = 200
PAGE_SIZE_MAX = 100
DEFAULT_PAGE_SIZE = 25
_LIKE_ESCAPE = "\\"


class InvalidTicketQuery(ValueError):
    """Parámetros de consulta fuera de rango."""


@dataclass(frozen=True)
class TicketFilters:
    q: str | None = None
    status: str | None = None
    priority: str | None = None
    category: str | None = None
    team: str | None = None
    has_analysis: bool | None = None


def _escape_like(term: str) -> str:
    for special in (_LIKE_ESCAPE, "%", "_"):
        term = term.replace(special, f"{_LIKE_ESCAPE}{special}")
    return term


def _normalized(column: InstrumentedAttribute[str | None]) -> ColumnElement[str | None]:
    """Etiqueta con la normalización del catálogo (R-12): `btrim`, y vacío ⇒ `NULL`."""
    return func.nullif(func.btrim(column), "")


def _conditions(filters: TicketFilters) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    term = (filters.q or "").strip()
    if term:
        pattern = f"%{_escape_like(term)}%"
        conditions.append(
            or_(
                Ticket.external_id.ilike(pattern, escape=_LIKE_ESCAPE),
                Ticket.short_description.ilike(pattern, escape=_LIKE_ESCAPE),
            )
        )
    if filters.status is not None:
        conditions.append(Ticket.status == filters.status)
    catalog_filters = (
        (Ticket.priority, filters.priority),
        (Ticket.category, filters.category),
        (Ticket.assignment_group, filters.team),
    )
    conditions.extend(
        func.btrim(column) == value for column, value in catalog_filters if value is not None
    )
    return conditions


def _source_key(ticket: Ticket) -> str:
    return f"{ticket.source_system}:{ticket.external_id}"


def _list_item(ticket: Ticket, has_analysis: bool) -> TicketListItem:
    return TicketListItem(
        id=ticket.id,
        source_key=_source_key(ticket),
        external_id=ticket.external_id,
        short_description=ticket.short_description,
        status=ticket.status,
        priority=ticket.priority,
        category=ticket.category,
        assignment_group=ticket.assignment_group,
        opened_at=ticket.opened_at,
        has_analysis=has_analysis,
    )


def _record(ticket: Ticket) -> TicketRecord:
    return TicketRecord(
        id=ticket.id,
        source_key=_source_key(ticket),
        external_id=ticket.external_id,
        short_description=ticket.short_description,
        description=ticket.description,
        summary=ticket.summary,
        source_status=ticket.source_status,
        status=ticket.status,
        category=ticket.category,
        priority=ticket.priority,
        assignment_group=ticket.assignment_group,
        opened_at=ticket.opened_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
        is_search_eligible=ticket.is_search_eligible,
        data_protection_applied=ticket.data_protection_applied,
    )


class TicketQueryService:
    def __init__(
        self, session_factory: sessionmaker[Session], resolutions: ResolutionService
    ) -> None:
        self._session_factory = session_factory
        self._resolutions = resolutions

    def list_tickets(
        self, filters: TicketFilters, *, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> TicketPage:
        if page < 1 or not 1 <= page_size <= PAGE_SIZE_MAX:
            raise InvalidTicketQuery("Paginación fuera de rango.")
        if filters.q is not None and len(filters.q) > QUERY_MAX_LENGTH:
            raise InvalidTicketQuery("El texto de búsqueda es demasiado largo.")
        conditions = _conditions(filters)
        analyzed = exists().where(Analysis.ticket_id == Ticket.id)
        if filters.has_analysis is not None:
            conditions.append(analyzed if filters.has_analysis else ~analyzed)
        statement = (
            select(Ticket, analyzed.label("has_analysis"))
            .where(*conditions)
            .order_by(Ticket.opened_at.desc().nulls_last(), Ticket.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        with self._session_factory() as session:
            total = session.execute(select(func.count()).select_from(Ticket).where(*conditions))
            items = [_list_item(ticket, bool(flag)) for ticket, flag in session.execute(statement)]
            return TicketPage(items, page, page_size, int(total.scalar_one()))

    def get_detail(self, ticket_id: int) -> TicketDetail:
        with self._session_factory() as session:
            ticket = session.get(Ticket, ticket_id)
            if ticket is None:
                raise TicketNotFound(ticket_id)
            record = _record(ticket)
            entries = self._recent_history(session, ticket_id)
            latest = self._latest_analysis(session, ticket_id)
            decision = latest_decision_for_ticket(session, ticket_id)
        lookup = self._resolutions.get_ticket_resolutions(ticket_id)
        return TicketDetail(
            ticket=record,
            history=entries[:HISTORY_LIMIT],
            history_truncated=len(entries) > HISTORY_LIMIT,
            resolutions=self._summaries(lookup.resolutions),
            latest_analysis=latest,
            latest_decision=decision,
        )

    @staticmethod
    def _latest_analysis(session: Session, ticket_id: int) -> LatestAnalysis | None:
        analysis = session.execute(
            select(Analysis)
            .where(Analysis.ticket_id == ticket_id)
            .order_by(Analysis.requested_at.desc(), Analysis.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if analysis is None:
            return None
        parts = changed_parts(
            session, ticket_id, analysis.ticket_fingerprint, analysis.history_fingerprint
        )
        return LatestAnalysis(
            id=analysis.id,
            status=analysis.status,
            requested_at=analysis.requested_at,
            triage_status=analysis.triage_status,
            investigation_status=analysis.investigation_status,
            evidence_situation=analysis.evidence_situation,
            ticket_changed_since_analysis=bool(parts),
            changed_parts=parts,
        )

    @staticmethod
    def _recent_history(session: Session, ticket_id: int) -> list[HistoryEntry]:
        statement = (
            select(TicketJournalEntry)
            .where(TicketJournalEntry.ticket_id == ticket_id)
            .order_by(TicketJournalEntry.entry_at.desc(), TicketJournalEntry.id.desc())
            .limit(HISTORY_LIMIT + 1)
        )
        return [
            HistoryEntry(row.entry_type, row.author, row.entry_at, row.content)
            for row in session.execute(statement).scalars()
        ]

    # --- Lecturas para agentes (T018): acotadas por presupuesto y sin etiquetas del analizado ----

    def get_snapshot(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> TicketSnapshot:
        """Ticket analizado sin categoría, prioridad ni equipo (D-12): no se leen ni se exponen."""
        statement = select(
            Ticket.source_system,
            Ticket.external_id,
            Ticket.short_description,
            Ticket.description,
            Ticket.summary,
            Ticket.status,
            Ticket.opened_at,
        ).where(Ticket.id == ticket_id)
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            row = session.execute(statement).one_or_none()
        if row is None:
            raise TicketNotFound(ticket_id)
        return TicketSnapshot(
            id=ticket_id,
            source_key=f"{row.source_system}:{row.external_id}",
            short_description=row.short_description,
            description=row.description,
            summary=row.summary,
            status=row.status,
            opened_at=row.opened_at,
        )

    def get_historical_ticket(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoricalTicket:
        """Ticket antecedente con su asignación histórica normalizada (`btrim`, R-12)."""
        statement = select(
            Ticket.source_system,
            Ticket.external_id,
            Ticket.short_description,
            Ticket.description,
            Ticket.summary,
            Ticket.status,
            _normalized(Ticket.category).label("category"),
            _normalized(Ticket.priority).label("priority"),
            _normalized(Ticket.assignment_group).label("assignment_group"),
            Ticket.opened_at,
            Ticket.resolved_at,
        ).where(Ticket.id == ticket_id)
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            row = session.execute(statement).one_or_none()
        if row is None:
            raise TicketNotFound(ticket_id)
        return HistoricalTicket(
            id=ticket_id,
            source_key=f"{row.source_system}:{row.external_id}",
            short_description=row.short_description,
            description=row.description,
            summary=row.summary,
            status=row.status,
            category=row.category,
            priority=row.priority,
            assignment_group=row.assignment_group,
            opened_at=row.opened_at,
            resolved_at=row.resolved_at,
        )

    def get_historical_labels(
        self, ticket_ids: Sequence[int], *, statement_budget: StatementBudget | None = None
    ) -> dict[int, HistoricalLabels]:
        """Asignación histórica de antecedentes; los IDs inexistentes no figuran en el resultado."""
        if not ticket_ids:
            return {}
        statement = select(
            Ticket.id,
            Ticket.status,
            _normalized(Ticket.category).label("category"),
            _normalized(Ticket.priority).label("priority"),
            _normalized(Ticket.assignment_group).label("assignment_group"),
        ).where(Ticket.id.in_(ticket_ids))
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            return {
                row.id: HistoricalLabels(
                    ticket_id=row.id,
                    status=row.status,
                    category=row.category,
                    priority=row.priority,
                    assignment_group=row.assignment_group,
                )
                for row in session.execute(statement)
            }

    def get_history(
        self, ticket_id: int, limit: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoryPage:
        """Las `limit` entradas más recientes del historial y el total existente."""
        if not 1 <= limit <= HISTORY_LIMIT:
            raise InvalidTicketQuery("Límite de historial fuera de rango.")
        entries = (
            select(TicketJournalEntry)
            .where(TicketJournalEntry.ticket_id == ticket_id)
            .order_by(TicketJournalEntry.entry_at.desc(), TicketJournalEntry.id.desc())
            .limit(limit)
        )
        total = (
            select(func.count())
            .select_from(TicketJournalEntry)
            .where(TicketJournalEntry.ticket_id == ticket_id)
        )
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            if session.execute(select(Ticket.id).where(Ticket.id == ticket_id)).first() is None:
                raise TicketNotFound(ticket_id)
            return HistoryPage(
                entries=[
                    HistoryEntry(row.entry_type, row.author, row.entry_at, row.content)
                    for row in session.execute(entries).scalars()
                ],
                total=int(session.execute(total).scalar_one()),
            )

    def _summaries(self, views: list[ResolutionView]) -> list[ResolutionSummary]:
        author_ids = {v.confirmed_by_user_id for v in views if v.confirmed_by_user_id is not None}
        authors = self._authors(author_ids)
        return [
            ResolutionSummary(
                resolution_id=view.resolution_id,
                provenance=view.provenance,
                validation_status=view.validation_status,
                version_no=view.version_no,
                solution_text=view.solution_text,
                diagnosis=view.diagnosis,
                steps_text=view.steps_text,
                references_text=view.references_text,
                confirmed_by=authors.get(view.confirmed_by_user_id)
                if view.confirmed_by_user_id is not None
                else None,
                confirmed_at=view.confirmed_at,
            )
            for view in views
        ]

    def _authors(self, user_ids: set[int]) -> dict[int, UserRef]:
        if not user_ids:
            return {}
        statement = select(User.id, User.display_name).where(User.id.in_(user_ids))
        with self._session_factory() as session:
            return {row.id: UserRef(row.id, row.display_name) for row in session.execute(statement)}
