"""Servicios de lectura sustituidos para las pruebas unitarias de las herramientas (T018, T019).

Solo para pruebas unitarias: registran las llamadas y el presupuesto recibido, y permiten inyectar
fallos y contenidos de tamaño arbitrario. No sustituyen a los servicios reales en integración.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from incident_assistant.db.session import StatementBudget
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.retrieval.models import SearchRequest, SearchResponse, SimilarTicket
from incident_assistant.tickets.catalog import Catalog, CatalogEntry
from incident_assistant.tickets.views import (
    HistoricalLabels,
    HistoricalTicket,
    HistoryEntry,
    HistoryPage,
    TicketSnapshot,
)

OPENED = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)


@dataclass
class FakeTickets:
    calls: list[tuple[str, Any]] = field(default_factory=list)
    budgets: list[StatementBudget | None] = field(default_factory=list)
    missing: bool = False
    error: Exception | None = None
    description: str = "No conecta"
    history_contents: list[str] = field(default_factory=lambda: ["Reiniciado el cliente"])

    def _enter(self, call: tuple[str, Any], budget: StatementBudget | None) -> None:
        self.calls.append(call)
        self.budgets.append(budget)
        if self.error is not None:
            raise self.error

    def get_snapshot(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> TicketSnapshot:
        self._enter(("snapshot", ticket_id), statement_budget)
        if self.missing:
            raise TicketNotFound(ticket_id)
        return TicketSnapshot(
            id=ticket_id,
            source_key=f"demo:INC{ticket_id}",
            short_description="VPN",
            description=self.description,
            summary=None,
            status="new",
            opened_at=OPENED,
        )

    def get_historical_ticket(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoricalTicket:
        self._enter(("historical", ticket_id), statement_budget)
        return HistoricalTicket(
            id=ticket_id,
            source_key=f"demo:INC{ticket_id}",
            short_description="Antecedente",
            description=self.description,
            summary=None,
            status="closed",
            category="Red",
            priority="2 - High",
            assignment_group="Network Support",
            opened_at=OPENED,
            resolved_at=None,
        )

    def get_history(
        self, ticket_id: int, limit: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoryPage:
        self._enter(("history", (ticket_id, limit)), statement_budget)
        entries = [
            HistoryEntry("comment", "Persona Real", OPENED, content)
            for content in self.history_contents[:limit]
        ]
        return HistoryPage(entries=entries, total=len(self.history_contents))

    def get_historical_labels(
        self, ticket_ids: list[int], *, statement_budget: StatementBudget | None = None
    ) -> dict[int, HistoricalLabels]:
        self._enter(("labels", tuple(ticket_ids)), statement_budget)
        return {
            ticket_id: HistoricalLabels(
                ticket_id=ticket_id,
                status="closed",
                category="Red",
                priority=None,
                assignment_group="Network Support",
            )
            for ticket_id in ticket_ids
        }


@dataclass
class FakeCatalog:
    budgets: list[StatementBudget | None] = field(default_factory=list)
    categories: list[CatalogEntry] = field(default_factory=lambda: [CatalogEntry("Red", 2)])
    priorities: list[CatalogEntry] = field(default_factory=list)
    teams: list[CatalogEntry] = field(default_factory=lambda: [CatalogEntry("Network Support", 1)])
    error: Exception | None = None

    def current(self, *, statement_budget: StatementBudget | None = None) -> Catalog:
        self.budgets.append(statement_budget)
        if self.error is not None:
            raise self.error
        return Catalog(
            categories=self.categories,
            priorities=self.priorities,
            teams=self.teams,
            sha256="a" * 64,
        )


@dataclass
class FakeRetrieval:
    results: list[SimilarTicket] = field(default_factory=list)
    error: Exception | None = None
    requests: list[SearchRequest] = field(default_factory=list)
    budgets: list[StatementBudget | None] = field(default_factory=list)

    def search(
        self, request: SearchRequest, *, statement_budget: StatementBudget | None = None
    ) -> SearchResponse:
        self.requests.append(request)
        self.budgets.append(statement_budget)
        if self.error is not None:
            raise self.error
        return SearchResponse(
            status="results" if self.results else "no_results",
            results=self.results,
            embedding_model="fake",
            query_ticket_id=request.ticket_id,
            top_k=request.top_k or 0,
            min_similarity=None,
        )


def similar(ticket_id: int, similarity: float = 0.9, excerpt: str | None = None) -> SimilarTicket:
    return SimilarTicket(
        ticket_id=ticket_id,
        source_key=f"demo:INC{ticket_id}",
        similarity=similarity,
        matched_unit_type="description",
        chunk_no=0,
        excerpt=excerpt if excerpt is not None else f"extracto {ticket_id}",
    )
