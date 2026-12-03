"""Ejecución de las herramientas de lectura con servicios sustituidos (T018; R-04, R-07, R-12).

Pruebas unitarias: los servicios reutilizados se sustituyen por dobles que registran sus llamadas.
La integración con PostgreSQL real está en `tests/integration/test_tools_real_services.py`.
"""

from dataclasses import dataclass, field
from typing import Any

import pytest

from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.protection.protector import DataProtector
from incident_assistant.retrieval.models import InvalidSearchRequest, SearchRequest
from incident_assistant.tickets.catalog import CatalogEntry
from incident_assistant.tools.contracts import (
    GetAnalyzedTicketResult,
    GetCatalogArgs,
    GetCatalogResult,
    GetPrecedentTicketResult,
    GetTicketArgs,
    GetTicketHistoryArgs,
    GetTicketHistoryResult,
    SearchSimilarTicketsArgs,
    SearchSimilarTicketsResult,
    SimilarTicketData,
)
from incident_assistant.tools.implementations import ToolContext, ToolFailure, ToolImplementations
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRETS
from tests.support.fake_tool_services import FakeCatalog, FakeRetrieval, FakeTickets, similar

pytestmark = pytest.mark.req(
    "002:FR-013", "002:FR-014", "002:FR-020", "002:R-04", "002:R-07", "002:D-12", "MVP-06"
)

ANALYZED = 100


class DictCache:
    def __init__(self) -> None:
        self.entries: dict[Any, list[SimilarTicketData]] = {}

    def get(self, key: Any) -> list[SimilarTicketData] | None:
        return self.entries.get(key)

    def put(self, key: Any, results: list[SimilarTicketData]) -> None:
        self.entries[key] = results


@dataclass
class Rig:
    tickets: FakeTickets = field(default_factory=FakeTickets)
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    retrieval: FakeRetrieval = field(default_factory=FakeRetrieval)

    def implementations(self) -> ToolImplementations:
        return ToolImplementations(
            tickets=self.tickets,  # type: ignore[arg-type]
            catalog=self.catalog,  # type: ignore[arg-type]
            retrieval=self.retrieval,  # type: ignore[arg-type]
            protector=DataProtector(),
            default_top_k=5,
        )


@pytest.fixture
def rig() -> Rig:
    return Rig()


def budget() -> float:
    return 2.0


def context(cache: DictCache | None = None, *, agent: str = "triage") -> ToolContext:
    return ToolContext(
        agent=agent, analyzed_ticket_id=ANALYZED, statement_budget=budget, cache=cache
    )


# --- get_ticket ----------------------------------------------------------------------------


def test_the_analyzed_ticket_is_read_through_the_label_free_snapshot(rig: Rig) -> None:
    output = rig.implementations().run("get_ticket", GetTicketArgs(ticket_id=ANALYZED), context())

    assert isinstance(output.result, GetAnalyzedTicketResult)
    assert output.result_status == "found"
    assert output.result_count == 1
    assert rig.tickets.calls == [("snapshot", ANALYZED)]
    assert "category" not in output.result.model_dump()["ticket"]


def test_a_delivered_precedent_is_read_with_its_historical_labels(rig: Rig) -> None:
    output = rig.implementations().run("get_ticket", GetTicketArgs(ticket_id=7), context())

    assert isinstance(output.result, GetPrecedentTicketResult)
    assert output.result.ticket.assignment_group == "Network Support"
    assert rig.tickets.calls == [("historical", 7)]


def test_a_missing_ticket_is_a_coded_failure_not_an_empty_result(rig: Rig) -> None:
    rig.tickets.missing = True

    with pytest.raises(ToolFailure) as raised:
        rig.implementations().run("get_ticket", GetTicketArgs(ticket_id=ANALYZED), context())

    assert raised.value.code == "ticket_not_found"
    assert raised.value.result_status == "not_found"


# --- get_ticket_history / get_catalog ---------------------------------------------------------


def test_history_omits_the_author_and_reports_the_total(rig: Rig) -> None:
    rig.tickets.history_contents = ["uno", "dos", "tres"]

    output = rig.implementations().run(
        "get_ticket_history", GetTicketHistoryArgs(ticket_id=ANALYZED, limit=2), context()
    )

    assert isinstance(output.result, GetTicketHistoryResult)
    assert output.result.total == 3
    assert "Persona Real" not in output.result.model_dump_json()
    assert output.result_count == 2
    assert rig.tickets.calls == [("history", (ANALYZED, 2))]


def test_the_catalog_tool_withholds_sensitive_values_instead_of_masking_them(rig: Rig) -> None:
    rig.catalog.teams = [
        CatalogEntry("Network Support", 1),
        CatalogEntry(FICTITIOUS_PII["phone"], 1),
    ]
    rig.catalog.categories = [
        CatalogEntry(FICTITIOUS_SECRETS["api_key"], 1),
        CatalogEntry("Red", 2),
    ]

    output = rig.implementations().run("get_catalog", GetCatalogArgs(), context())

    assert isinstance(output.result, GetCatalogResult)
    assert [e.value for e in output.result.teams] == ["Network Support"]
    assert [e.value for e in output.result.categories] == ["Red"]
    assert output.result_count == 2
    assert "[SECRET" not in output.result.model_dump_json()


def test_the_catalog_lists_values_with_counts_and_an_empty_dimension_is_valid(rig: Rig) -> None:
    output = rig.implementations().run("get_catalog", GetCatalogArgs(), context())

    assert isinstance(output.result, GetCatalogResult)
    assert [(e.value, e.ticket_count) for e in output.result.categories] == [("Red", 2)]
    assert output.result.priorities == []
    assert output.result_status == "found"
    assert output.result_count == 2


# --- search_similar_tickets -----------------------------------------------------------------------


def test_a_text_search_asks_for_one_extra_result_and_excludes_the_analyzed_ticket(
    rig: Rig,
) -> None:
    rig.retrieval.results = [similar(ANALYZED, 0.99), similar(11), similar(12), similar(13)]
    arguments = SearchSimilarTicketsArgs(query_source="text", query_text="vpn caida", top_k=2)

    output = rig.implementations().run("search_similar_tickets", arguments, context())

    assert rig.retrieval.requests == [SearchRequest(text="vpn caida", top_k=3)]
    assert isinstance(output.result, SearchSimilarTicketsResult)
    assert [r.ticket_id for r in output.result.results] == [11, 12]
    assert output.result_status == "results"
    assert output.result_count == 2
    assert [r.ticket_id for r in output.retrieved] == [11, 12]


def test_a_text_search_that_does_not_return_the_analyzed_ticket_is_cut_to_top_k(
    rig: Rig,
) -> None:
    rig.retrieval.results = [similar(11), similar(12), similar(13)]
    arguments = SearchSimilarTicketsArgs(query_source="text", query_text="vpn", top_k=2)

    output = rig.implementations().run("search_similar_tickets", arguments, context())

    assert [r.ticket_id for r in output.retrieved] == [11, 12]


def test_an_analyzed_ticket_search_uses_the_ticket_id_and_the_exact_top_k(rig: Rig) -> None:
    rig.retrieval.results = [similar(11)]
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=4)

    rig.implementations().run("search_similar_tickets", arguments, context())

    assert rig.retrieval.requests == [SearchRequest(ticket_id=ANALYZED, top_k=4)]


def test_the_default_top_k_applies_when_the_agent_does_not_choose_one(rig: Rig) -> None:
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket")

    rig.implementations().run("search_similar_tickets", arguments, context())

    assert rig.retrieval.requests[0].top_k == 5


def test_results_are_enriched_with_the_normalized_historical_assignment(rig: Rig) -> None:
    rig.retrieval.results = [similar(11)]
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3)

    output = rig.implementations().run("search_similar_tickets", arguments, context())

    assert rig.tickets.calls == [("labels", (11,))]
    first = output.retrieved[0]
    assert (first.historical_category, first.historical_priority, first.historical_team) == (
        "Red",
        None,
        "Network Support",
    )
    assert first.status == "closed"
    assert first.excerpt == "extracto 11"


def test_a_search_without_matches_is_executed_with_no_results_and_is_not_enriched(
    rig: Rig,
) -> None:
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3)

    output = rig.implementations().run("search_similar_tickets", arguments, context())

    assert isinstance(output.result, SearchSimilarTicketsResult)
    assert output.result.status == "no_results"
    assert output.result_status == "no_results"
    assert output.result_count == 0
    assert rig.tickets.calls == []


@pytest.mark.parametrize(
    ("error", "embedding_requests"),
    [
        (EmbeddingProviderNotConfigured("sin proveedor"), 0),
        (EmbeddingProviderUnavailable("sin red"), 1),
    ],
)
def test_a_disabled_or_failing_provider_is_unavailable_never_an_empty_search(
    rig: Rig, error: Exception, embedding_requests: int
) -> None:
    rig.retrieval.error = error
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3)

    with pytest.raises(ToolFailure) as raised:
        rig.implementations().run("search_similar_tickets", arguments, context())

    assert raised.value.code == "search_unavailable"
    assert raised.value.result_status == "unavailable"
    assert raised.value.embedding_requests == embedding_requests


def test_an_unusable_query_is_an_argument_error_not_a_search_failure(rig: Rig) -> None:
    rig.retrieval.error = InvalidSearchRequest("vacío")
    arguments = SearchSimilarTicketsArgs(query_source="text", query_text="vpn")

    with pytest.raises(ToolFailure) as raised:
        rig.implementations().run("search_similar_tickets", arguments, context())

    assert raised.value.code == "invalid_arguments"


def test_the_statement_budget_reaches_every_reused_service(rig: Rig) -> None:
    rig.retrieval.results = [similar(11)]
    implementations = rig.implementations()

    implementations.run("get_ticket", GetTicketArgs(ticket_id=ANALYZED), context())
    implementations.run("get_ticket", GetTicketArgs(ticket_id=7), context())
    implementations.run(
        "get_ticket_history", GetTicketHistoryArgs(ticket_id=ANALYZED, limit=3), context()
    )
    implementations.run("get_catalog", GetCatalogArgs(), context())
    implementations.run(
        "search_similar_tickets",
        SearchSimilarTicketsArgs(query_source="analyzed_ticket"),
        context(),
    )

    observed = [*rig.tickets.budgets, *rig.catalog.budgets, *rig.retrieval.budgets]
    assert len(observed) == 6
    assert all(item is budget for item in observed)


# --- Caché de búsquedas (la proporciona el EvidenceRegistry, T019) --------------------------------


def test_an_equivalent_search_reuses_the_cached_results_without_a_new_request(rig: Rig) -> None:
    rig.retrieval.results = [similar(11)]
    cache = DictCache()
    implementations = rig.implementations()
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3)

    first = implementations.run("search_similar_tickets", arguments, context(cache))
    second = implementations.run("search_similar_tickets", arguments, context(cache))

    assert len(rig.retrieval.requests) == 1
    assert (first.cache_hit, first.embedding_requests) == (False, 1)
    assert (second.cache_hit, second.embedding_requests) == (True, 0)
    assert [r.ticket_id for r in second.retrieved] == [11]


def test_the_cache_key_uses_the_protected_text_and_the_effective_top_k(rig: Rig) -> None:
    cache = DictCache()
    implementations = rig.implementations()

    def search(text: str, top_k: int | None) -> None:
        implementations.run(
            "search_similar_tickets",
            SearchSimilarTicketsArgs(query_source="text", query_text=text, top_k=top_k),
            context(cache),
        )

    search("correo ana.prueba@example.invalid", 5)
    search("correo otra.persona@example.invalid", None)
    search("correo ana.prueba@example.invalid", 4)

    assert len(rig.retrieval.requests) == 2
    assert len(cache.entries) == 2


def test_a_failed_search_is_never_cached(rig: Rig) -> None:
    rig.retrieval.error = EmbeddingProviderUnavailable("sin red")
    cache = DictCache()
    arguments = SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3)

    with pytest.raises(ToolFailure):
        rig.implementations().run("search_similar_tickets", arguments, context(cache))

    assert cache.entries == {}
