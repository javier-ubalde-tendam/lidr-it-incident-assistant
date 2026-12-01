from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.ingestion.issues import FileRole
from incident_assistant.ingestion.planner import (
    ChildAction,
    ImportPlan,
    ImportPlanner,
    ResolutionAction,
    StoredTicketState,
    TicketAction,
    TicketPlan,
)
from incident_assistant.ingestion.readers.base import RawBatch, RawRecord
from incident_assistant.ingestion.records import SourceKey
from incident_assistant.ingestion.validation import BatchValidator, ValidatedBatch
from incident_assistant.protection.protector import DataProtector
from tests.support.builders import (
    FICTITIOUS_SECRETS,
    build_history_entry,
    build_resolution,
    build_ticket,
)
from tests.support.stored_state import InMemoryStoredState
from tests.unit.ingestion.helpers import read_json_tickets


def make_batch(
    tmp_path: Path, tickets: list[dict[str, Any]], store: InMemoryStoredState
) -> ValidatedBatch:
    validator = BatchValidator(DataProtector(), default_timezone=ZoneInfo("UTC"), max_records=1000)
    return validator.validate(
        read_json_tickets(tmp_path, tickets),
        source_system_param=None,
        find_stored_tickets=store.existing_ticket_keys,
    )


def plan_for(
    tmp_path: Path, tickets: list[dict[str, Any]], store: InMemoryStoredState
) -> ImportPlan:
    batch = make_batch(tmp_path, tickets, store)
    return ImportPlanner(EligibilityPolicy(), store).plan(batch)


def only(plan: ImportPlan) -> TicketPlan:
    [item] = plan.tickets
    return item


def rich_ticket(external_id: str = "INC1", **fields: Any) -> dict[str, Any]:
    return build_ticket(
        external_id,
        history=[build_history_entry("J-1"), build_history_entry(None, content="Sin id")],
        resolutions=[build_resolution("R-1"), build_resolution(None, solution="Sin id")],
        **fields,
    )


# --- Creación, omisión y actualización -------------------------------------------------------


@pytest.mark.req("FR-007", "FR-008", "FR-012", "FR-014a")
def test_new_tickets_are_created_with_all_their_children(tmp_path: Path) -> None:
    store = InMemoryStoredState()

    plan = plan_for(tmp_path, [rich_ticket()], store)

    item = only(plan)
    assert (item.action, item.stored_id, item.write_ticket_row) == (TicketAction.CREATE, None, True)
    assert [j.action for j in item.journal] == [ChildAction.ADD, ChildAction.ADD]
    assert [(r.action, r.version_no) for r in item.resolutions] == [
        (ResolutionAction.CREATE, 1),
        (ResolutionAction.CREATE, 1),
    ]
    counts = plan.counts
    assert (counts.tickets_created, counts.tickets_updated, counts.tickets_unchanged) == (1, 0, 0)
    assert (counts.history_added, counts.resolutions_created) == (2, 2)
    assert plan.has_writes
    assert store.confirmed_lookups == []


@pytest.mark.req("FR-008", "FR-009", "SC-001")
def test_replanning_an_identical_batch_yields_unchanged_without_writes(tmp_path: Path) -> None:
    store = InMemoryStoredState()
    tickets = [rich_ticket("A"), rich_ticket("B", status="New")]
    store.store(plan_for(tmp_path, tickets, store))

    plan = plan_for(tmp_path, tickets, store)

    assert [t.action for t in plan.tickets] == [TicketAction.UNCHANGED, TicketAction.UNCHANGED]
    assert not plan.has_writes
    assert not any(t.write_ticket_row for t in plan.tickets)
    counts = plan.counts
    assert (counts.tickets_created, counts.tickets_updated, counts.tickets_unchanged) == (0, 0, 2)
    assert (counts.history_unchanged, counts.resolutions_unchanged) == (4, 4)
    assert (counts.history_added, counts.history_updated, counts.resolutions_new_versions) == (
        0,
        0,
        0,
    )


@pytest.mark.req("FR-007", "FR-008")
@pytest.mark.parametrize(
    "change",
    [
        {"description": "Descripción distinta"},
        {"status": "Closed"},
        {"priority": "1 - Critical"},
        {"summary": "Resumen nuevo"},
        {"category": None},
    ],
)
def test_changed_source_fields_update_the_ticket_keeping_its_identity(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [rich_ticket(summary="Resumen", priority="3")], store))
    stored_id = store.states[SourceKey("demo", "INC1")].id

    item = only(plan_for(tmp_path, [rich_ticket(summary="Resumen", priority="3") | change], store))

    assert (item.action, item.stored_id, item.ticket_fields_changed) == (
        TicketAction.UPDATE,
        stored_id,
        True,
    )
    assert item.write_ticket_row
    assert all(j.action is ChildAction.UNCHANGED for j in item.journal)
    assert all(r.action is ResolutionAction.UNCHANGED for r in item.resolutions)


# --- Historial --------------------------------------------------------------------------------


@pytest.mark.req("FR-012", "IMP-03")
def test_history_is_added_without_duplicating_and_updated_in_place_by_external_id(
    tmp_path: Path,
) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [rich_ticket()], store))
    later = build_ticket(
        "INC1",
        history=[
            build_history_entry("J-1"),
            build_history_entry("J-1b", content="Nueva con id"),
            build_history_entry(None, content="Sin id"),
            build_history_entry(None, content="Nueva sin id"),
        ],
        resolutions=[build_resolution("R-1"), build_resolution(None, solution="Sin id")],
    )
    item = only(plan_for(tmp_path, [later], store))

    assert [j.action for j in item.journal] == [
        ChildAction.UNCHANGED,
        ChildAction.ADD,
        ChildAction.UNCHANGED,
        ChildAction.ADD,
    ]
    assert item.action is TicketAction.UPDATE
    assert not item.ticket_fields_changed

    changed = rich_ticket()
    changed["history"][0] = build_history_entry("J-1", content="Contenido corregido")
    updated = only(plan_for(tmp_path, [changed], store))

    assert [(j.action, j.stored_id) for j in updated.journal][0] == (ChildAction.UPDATE, 1)
    assert only(plan_for(tmp_path, [changed], store)).journal[1].action is ChildAction.UNCHANGED


def plan_history_only(store: InMemoryStoredState, history: list[dict[str, Any]]) -> ImportPlan:
    """Lote con solo historial de un ticket ya almacenado: el ticket no viene en el lote."""
    records = tuple(
        RawRecord(
            FileRole.HISTORY,
            index,
            {"source_system": "demo", "ticket_external_id": "INC1"} | entry,
        )
        for index, entry in enumerate(history, start=1)
    )
    validator = BatchValidator(DataProtector(), default_timezone=ZoneInfo("UTC"), max_records=1000)
    batch = validator.validate(
        RawBatch(tickets=(), history=records, resolutions=()),
        source_system_param=None,
        find_stored_tickets=store.existing_ticket_keys,
    )
    return ImportPlanner(EligibilityPolicy(), store).plan(batch)


@pytest.mark.req("FR-012", "FR-002b")
def test_history_only_batch_for_a_stored_ticket_adds_entries_without_touching_the_ticket(
    tmp_path: Path,
) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [rich_ticket()], store))

    plan = plan_history_only(store, [build_history_entry("J-9", content="Nueva")])

    item = only(plan)
    assert item.ticket is None
    assert item.action is TicketAction.UPDATE
    assert item.is_search_eligible is None
    assert not item.write_ticket_row
    assert [j.action for j in item.journal] == [ChildAction.ADD]
    assert plan.counts.tickets_updated == 1

    unchanged = only(plan_history_only(store, [build_history_entry("J-1")]))
    assert unchanged.action is TicketAction.UNCHANGED


# --- Resoluciones ----------------------------------------------------------------------------


@pytest.mark.req("FR-014a", "FR-014b", "IMP-03")
def test_resolution_versions_changes_and_absences(tmp_path: Path) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [rich_ticket()], store))

    modified = build_ticket(
        "INC1",
        history=[build_history_entry("J-1"), build_history_entry(None, content="Sin id")],
        resolutions=[
            build_resolution("R-1", solution="Solución corregida"),
            build_resolution(None, solution="Sin id"),
            build_resolution("R-NEW", solution="Otra distinta"),
        ],
    )
    item = only(plan_for(tmp_path, [modified], store))

    assert [(r.action, r.version_no) for r in item.resolutions] == [
        (ResolutionAction.NEW_VERSION, 2),
        (ResolutionAction.UNCHANGED, 1),
        (ResolutionAction.CREATE, 1),
    ]
    assert item.action is TicketAction.UPDATE
    assert not item.ticket_fields_changed
    assert item.resolutions[0].stored_id is not None

    only_one = build_ticket("INC1", history=[], resolutions=[build_resolution("R-1")])
    absent = only(plan_for(tmp_path, [only_one], store))
    assert [r.action for r in absent.resolutions] == [ResolutionAction.UNCHANGED]
    assert absent.action is TicketAction.UNCHANGED
    assert plan_for(tmp_path, [only_one], store).counts.resolutions_new_versions == 0


@pytest.mark.req("FR-014a", "FR-014b")
def test_ordinal_identified_resolution_gets_a_new_version_when_its_content_changes(
    tmp_path: Path,
) -> None:
    store = InMemoryStoredState()
    first = build_ticket("INC1", resolutions=[build_resolution(None, solution="v1")])
    store.store(plan_for(tmp_path, [first], store))

    second = build_ticket("INC1", resolutions=[build_resolution(None, solution="v2")])
    item = only(plan_for(tmp_path, [second], store))

    assert [(r.action, r.version_no) for r in item.resolutions] == [
        (ResolutionAction.NEW_VERSION, 2)
    ]
    assert plan_for(tmp_path, [second], store).counts.resolutions_new_versions == 1


# --- Elegibilidad y protección -----------------------------------------------------------------


@pytest.mark.req("FR-024", "KB-04", "IMP-05")
@pytest.mark.parametrize(
    ("status", "confirmed", "expected"),
    [
        ("Resolved", False, True),
        ("Closed", False, True),
        ("Canceled", False, False),
        ("In Progress", False, False),
        ("New", False, False),
        ("Canceled", True, True),
        ("In Progress", True, True),
        ("New", True, True),
    ],
)
def test_eligibility_comes_from_the_policy_and_the_confirmed_resolution_port(
    tmp_path: Path, status: str, confirmed: bool, expected: bool
) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [build_ticket("INC1", status="Resolved")], store))
    ticket_id = store.states[SourceKey("demo", "INC1")].id
    if confirmed:
        store.confirmed_ids.add(ticket_id)

    item = only(plan_for(tmp_path, [build_ticket("INC1", status=status)], store))

    assert item.is_search_eligible is expected
    assert store.confirmed_lookups == [ticket_id]
    assert item.eligibility_changed is (expected is not True)


@pytest.mark.req("FR-024a", "IMP-05")
def test_reopening_and_resolving_again_are_reported_as_eligibility_changes(tmp_path: Path) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [build_ticket("INC1", status="Resolved")], store))

    reopened_plan = plan_for(tmp_path, [build_ticket("INC1", status="In Progress")], store)
    store.store(reopened_plan)
    resolved_plan = plan_for(tmp_path, [build_ticket("INC1", status="Resolved")], store)

    assert (reopened_plan.counts.became_ineligible, reopened_plan.counts.became_eligible) == (1, 0)
    assert (resolved_plan.counts.became_ineligible, resolved_plan.counts.became_eligible) == (0, 1)
    created = plan_for(tmp_path, [build_ticket("NEW1", status="Closed")], InMemoryStoredState())
    assert (created.counts.became_eligible, created.tickets[0].eligibility_changed) == (1, True)


@pytest.mark.req("FR-024")
def test_stale_stored_eligibility_forces_an_update_even_if_the_source_is_unchanged(
    tmp_path: Path,
) -> None:
    store = InMemoryStoredState()
    store.store(plan_for(tmp_path, [build_ticket("INC1", status="Closed")], store))
    key = SourceKey("demo", "INC1")
    stale = store.states[key]
    store.states[key] = StoredTicketState(
        stale.id, stale.source_fingerprint, False, stale.protection_categories, (), ()
    )

    item = only(plan_for(tmp_path, [build_ticket("INC1", status="Closed")], store))

    assert (item.action, item.ticket_fields_changed, item.eligibility_changed) == (
        TicketAction.UPDATE,
        False,
        True,
    )
    assert item.write_ticket_row


@pytest.mark.req("FR-019", "FR-019a")
def test_protection_flags_are_planned_and_never_dropped(tmp_path: Path) -> None:
    store = InMemoryStoredState()
    with_secret = build_ticket("INC1", description=f"Con {FICTITIOUS_SECRETS['password']}")

    created = only(plan_for(tmp_path, [with_secret], store))
    clean = only(plan_for(tmp_path, [build_ticket("INC2")], store))

    assert created.data_protection_applied is True
    assert created.protection_categories == ("secret:password",)
    assert (clean.data_protection_applied, clean.protection_categories) == (False, ())

    store.store(plan_for(tmp_path, [with_secret], store))
    fixed_at_source = only(
        plan_for(tmp_path, [build_ticket("INC1", description="Ya limpio")], store)
    )
    assert fixed_at_source.protection_categories == ("secret:password",)
    assert only(plan_for(tmp_path, [with_secret], store)).action is TicketAction.UNCHANGED


@pytest.mark.req("FR-024")
def test_planner_reuses_the_approved_eligibility_policy(tmp_path: Path) -> None:
    class AlwaysEligible(EligibilityPolicy):
        def is_eligible(self, **_: Any) -> bool:
            return True

    store = InMemoryStoredState()
    batch = make_batch(tmp_path, [build_ticket("INC1", status="New")], store)

    item = only(ImportPlanner(AlwaysEligible(), store).plan(batch))

    assert item.is_search_eligible is True
