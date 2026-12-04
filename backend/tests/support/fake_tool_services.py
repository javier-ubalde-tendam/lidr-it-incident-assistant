"""Servicios de lectura sustituidos para las pruebas unitarias de las herramientas (T018, T019).

Solo para pruebas unitarias: registran las llamadas y el presupuesto recibido, y permiten inyectar
fallos y contenidos de tamaño arbitrario. No sustituyen a los servicios reales en integración.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from incident_assistant.db.session import StatementBudget
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.resolutions.views import (
    Provenance,
    ResolutionLookup,
    ResolutionVersionView,
    ResolutionView,
    ValidationStatus,
)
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
    short_description: str = "VPN"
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
            short_description=self.short_description,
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


def resolution_view(
    resolution_id: int,
    *,
    version_id: int | None = None,
    version_no: int = 1,
    provenance: Provenance = "imported",
    validation_status: ValidationStatus = "not_validated_by_technician",
    source_validation_status: str | None = None,
    solution_text: str = "Reiniciar el servicio de VPN y volver a conectar.",
    diagnosis: str | None = None,
    steps_text: str | None = None,
    notes: str | None = None,
) -> ResolutionView:
    confirmed = provenance == "technician_confirmed"
    return ResolutionView(
        resolution_id=resolution_id,
        provenance=provenance,
        validation_status=validation_status,
        solution_text=solution_text,
        diagnosis=diagnosis,
        notes=notes,
        version_no=version_no,
        source_system=None if confirmed else "demo",
        external_id=None if confirmed else f"RES-{resolution_id}",
        source_ordinal=None,
        source_validation_status=source_validation_status,
        resolved_at_source=None,
        resolved_by_source=None,
        ingestion_job_id=None,
        confirmed_by_user_id=1 if confirmed else None,
        confirmed_at=OPENED if confirmed else None,
        version_id=version_id if version_id is not None else resolution_id * 10 + version_no,
        steps_text=steps_text,
    )


def confirmed_resolution(resolution_id: int, **fields: Any) -> ResolutionView:
    return resolution_view(
        resolution_id,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        **fields,
    )


def synthetic_resolution(resolution_id: int, **fields: Any) -> ResolutionView:
    """Importada con la etiqueta de origen de las resoluciones generadas con IA sin revisar."""
    return resolution_view(resolution_id, source_validation_status="synthetic_unreviewed", **fields)


@dataclass
class FakeResolutions:
    """`ResolutionService` sustituido: resoluciones vigentes por ticket y versiones históricas."""

    by_ticket: dict[int, list[ResolutionView]] = field(default_factory=dict)
    history: list[ResolutionVersionView] = field(default_factory=list)
    unknown_tickets: set[int] = field(default_factory=set)
    error: Exception | None = None
    calls: list[int] = field(default_factory=list)
    budgets: list[StatementBudget | None] = field(default_factory=list)

    def get_ticket_resolutions(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> ResolutionLookup:
        self.calls.append(ticket_id)
        self.budgets.append(statement_budget)
        if self.error is not None:
            raise self.error
        if ticket_id in self.unknown_tickets:
            return ResolutionLookup("ticket_not_found", None, None, [])
        views = self.by_ticket.get(ticket_id, [])
        status = "found" if views else "no_resolutions"
        return ResolutionLookup(status, ticket_id, f"demo:INC{ticket_id}", list(views))

    def get_resolution_version(
        self,
        resolution_id: int,
        version_no: int,
        *,
        statement_budget: StatementBudget | None = None,
    ) -> ResolutionVersionView | None:
        if self.error is not None:
            raise self.error
        for version in self.history:
            if (version.resolution_id, version.version_no) == (resolution_id, version_no):
                return version
        for views in self.by_ticket.values():
            for view in views:
                if (view.resolution_id, view.version_no) == (resolution_id, version_no):
                    return _version_of(view)
        return None


def _version_of(view: ResolutionView) -> ResolutionVersionView:
    return ResolutionVersionView(
        resolution_id=view.resolution_id,
        version_no=view.version_no,
        is_current=True,
        solution_text=view.solution_text,
        diagnosis=view.diagnosis,
        notes=view.notes,
        source_validation_status=view.source_validation_status,
        resolved_at_source=None,
        resolved_by_source=None,
        created_at=OPENED,
        created_by_job_id=None,
        superseded_at=None,
        superseded_by_job_id=None,
        version_id=view.version_id,
        steps_text=view.steps_text,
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
