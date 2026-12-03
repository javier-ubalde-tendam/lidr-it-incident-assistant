"""Herramientas de lectura sobre servicios reales y PostgreSQL real (T018; R-04, R-05, R-12, D-12).

Sin proveedores simulados (D-10): la búsqueda sin proveedor (`EMBEDDING_PROVIDER=none`) y con un
proveedor de agentes cuyo endpoint real está caído se distingue de «sin resultados»; el camino con
resultados se cubre en las pruebas unitarias con servicios sustituidos.
"""

import hashlib
import socket
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from openai import OpenAI
from pydantic import SecretStr

from incident_assistant.bootstrap import (
    AppDependencies,
    build_lazy_agent_embedding_provider,
    build_retrieval_service,
)
from incident_assistant.config import Settings
from incident_assistant.db.models.tickets import TicketJournalEntry
from incident_assistant.db.session import StatementBudgetExhausted
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.factory import build_agent_embedding_provider
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.query_service import InvalidTicketQuery
from incident_assistant.tools.contracts import (
    GetAnalyzedTicketResult,
    GetCatalogArgs,
    GetCatalogResult,
    GetPrecedentTicketResult,
    GetTicketArgs,
    GetTicketHistoryArgs,
    GetTicketHistoryResult,
    SearchSimilarTicketsArgs,
)
from incident_assistant.tools.implementations import ToolContext, ToolFailure, ToolImplementations
from tests.support.builders import seed_ticket
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req(
    "002:FR-013", "002:FR-014", "002:FR-020", "002:R-04", "002:R-12", "002:D-12", "RA-04", "MVP-06"
)

BASE = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
LABEL_COLUMNS = ("category", "priority", "assignment_group")


def seed(deps: AppDependencies, *tickets: dict[str, Any]) -> list[int]:
    ids = []
    with deps.session_factory.begin() as session:
        for index, fields in enumerate(tickets, start=1):
            ids.append(seed_ticket(session, f"INC{index:07d}", **fields).id)
    return ids


def seed_history(deps: AppDependencies, ticket_id: int, count: int) -> None:
    with deps.session_factory.begin() as session:
        for number in range(count):
            content = f"Entrada {number}"
            session.add(
                TicketJournalEntry(
                    ticket_id=ticket_id,
                    entry_type="work_note" if number % 2 else "comment",
                    author=f"Persona Real {number}",
                    entry_at=BASE + timedelta(hours=number),
                    content=content,
                    content_hash=hashlib.sha256(content.encode()).hexdigest(),
                )
            )


def implementations(deps: AppDependencies, provider: Any = None) -> ToolImplementations:
    protector = DataProtector()
    retrieval = build_retrieval_service(
        deps.settings, deps.session_factory, protector=protector, provider=provider
    )
    return ToolImplementations(
        tickets=deps.ticket_query_service,
        catalog=deps.catalog_service,
        retrieval=retrieval,
        protector=protector,
        default_top_k=deps.settings.search_default_top_k,
    )


def budget_of(seconds: float) -> Any:
    def budget() -> float:
        return seconds

    return budget


def context(analyzed: int, seconds: float | None = 3.0) -> ToolContext:
    return ToolContext(
        agent="triage",
        analyzed_ticket_id=analyzed,
        statement_budget=budget_of(seconds) if seconds is not None else None,
    )


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


# --- Snapshot del ticket analizado (D-12) ---------------------------------------------------------


def test_the_snapshot_never_reads_nor_returns_the_labels_of_the_analyzed_ticket(
    deps: AppDependencies,
) -> None:
    (ticket_id,) = seed(
        deps,
        {
            "category": "Red",
            "priority": "2 - High",
            "assignment_group": "Network Support",
            "summary": "Resumen de origen",
            "opened_at": BASE,
        },
    )

    with captured_sql(deps.engine) as statements:
        snapshot = deps.ticket_query_service.get_snapshot(ticket_id)

    assert (snapshot.short_description, snapshot.summary, snapshot.status) == (
        "Incidencia INC0000001",
        "Resumen de origen",
        "resolved",
    )
    assert snapshot.opened_at == BASE
    assert not {"category", "priority", "assignment_group"} & set(vars(snapshot))
    selects = [s for s in statements if s.lstrip().startswith("select")]
    assert selects
    assert not any(column in s.split(" from ")[0] for s in selects for column in LABEL_COLUMNS)


def test_a_missing_ticket_has_no_snapshot(deps: AppDependencies) -> None:
    with pytest.raises(TicketNotFound):
        deps.ticket_query_service.get_snapshot(999)


# --- Antecedentes históricos y asignación normalizada ---------------------------------------------


def test_historical_labels_are_trimmed_and_blank_values_are_absent(deps: AppDependencies) -> None:
    first, second, third = seed(
        deps,
        {"category": " Red ", "priority": "2 - High", "assignment_group": "  Network Support "},
        {"category": "   ", "priority": "", "assignment_group": None},
        {"category": "Software", "status": "closed"},
    )

    labels = deps.ticket_query_service.get_historical_labels([first, second, third, 999])

    assert set(labels) == {first, second, third}
    assert (labels[first].category, labels[first].priority, labels[first].assignment_group) == (
        "Red",
        "2 - High",
        "Network Support",
    )
    assert (labels[second].category, labels[second].priority, labels[second].assignment_group) == (
        None,
        None,
        None,
    )
    assert labels[third].status == "closed"


def test_a_historical_ticket_keeps_its_normalized_labels(deps: AppDependencies) -> None:
    (ticket_id,) = seed(deps, {"category": " Red ", "assignment_group": "Network Support"})

    historical = deps.ticket_query_service.get_historical_ticket(ticket_id)

    assert historical.category == "Red"
    assert historical.priority is None
    assert historical.assignment_group == "Network Support"
    with pytest.raises(TicketNotFound):
        deps.ticket_query_service.get_historical_ticket(999)


def test_no_labels_are_requested_for_an_empty_id_list(deps: AppDependencies) -> None:
    with captured_sql(deps.engine) as statements:
        assert deps.ticket_query_service.get_historical_labels([]) == {}

    assert statements == []


# --- Historial ----------------------------------------------------------------------------------


def test_the_history_returns_the_latest_entries_with_the_total(deps: AppDependencies) -> None:
    (ticket_id,) = seed(deps, {})
    seed_history(deps, ticket_id, 5)

    page = deps.ticket_query_service.get_history(ticket_id, 3)

    assert page.total == 5
    assert [entry.content for entry in page.entries] == ["Entrada 4", "Entrada 3", "Entrada 2"]


def test_the_history_of_a_missing_ticket_or_with_a_bad_limit_is_rejected(
    deps: AppDependencies,
) -> None:
    (ticket_id,) = seed(deps, {})

    with pytest.raises(TicketNotFound):
        deps.ticket_query_service.get_history(999, 5)
    with pytest.raises(InvalidTicketQuery):
        deps.ticket_query_service.get_history(ticket_id, 0)


# --- Herramientas sobre servicios reales -----------------------------------------------------


def test_get_ticket_distinguishes_the_analyzed_ticket_from_a_precedent(
    deps: AppDependencies,
) -> None:
    analyzed, precedent = seed(
        deps,
        {"category": "Red", "priority": "1 - Critical", "assignment_group": "Service Desk"},
        {"category": "Red", "priority": "2 - High", "assignment_group": "Network Support"},
    )
    tools = implementations(deps)

    own = tools.run("get_ticket", GetTicketArgs(ticket_id=analyzed), context(analyzed))
    other = tools.run("get_ticket", GetTicketArgs(ticket_id=precedent), context(analyzed))

    assert isinstance(own.result, GetAnalyzedTicketResult)
    own_json = own.result.model_dump_json()
    assert all(value not in own_json for value in ("Red", "1 - Critical", "Service Desk"))
    assert isinstance(other.result, GetPrecedentTicketResult)
    assert other.result.ticket.assignment_group == "Network Support"


def test_the_history_tool_omits_the_authors(deps: AppDependencies) -> None:
    (ticket_id,) = seed(deps, {})
    seed_history(deps, ticket_id, 2)

    output = implementations(deps).run(
        "get_ticket_history", GetTicketHistoryArgs(ticket_id=ticket_id, limit=5), context(ticket_id)
    )

    assert isinstance(output.result, GetTicketHistoryResult)
    assert output.result.total == 2
    assert "Persona Real" not in output.result.model_dump_json()


def test_the_catalog_tool_returns_current_values_and_an_empty_store_is_valid(
    deps: AppDependencies,
) -> None:
    tools = implementations(deps)

    empty = tools.run("get_catalog", GetCatalogArgs(), context(1))
    seed(deps, {"category": "Red", "assignment_group": None}, {"category": " Red "})
    filled = tools.run("get_catalog", GetCatalogArgs(), context(1))

    assert isinstance(empty.result, GetCatalogResult)
    assert (empty.result.categories, empty.result.priorities, empty.result.teams) == ([], [], [])
    assert isinstance(filled.result, GetCatalogResult)
    assert [(e.value, e.ticket_count) for e in filled.result.categories] == [("Red", 2)]
    assert filled.result.teams == []


# --- Presupuesto temporal hasta las sentencias SQL -------------------------------------------


def test_the_remaining_budget_becomes_a_statement_timeout_in_every_query(
    deps: AppDependencies,
) -> None:
    analyzed, precedent = seed(deps, {}, {})
    seed_history(deps, analyzed, 1)
    tools = implementations(deps)
    runs: list[tuple[str, Any]] = [
        ("get_ticket", GetTicketArgs(ticket_id=analyzed)),
        ("get_ticket", GetTicketArgs(ticket_id=precedent)),
        ("get_ticket_history", GetTicketHistoryArgs(ticket_id=analyzed, limit=2)),
        ("get_catalog", GetCatalogArgs()),
    ]

    for name, arguments in runs:
        with captured_sql(deps.engine) as statements:
            tools.run(name, arguments, context(analyzed, 2.5))
        assert statements[0] == "set local statement_timeout = 2500", name
        assert any(s.lstrip().startswith("select") for s in statements[1:]), name


def test_without_remaining_budget_no_query_starts(deps: AppDependencies) -> None:
    (analyzed,) = seed(deps, {})

    with captured_sql(deps.engine) as statements, pytest.raises(StatementBudgetExhausted):
        implementations(deps).run("get_catalog", GetCatalogArgs(), context(analyzed, 0.0))

    assert statements == []


# --- Búsqueda no disponible frente a búsqueda sin resultados ---------------------------------


def test_a_disabled_embedding_provider_is_unavailable_not_an_empty_search(
    deps: AppDependencies,
) -> None:
    (analyzed,) = seed(deps, {})
    provider = build_lazy_agent_embedding_provider(deps.settings)
    assert provider is None

    with pytest.raises(ToolFailure) as raised:
        implementations(deps, provider).run(
            "search_similar_tickets",
            SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3),
            context(analyzed),
        )

    assert (raised.value.code, raised.value.result_status) == ("search_unavailable", "unavailable")
    assert raised.value.embedding_requests == 0


def test_a_real_embedding_failure_is_unavailable_not_an_empty_search(
    deps: AppDependencies,
) -> None:
    (analyzed,) = seed(deps, {"summary": "VPN sin conexión"})
    settings = Settings(
        database_url=deps.settings.database_url,
        embedding_provider="openai",
        openai_api_key=SecretStr("sk-no-real"),
        agent_embedding_timeout_seconds=2,
    )
    client = OpenAI(api_key="sk-no-real", base_url=f"http://127.0.0.1:{closed_port()}/v1")
    provider = build_agent_embedding_provider(settings, client=client)

    with pytest.raises(ToolFailure) as raised:
        implementations(deps, provider).run(
            "search_similar_tickets",
            SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3),
            context(analyzed),
        )

    assert (raised.value.code, raised.value.result_status) == ("search_unavailable", "unavailable")
    assert raised.value.embedding_requests == 1
