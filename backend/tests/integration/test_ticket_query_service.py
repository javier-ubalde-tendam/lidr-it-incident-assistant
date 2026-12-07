"""`TicketQueryService`: listado, filtros, paginación y detalle deterministas (FR-005–FR-007).

Filtros comparados con `btrim(columna)` (R-12, D-06); `has_analysis` con su semántica real del
incremento 1 (sin análisis aún: `true` ⇒ ninguno, `false` ⇒ el resto), nunca ignorado (R-12; CO5).
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.tickets import Ticket, TicketJournalEntry
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.tickets.query_service import (
    HISTORY_LIMIT,
    InvalidTicketQuery,
    TicketFilters,
    TicketQueryService,
)
from tests.support.builders import (
    seed_confirmed_resolution,
    seed_imported_resolution,
    seed_ticket,
)
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req("002:FR-005", "002:FR-006", "002:FR-007", "FV-01", "MVP-09")

BASE = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)


def seed(deps: AppDependencies, *tickets: dict[str, Any]) -> list[int]:
    ids = []
    with deps.session_factory.begin() as session:
        for index, fields in enumerate(tickets, start=1):
            ids.append(seed_ticket(session, f"INC{index:07d}", **fields).id)
    return ids


def external_ids(service: TicketQueryService, filters: TicketFilters | None = None) -> list[str]:
    page = service.list_tickets(filters or TicketFilters(), page_size=100)
    return [item.external_id for item in page.items]


@pytest.fixture
def service(deps: AppDependencies) -> TicketQueryService:
    return deps.ticket_query_service


def test_the_list_is_ordered_by_opening_date_nulls_last_then_id_descending(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"opened_at": BASE},
        {"opened_at": None},
        {"opened_at": BASE + timedelta(days=1)},
        {"opened_at": BASE},
        {"opened_at": None},
    )

    assert external_ids(service) == [
        "INC0000003",
        "INC0000004",
        "INC0000001",
        "INC0000005",
        "INC0000002",
    ]


def test_the_page_exposes_the_fields_of_the_contract(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(
        deps,
        {
            "short_description": "VPN no conecta",
            "status": "new",
            "priority": "2 - High",
            "category": "Red",
            "assignment_group": "Network Support",
            "opened_at": BASE,
        },
    )

    page = service.list_tickets(TicketFilters())

    (item,) = page.items
    assert (item.id, item.source_key, item.external_id) == (
        ticket_id,
        "servicenow-demo:INC0000001",
        "INC0000001",
    )
    assert (item.short_description, item.status, item.priority) == (
        "VPN no conecta",
        "new",
        "2 - High",
    )
    assert (item.category, item.assignment_group, item.opened_at) == (
        "Red",
        "Network Support",
        BASE,
    )
    assert item.has_analysis is False
    assert (page.page, page.page_size, page.total) == (1, 25, 1)


def test_pagination_splits_the_result_and_reports_the_total(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(deps, *({"opened_at": BASE + timedelta(minutes=i)} for i in range(7)))

    pages = [service.list_tickets(TicketFilters(), page=n, page_size=3) for n in (1, 2, 3, 4)]

    assert [len(page.items) for page in pages] == [3, 3, 1, 0]
    assert {page.total for page in pages} == {7}
    listed = [item.external_id for page in pages for item in page.items]
    assert listed == [f"INC{n:07d}" for n in range(7, 0, -1)]


@pytest.mark.parametrize(
    ("page", "page_size", "q"),
    [(0, 25, None), (1, 0, None), (1, 101, None), (1, 25, "x" * 201)],
)
def test_out_of_range_parameters_are_rejected(
    service: TicketQueryService, page: int, page_size: int, q: str | None
) -> None:
    with pytest.raises(InvalidTicketQuery):
        service.list_tickets(TicketFilters(q=q), page=page, page_size=page_size)


def test_text_search_matches_external_id_or_title_ignoring_case(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"short_description": "Outlook no arranca", "description": "contiene VPN en el cuerpo"},
        {"short_description": "La VPN se desconecta"},
        {"short_description": "Impresora"},
    )

    assert external_ids(service, TicketFilters(q="vpn")) == ["INC0000002"]
    assert external_ids(service, TicketFilters(q="OUTLOOK")) == ["INC0000001"]
    assert external_ids(service, TicketFilters(q="inc0000003")) == ["INC0000003"]
    assert external_ids(service, TicketFilters(q="")) == external_ids(service)


@pytest.mark.parametrize("wildcard", ["%", "_", "\\"])
def test_wildcards_in_the_text_are_matched_literally(
    wildcard: str, deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"short_description": f"Disco al 100{wildcard} de uso"},
        {"short_description": "Disco al 100 de uso"},
        {"short_description": "Otro problema"},
    )

    assert external_ids(service, TicketFilters(q=wildcard)) == ["INC0000001"]


def test_every_filter_applies_and_filters_combine_with_and(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"status": "new", "priority": "2 - High", "category": "Red", "assignment_group": "NOC"},
        {"status": "closed", "priority": "2 - High", "category": "Red", "assignment_group": "NOC"},
        {"status": "new", "priority": "4 - Low", "category": "Software", "assignment_group": "SD"},
    )

    assert external_ids(service, TicketFilters(status="new")) == ["INC0000003", "INC0000001"]
    assert external_ids(service, TicketFilters(priority="2 - High")) == [
        "INC0000002",
        "INC0000001",
    ]
    assert external_ids(service, TicketFilters(category="Software")) == ["INC0000003"]
    assert external_ids(service, TicketFilters(team="NOC")) == ["INC0000002", "INC0000001"]
    combined = TicketFilters(status="new", priority="2 - High", category="Red", team="NOC")
    assert external_ids(service, combined) == ["INC0000001"]
    assert external_ids(service, TicketFilters(status="new", team="inexistente")) == []


def test_catalog_filters_use_the_same_btrim_normalization_without_merging_variants(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"category": " Red ", "priority": "2 - High ", "assignment_group": " NOC"},
        {"category": "Red", "priority": "2 - High", "assignment_group": "NOC"},
        {"category": "red", "priority": "2 - high", "assignment_group": "noc"},
        {"category": "Red  Interna", "priority": None, "assignment_group": None},
    )

    assert external_ids(service, TicketFilters(category="Red")) == ["INC0000002", "INC0000001"]
    assert external_ids(service, TicketFilters(priority="2 - High")) == [
        "INC0000002",
        "INC0000001",
    ]
    assert external_ids(service, TicketFilters(team="NOC")) == ["INC0000002", "INC0000001"]
    assert external_ids(service, TicketFilters(category="red")) == ["INC0000003"]


def test_has_analysis_true_matches_nothing_and_false_matches_the_rest(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    seed(
        deps,
        {"status": "new", "category": "Red"},
        {"status": "closed", "category": "Red"},
        {"status": "new", "category": "Software"},
    )

    unfiltered = service.list_tickets(TicketFilters())
    with_analysis = service.list_tickets(TicketFilters(has_analysis=True))
    without_analysis = service.list_tickets(TicketFilters(has_analysis=False))
    combined = service.list_tickets(TicketFilters(has_analysis=False, status="new", category="Red"))

    assert unfiltered.total == 3
    assert (with_analysis.items, with_analysis.total) == ([], 0)
    assert [i.id for i in without_analysis.items] == [i.id for i in unfiltered.items]
    assert without_analysis.total == 3
    assert [i.external_id for i in combined.items] == ["INC0000001"]
    assert all(item.has_analysis is False for item in unfiltered.items)


def test_listing_and_detail_only_read_analyses_among_the_analysis_tables(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    """`has_analysis` y `latest_analysis` leen `analyses`; el detalle añade `latest_decision`."""
    (ticket_id,) = seed(deps, {"category": "Red"})

    with captured_sql(deps.engine) as listing:
        service.list_tickets(TicketFilters(has_analysis=True))
        service.list_tickets(TicketFilters(has_analysis=False))
    with captured_sql(deps.engine) as detail:
        service.get_detail(ticket_id)

    assert listing and detail
    for table in ("agent_runs", "tool_calls", "analysis_sources"):
        assert [s for s in listing + detail if table in s] == []
    assert [s for s in listing if "approval_decisions" in s] == []
    assert [s for s in detail if "approval_decisions" in s]


def test_the_detail_returns_original_data_and_null_derived_sections(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(
        deps,
        {
            "short_description": "VPN no conecta",
            "description": "No conecta desde casa.",
            "summary": "Resumen original",
            "source_status": "New",
            "status": "new",
            "category": "Red",
            "priority": "2 - High",
            "assignment_group": "NOC",
            "opened_at": BASE,
            "is_search_eligible": True,
            "data_protection_applied": True,
        },
    )

    detail = service.get_detail(ticket_id)

    ticket = detail.ticket
    assert (ticket.id, ticket.source_key, ticket.external_id) == (
        ticket_id,
        "servicenow-demo:INC0000001",
        "INC0000001",
    )
    assert (ticket.short_description, ticket.description, ticket.summary) == (
        "VPN no conecta",
        "No conecta desde casa.",
        "Resumen original",
    )
    assert (ticket.source_status, ticket.status, ticket.category, ticket.priority) == (
        "New",
        "new",
        "Red",
        "2 - High",
    )
    assert (ticket.assignment_group, ticket.opened_at) == ("NOC", BASE)
    assert (ticket.resolved_at, ticket.closed_at) == (None, None)
    assert (ticket.is_search_eligible, ticket.data_protection_applied) == (True, True)
    assert (detail.history, detail.history_truncated, detail.resolutions) == ([], False, [])
    assert (detail.latest_analysis, detail.latest_decision) == (None, None)


def add_history(deps: AppDependencies, ticket_id: int, count: int) -> None:
    with deps.session_factory.begin() as session:
        for number in range(count):
            session.add(
                TicketJournalEntry(
                    ticket_id=ticket_id,
                    external_id=f"J-{number:03d}",
                    entry_type="work_note" if number % 2 else "comment",
                    author="Agente SD",
                    entry_at=BASE + timedelta(minutes=number),
                    content=f"Entrada {number:03d}",
                    content_hash=f"{number:064d}",
                )
            )


def test_the_history_keeps_the_50_most_recent_entries_newest_first(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(deps, {})
    add_history(deps, ticket_id, HISTORY_LIMIT + 5)

    detail = service.get_detail(ticket_id)

    assert HISTORY_LIMIT == 50
    assert detail.history_truncated is True
    assert [entry.content for entry in detail.history] == [
        f"Entrada {n:03d}" for n in range(HISTORY_LIMIT + 4, 4, -1)
    ]
    first = detail.history[0]
    assert (first.entry_type, first.author, first.entry_at) == (
        "comment",
        "Agente SD",
        BASE + timedelta(minutes=HISTORY_LIMIT + 4),
    )


def test_a_history_of_exactly_the_limit_is_not_truncated(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(deps, {})
    add_history(deps, ticket_id, HISTORY_LIMIT)

    detail = service.get_detail(ticket_id)

    assert (len(detail.history), detail.history_truncated) == (HISTORY_LIMIT, False)


def test_resolutions_come_from_the_resolution_service_with_provenance_and_author(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(deps, {})
    with deps.session_factory.begin() as session:
        ticket = session.execute(select(Ticket)).scalar_one()
        seed_imported_resolution(session, ticket, external_id="RES-1", solution_text="Reiniciar")
        seed_confirmed_resolution(
            session, ticket, solution_text="Solución del técnico", confirmed_by_user_id=4
        )

    detail = service.get_detail(ticket_id)

    confirmed, imported = detail.resolutions
    assert (confirmed.provenance, confirmed.validation_status) == (
        "technician_confirmed",
        "technician_confirmed",
    )
    assert confirmed.solution_text == "Solución del técnico"
    assert confirmed.confirmed_by is not None and confirmed.confirmed_by.id == 4
    assert confirmed.confirmed_by.display_name == "Técnico 4"
    assert confirmed.confirmed_at is not None
    assert (imported.provenance, imported.validation_status) == (
        "imported",
        "not_validated_by_technician",
    )
    assert imported.confirmed_by is None and imported.confirmed_at is None
    assert (imported.version_no, imported.steps_text, imported.references_text) == (1, None, None)


def test_an_unknown_ticket_is_reported_explicitly(service: TicketQueryService) -> None:
    with pytest.raises(TicketNotFound):
        service.get_detail(987654)


def test_queries_do_not_modify_any_ticket_data(
    deps: AppDependencies, service: TicketQueryService
) -> None:
    (ticket_id,) = seed(deps, {"category": "Red"})
    add_history(deps, ticket_id, 3)
    before = _ticket_state(deps)

    service.list_tickets(TicketFilters(q="INC"))
    service.get_detail(ticket_id)

    assert _ticket_state(deps) == before


def _ticket_state(deps: AppDependencies) -> list[tuple[Any, ...]]:
    with deps.session_factory() as session:
        tickets = session.execute(select(Ticket.id, Ticket.updated_at, Ticket.source_fingerprint))
        journal = session.execute(select(TicketJournalEntry.id, TicketJournalEntry.updated_at))
        return [tuple(row) for row in (*tickets, *journal)]
