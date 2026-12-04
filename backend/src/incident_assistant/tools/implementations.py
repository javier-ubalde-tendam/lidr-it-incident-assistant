"""Implementación de las herramientas de lectura de los agentes (agents-and-tools.md §3; T018-T024).

Solo lectura: delegan en `TicketQueryService`, `CatalogService`, `ResolutionService` y un
`RetrievalService` dedicado (con el proveedor de embeddings de agentes) y nunca escriben. La
protección de datos, el truncado, la autorización y la traza son responsabilidad del
`ToolExecutor` (T019); aquí se construye el resultado funcional y se distinguen sus tres
situaciones de búsqueda:

- ejecutada con resultados (`results`) o sin ellos (`no_results`);
- **no disponible o fallida** (`ToolFailure` con `search_unavailable`): un proveedor desactivado o
  un error de embeddings nunca se convierte en «sin resultados».
"""

import hashlib
from dataclasses import dataclass
from typing import Literal, Protocol

from incident_assistant.db.session import StatementBudget
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.base import EmbeddingProviderError
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.protection.protector import DataProtector
from incident_assistant.resolutions.views import ResolutionLookup, ResolutionView
from incident_assistant.retrieval.models import (
    InvalidSearchRequest,
    SearchRequest,
    SearchResponse,
    SimilarTicket,
)
from incident_assistant.tickets.catalog import Catalog, CatalogEntry, without_sensitive_values
from incident_assistant.tickets.views import (
    HistoricalLabels,
    HistoricalTicket,
    HistoryPage,
    TicketSnapshot,
)
from incident_assistant.tools.contracts import (
    AnalyzedTicketData,
    CatalogValueData,
    GetAnalyzedTicketResult,
    GetCatalogArgs,
    GetCatalogResult,
    GetPrecedentTicketResult,
    GetTicketArgs,
    GetTicketHistoryArgs,
    GetTicketHistoryResult,
    GetTicketResolutionsArgs,
    GetTicketResolutionsResult,
    HistoryEntryData,
    PrecedentTicketData,
    ResolutionData,
    SearchSimilarTicketsArgs,
    SearchSimilarTicketsResult,
    SimilarTicketData,
    ToolArguments,
    ToolResult,
)

SearchKey = tuple[str, str | int, int]


class ToolFailure(Exception):
    """Fallo de una herramienta con código de catálogo fijo; nunca incluye mensajes de origen."""

    def __init__(
        self, code: str, result_status: str | None = None, *, embedding_requests: int = 0
    ) -> None:
        super().__init__(code)
        self.code = code
        self.result_status = result_status
        self.embedding_requests = embedding_requests


class SearchCache(Protocol):
    """Caché de búsquedas del análisis (la proporciona el `EvidenceRegistry`)."""

    def get(self, key: SearchKey) -> list[SimilarTicketData] | None: ...

    def put(self, key: SearchKey, results: list[SimilarTicketData]) -> None: ...


class TicketReader(Protocol):
    def get_snapshot(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> TicketSnapshot: ...

    def get_historical_ticket(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoricalTicket: ...

    def get_history(
        self, ticket_id: int, limit: int, *, statement_budget: StatementBudget | None = None
    ) -> HistoryPage: ...

    def get_historical_labels(
        self, ticket_ids: list[int], *, statement_budget: StatementBudget | None = None
    ) -> dict[int, HistoricalLabels]: ...


class CatalogReader(Protocol):
    def current(self, *, statement_budget: StatementBudget | None = None) -> Catalog: ...


class ResolutionReader(Protocol):
    def get_ticket_resolutions(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> ResolutionLookup: ...


class SimilarTicketSearch(Protocol):
    def search(
        self, request: SearchRequest, *, statement_budget: StatementBudget | None = None
    ) -> SearchResponse: ...


@dataclass(frozen=True)
class ToolContext:
    agent: str
    analyzed_ticket_id: int
    statement_budget: StatementBudget | None = None
    cache: SearchCache | None = None


@dataclass(frozen=True)
class RetrievedResolution:
    """Versión vigente recuperada, con su identificador interno (`analysis_sources`)."""

    ticket_id: int
    version_id: int
    data: ResolutionData


@dataclass(frozen=True)
class ToolOutput:
    result: ToolResult
    result_status: str
    result_count: int | None
    embedding_requests: int = 0
    cache_hit: bool = False
    # Antecedentes recuperados (antes de protección y truncado): el executor decide cuáles se
    # entregan al modelo y solo esos pueden citarse.
    retrieved: tuple[SimilarTicketData, ...] = ()
    retrieved_resolutions: tuple[RetrievedResolution, ...] = ()


def _expect[Arguments: ToolArguments](
    arguments: ToolArguments, expected: type[Arguments]
) -> Arguments:
    if not isinstance(arguments, expected):
        raise TypeError("Argumentos incompatibles con la herramienta.")
    return arguments


class ToolImplementations:
    def __init__(
        self,
        *,
        tickets: TicketReader,
        catalog: CatalogReader,
        retrieval: SimilarTicketSearch,
        protector: DataProtector,
        default_top_k: int,
        resolutions: ResolutionReader | None = None,
    ) -> None:
        self._tickets = tickets
        self._catalog = catalog
        self._retrieval = retrieval
        self._resolutions = resolutions
        self._protector = protector
        self._default_top_k = default_top_k

    def run(self, name: str, arguments: ToolArguments, context: ToolContext) -> ToolOutput:
        """Raises `ToolFailure` (fallo codificado) o los errores de base de datos del servicio."""
        match name:
            case "get_ticket":
                return self._get_ticket(_expect(arguments, GetTicketArgs), context)
            case "get_ticket_history":
                return self._get_history(_expect(arguments, GetTicketHistoryArgs), context)
            case "get_catalog":
                _expect(arguments, GetCatalogArgs)
                return self._get_catalog(context)
            case "search_similar_tickets":
                return self._search(_expect(arguments, SearchSimilarTicketsArgs), context)
            case "get_ticket_resolutions":
                return self._get_resolutions(_expect(arguments, GetTicketResolutionsArgs), context)
        raise ValueError(f"Herramienta no implementada: {name}")

    # --- get_ticket_resolutions -----------------------------------------------------------------

    def _get_resolutions(
        self, arguments: GetTicketResolutionsArgs, context: ToolContext
    ) -> ToolOutput:
        """Resoluciones vigentes por ID (SQL, nunca búsqueda vectorial) con su procedencia.

        `no_resolutions` es un resultado ejecutado; un fallo de la consulta se propaga como error
        codificado y nunca se convierte en «sin resoluciones».
        """
        if self._resolutions is None:
            raise ToolFailure("tool_not_available")
        try:
            lookup = self._resolutions.get_ticket_resolutions(
                arguments.ticket_id, statement_budget=context.statement_budget
            )
        except TicketNotFound:
            raise ToolFailure("ticket_not_found", "not_found") from None
        if lookup.status == "ticket_not_found":
            raise ToolFailure("ticket_not_found", "not_found")
        retrieved = tuple(_retrieved_resolution(arguments.ticket_id, v) for v in lookup.resolutions)
        status: Literal["found", "no_resolutions"] = "found" if retrieved else "no_resolutions"
        result = GetTicketResolutionsResult(status=status, resolutions=[r.data for r in retrieved])
        return ToolOutput(result, status, len(retrieved), retrieved_resolutions=retrieved)

    # --- get_ticket / get_ticket_history / get_catalog -------------------------------------------

    def _get_ticket(self, arguments: GetTicketArgs, context: ToolContext) -> ToolOutput:
        budget = context.statement_budget
        try:
            if arguments.ticket_id == context.analyzed_ticket_id:
                snapshot = self._tickets.get_snapshot(arguments.ticket_id, statement_budget=budget)
                analyzed = AnalyzedTicketData(
                    ticket_id=snapshot.id,
                    source_key=snapshot.source_key,
                    short_description=snapshot.short_description,
                    description=snapshot.description,
                    summary=snapshot.summary,
                    status=snapshot.status,
                    opened_at=snapshot.opened_at,
                )
                return ToolOutput(
                    GetAnalyzedTicketResult(status="found", ticket=analyzed), "found", 1
                )
            historical = self._tickets.get_historical_ticket(
                arguments.ticket_id, statement_budget=budget
            )
        except TicketNotFound:
            raise ToolFailure("ticket_not_found", "not_found") from None
        precedent = PrecedentTicketData(
            ticket_id=historical.id,
            source_key=historical.source_key,
            short_description=historical.short_description,
            description=historical.description,
            summary=historical.summary,
            status=historical.status,
            opened_at=historical.opened_at,
            category=historical.category,
            priority=historical.priority,
            assignment_group=historical.assignment_group,
            resolved_at=historical.resolved_at,
        )
        return ToolOutput(GetPrecedentTicketResult(status="found", ticket=precedent), "found", 1)

    def _get_history(self, arguments: GetTicketHistoryArgs, context: ToolContext) -> ToolOutput:
        try:
            page = self._tickets.get_history(
                arguments.ticket_id, arguments.limit, statement_budget=context.statement_budget
            )
        except TicketNotFound:
            raise ToolFailure("ticket_not_found", "not_found") from None
        entries = [
            HistoryEntryData(entry_type=e.entry_type, entry_at=e.entry_at, content=e.content)
            for e in page.entries
        ]
        result = GetTicketHistoryResult(status="found", entries=entries, total=page.total)
        return ToolOutput(result, "found", len(entries))

    def _get_catalog(self, context: ToolContext) -> ToolOutput:
        catalog = without_sensitive_values(
            self._catalog.current(statement_budget=context.statement_budget), self._protector
        )
        result = GetCatalogResult(
            categories=_values(catalog.categories),
            priorities=_values(catalog.priorities),
            teams=_values(catalog.teams),
        )
        count = len(result.categories) + len(result.priorities) + len(result.teams)
        return ToolOutput(result, "found", count)

    # --- search_similar_tickets -----------------------------------------------------------------

    def _search(self, arguments: SearchSimilarTicketsArgs, context: ToolContext) -> ToolOutput:
        top_k = arguments.top_k if arguments.top_k is not None else self._default_top_k
        key = self._search_key(arguments, context, top_k)
        cached = context.cache.get(key) if context.cache is not None else None
        if cached is not None:
            return _search_output(cached, embedding_requests=0, cache_hit=True)
        retrieved = self._retrieve(arguments, context, top_k)
        if context.cache is not None:
            context.cache.put(key, retrieved)
        return _search_output(retrieved, embedding_requests=1, cache_hit=False)

    def _search_key(
        self, arguments: SearchSimilarTicketsArgs, context: ToolContext, top_k: int
    ) -> SearchKey:
        """Parámetros normalizados: ticket analizado o hash del texto ya protegido, y `top_k`."""
        if arguments.query_source == "analyzed_ticket":
            return ("analyzed_ticket", context.analyzed_ticket_id, top_k)
        assert arguments.query_text is not None
        protected = self._protector.anonymize_for_external(arguments.query_text).text.strip()
        return ("text", hashlib.sha256(protected.encode("utf-8")).hexdigest(), top_k)

    def _retrieve(
        self, arguments: SearchSimilarTicketsArgs, context: ToolContext, top_k: int
    ) -> list[SimilarTicketData]:
        analyzed = context.analyzed_ticket_id
        if arguments.query_source == "analyzed_ticket":
            request = SearchRequest(ticket_id=analyzed, top_k=top_k)
        else:
            # `RetrievalService` solo excluye el ticket analizado en búsquedas por ticket: con
            # texto se pide uno más y se excluye aquí.
            request = SearchRequest(text=arguments.query_text, top_k=top_k + 1)
        try:
            response = self._retrieval.search(request, statement_budget=context.statement_budget)
        except InvalidSearchRequest:
            raise ToolFailure("invalid_arguments") from None
        except TicketNotFound:
            raise ToolFailure("ticket_not_found", "not_found") from None
        except EmbeddingProviderNotConfigured:
            raise ToolFailure("search_unavailable", "unavailable") from None
        except EmbeddingProviderError:
            raise ToolFailure("search_unavailable", "unavailable", embedding_requests=1) from None
        found = [r for r in response.results if r.ticket_id != analyzed][:top_k]
        return self._enrich(found, context)

    def _enrich(self, found: list[SimilarTicket], context: ToolContext) -> list[SimilarTicketData]:
        if not found:
            return []
        labels = self._tickets.get_historical_labels(
            [r.ticket_id for r in found], statement_budget=context.statement_budget
        )
        enriched: list[SimilarTicketData] = []
        for result in found:
            historical = labels.get(result.ticket_id)
            if historical is None:  # el ticket desapareció tras la búsqueda: no puede citarse
                continue
            enriched.append(
                SimilarTicketData(
                    ticket_id=result.ticket_id,
                    source_key=result.source_key,
                    similarity=result.similarity,
                    matched_unit_type=result.matched_unit_type,
                    excerpt=result.excerpt,
                    historical_category=historical.category,
                    historical_priority=historical.priority,
                    historical_team=historical.assignment_group,
                    status=historical.status,
                )
            )
        return enriched


def _values(entries: list[CatalogEntry]) -> list[CatalogValueData]:
    return [CatalogValueData(value=e.value, ticket_count=e.ticket_count) for e in entries]


def _retrieved_resolution(ticket_id: int, view: ResolutionView) -> RetrievedResolution:
    if view.version_id is None:
        raise ValueError("La resolución recuperada no identifica su versión.")
    data = ResolutionData(
        resolution_id=view.resolution_id,
        version_no=view.version_no,
        provenance=view.provenance,
        validation_status=view.validation_status,
        source_validation_status=view.source_validation_status,
        solution_text=view.solution_text,
        diagnosis=view.diagnosis,
        steps_text=view.steps_text,
        notes=view.notes,
    )
    return RetrievedResolution(ticket_id=ticket_id, version_id=view.version_id, data=data)


def _search_output(
    retrieved: list[SimilarTicketData], *, embedding_requests: int, cache_hit: bool
) -> ToolOutput:
    status: Literal["results", "no_results"] = "results" if retrieved else "no_results"
    return ToolOutput(
        result=SearchSimilarTicketsResult(status=status, results=list(retrieved)),
        result_status=status,
        result_count=len(retrieved),
        embedding_requests=embedding_requests,
        cache_hit=cache_hit,
        retrieved=tuple(retrieved),
    )
