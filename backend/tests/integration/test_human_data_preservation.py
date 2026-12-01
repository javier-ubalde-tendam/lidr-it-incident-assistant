"""Los datos humanos locales no cambian al reimportar (FR-022; SC-007; US5-AS1, AS2; IMP-06, KB-03).

Las resoluciones `technician_confirmed` y la tabla sintética de decisiones (solo en la BD de test)
deben quedar idénticas tras reimportar tickets con contenido distinto.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_ticket, synthetic_decisions_table
from tests.support.human_data import human_state, seed_human_data
from tests.support.importing import counts_of, import_csv, import_json, rows, scalar
from tests.support.scenarios import changed_tickets, original_tickets


@pytest.fixture
def stored_with_human_data(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> Iterator[dict[str, list[dict[str, Any]]]]:
    with synthetic_decisions_table(db_engine):
        assert import_json(deps, tmp_path, original_tickets()).exit_code == 0
        seed_human_data(db_engine)
        state = human_state(db_engine)
        assert len(state["confirmed"]) == len(state["decisions"]) == 3
        yield state


@pytest.mark.req("FR-022", "SC-007", "IMP-06", "KB-03", "US5-AS1", "US5-AS2")
def test_confirmed_resolutions_and_decisions_are_identical_after_reimporting_changed_tickets(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    stored_with_human_data: dict[str, list[dict[str, Any]]],
) -> None:
    ids_before = {r["external_id"]: r["id"] for r in rows(db_engine, "SELECT * FROM tickets")}

    report = import_json(deps, tmp_path, changed_tickets())

    assert report.exit_code == 0
    assert counts_of(report) == {
        "tickets": (0, 3, 0, 0),
        "history": (1, 1, 0, 0),
        "resolutions": (1, 2, 0, 0),
    }
    assert human_state(db_engine) == stored_with_human_data
    assert {r["external_id"]: r["id"] for r in rows(db_engine, "SELECT * FROM tickets")} == (
        ids_before
    )


@pytest.mark.req("FR-022", "FR-014", "FR-023", "SC-007", "KB-03", "US5-AS1")
def test_a_different_imported_resolution_is_stored_apart_with_imported_provenance(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    stored_with_human_data: dict[str, list[dict[str, Any]]],
) -> None:
    import_json(deps, tmp_path, changed_tickets())

    imported = rows(
        db_engine,
        "SELECT r.external_id, r.provenance, r.validation_status, r.confirmed_by_user_id, "
        "v.version_no, v.solution_text, v.is_current FROM ticket_resolutions r "
        "JOIN ticket_resolution_versions v ON v.resolution_id = r.id "
        "WHERE r.provenance = 'imported' ORDER BY r.external_id, v.version_no",
    )
    assert [(r["external_id"], r["version_no"], r["is_current"]) for r in imported] == [
        ("RES-A1", 1, False),
        ("RES-A1", 2, True),
        ("RES-A2", 1, True),
        ("RES-B1", 1, False),
        ("RES-B1", 2, True),
    ]
    assert {
        (r["provenance"], r["validation_status"], r["confirmed_by_user_id"]) for r in imported
    } == {("imported", "not_validated_by_technician", None)}
    assert (
        scalar(
            db_engine,
            "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'",
        )
        == 3
    )


@pytest.mark.req("FR-022", "SC-007", "IMP-06", "US5-AS1", "US5-AS2")
def test_human_data_survives_repeated_reimports_in_both_formats(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    stored_with_human_data: dict[str, list[dict[str, Any]]],
) -> None:
    import_json(deps, tmp_path, changed_tickets())
    import_csv(deps, tmp_path, changed_tickets())
    import_csv(deps, tmp_path, original_tickets())
    import_json(deps, tmp_path, original_tickets())

    assert human_state(db_engine) == stored_with_human_data


@pytest.mark.req("FR-022", "FR-014b", "SC-007", "IMP-06")
def test_tickets_and_children_absent_from_a_later_batch_are_neither_deleted_nor_touched(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    stored_with_human_data: dict[str, list[dict[str, Any]]],
) -> None:
    totals = {
        table: scalar(db_engine, f"SELECT count(*) FROM {table}")
        for table in ("tickets", "ticket_journal_entries", "ticket_resolutions")
    }

    report = import_json(deps, tmp_path, [build_ticket("INC-NUEVO")])

    assert counts_of(report)["tickets"] == (1, 0, 0, 0)
    assert human_state(db_engine) == stored_with_human_data
    for table, total in totals.items():
        after = scalar(db_engine, f"SELECT count(*) FROM {table}")
        assert after >= total, f"{table} perdió filas"
    assert scalar(db_engine, "SELECT count(*) FROM tickets WHERE external_id = 'INC-A'") == 1


@pytest.mark.req("FR-022", "FR-017", "FR-018", "SC-007", "US5-AS1")
def test_a_ticket_that_fails_to_persist_keeps_its_data_and_does_not_affect_the_rest(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    stored_with_human_data: dict[str, list[dict[str, Any]]],
) -> None:
    before = rows(db_engine, "SELECT * FROM tickets WHERE external_id = 'INC-A'")
    tickets = changed_tickets()
    tickets[0]["description"] = "Texto con un byte nulo \x00 que PostgreSQL no admite"

    report = import_json(deps, tmp_path, tickets)

    assert (report.status, report.exit_code) == ("completed_with_errors", 3)
    assert report.counts.tickets.rejected == 1
    assert report.counts.tickets.updated == 2
    assert rows(db_engine, "SELECT * FROM tickets WHERE external_id = 'INC-A'") == before
    assert human_state(db_engine) == stored_with_human_data
    assert (
        scalar(db_engine, "SELECT category FROM tickets WHERE external_id = 'INC-B'") == "Hardware"
    )
