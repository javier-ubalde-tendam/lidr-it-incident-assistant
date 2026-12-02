"""`CatalogService`: catálogo derivado de los tickets almacenados (R-12, D-06; FR-018)."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.tickets.catalog import Catalog, CatalogEntry, CatalogService
from tests.support.builders import build_ticket, seed_ticket
from tests.support.importing import import_json

pytestmark = pytest.mark.req("002:FR-018", "002:FR-005", "FV-03")


def seed(deps: AppDependencies, *tickets: dict[str, Any]) -> None:
    with deps.session_factory.begin() as session:
        for index, fields in enumerate(tickets, start=1):
            seed_ticket(session, f"INC{index:07d}", **fields)


def values(entries: list[CatalogEntry]) -> list[tuple[str, int]]:
    return [(entry.value, entry.ticket_count) for entry in entries]


def test_values_are_trimmed_counted_and_variants_are_not_merged(deps: AppDependencies) -> None:
    seed(
        deps,
        {"category": "Red", "status": "new"},
        {"category": " Red ", "status": "closed"},
        {"category": "red"},
        {"category": "Red  Interna"},
        {"category": "Software"},
    )

    catalog = CatalogService(deps.session_factory).current()

    assert values(catalog.categories) == [
        ("Red", 2),
        ("Red  Interna", 1),
        ("Software", 1),
        ("red", 1),
    ]


def test_empty_blank_and_null_values_are_excluded(deps: AppDependencies) -> None:
    seed(
        deps,
        {"category": None, "priority": "", "assignment_group": "   "},
        {"category": "", "priority": "   ", "assignment_group": None},
        {"category": "Red", "priority": "2 - High", "assignment_group": "Network Support"},
    )

    catalog = CatalogService(deps.session_factory).current()

    assert values(catalog.categories) == [("Red", 1)]
    assert values(catalog.priorities) == [("2 - High", 1)]
    assert values(catalog.teams) == [("Network Support", 1)]


def test_each_dimension_is_derived_from_its_own_column_over_every_status(
    deps: AppDependencies,
) -> None:
    seed(
        deps,
        {"status": "new", "priority": "1 - Critical", "assignment_group": "Service Desk"},
        {"status": "canceled", "priority": "4 - Low", "assignment_group": "Service Desk"},
        {"status": "resolved", "priority": "4 - Low", "assignment_group": "Network Support"},
    )

    catalog = CatalogService(deps.session_factory).current()

    assert values(catalog.priorities) == [("1 - Critical", 1), ("4 - Low", 2)]
    assert values(catalog.teams) == [("Network Support", 1), ("Service Desk", 2)]
    assert catalog.categories == []


def test_an_empty_store_gives_an_empty_catalog_with_a_stable_fingerprint(
    deps: AppDependencies,
) -> None:
    service = CatalogService(deps.session_factory)

    first, second = service.current(), service.current()

    assert (first.categories, first.priorities, first.teams) == ([], [], [])
    assert first.sha256 == second.sha256
    assert len(first.sha256) == 64


def test_the_fingerprint_depends_on_the_set_of_values_and_not_on_their_counts(
    deps: AppDependencies,
) -> None:
    service = CatalogService(deps.session_factory)
    seed(deps, {"category": "Red", "priority": "2 - High", "assignment_group": "Soporte"})
    before = service.current()

    with deps.session_factory.begin() as session:
        seed_ticket(session, "INC0000099", category="Red", priority="2 - High")
    same_values = service.current()
    with deps.session_factory.begin() as session:
        seed_ticket(session, "INC0000100", category="Hardware")
    new_value = service.current()

    assert values(same_values.categories) == [("Red", 2)]
    assert same_values.sha256 == before.sha256
    assert new_value.sha256 != before.sha256


def test_the_fingerprint_is_a_sha256_of_the_canonical_values(deps: AppDependencies) -> None:
    seed(deps, {"category": "Red", "priority": "2 - High", "assignment_group": "Soporte"})

    catalog: Catalog = CatalogService(deps.session_factory).current()

    assert (
        catalog.sha256
        == hashlib.sha256(
            b'{"categories":["Red"],"priorities":["2 - High"],"teams":["Soporte"]}'
        ).hexdigest()
    )


def test_a_later_import_is_reflected_without_manual_steps(
    deps: AppDependencies, tmp_path: Path
) -> None:
    service = CatalogService(deps.session_factory)
    import_json(deps, tmp_path, [build_ticket("INC1", assignment_group="Service Desk L2")])
    before = service.current()

    import_json(
        deps,
        tmp_path,
        [build_ticket("INC1"), build_ticket("INC2", assignment_group="Network Support")],
    )
    after = service.current()

    assert [entry.value for entry in before.teams] == ["Service Desk L2"]
    assert [entry.value for entry in after.teams] == ["Network Support", "Service Desk L2"]
    assert after.sha256 != before.sha256
