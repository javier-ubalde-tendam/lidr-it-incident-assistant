from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.tickets import Ticket
from tests.support.builders import build_resolution, build_ticket, seed_confirmed_resolution
from tests.support.importing import counts_of, import_json, rows, scalar

CURRENT_VERSIONS = (
    "SELECT r.external_id, r.source_ordinal, v.version_no, v.solution_text, v.is_current, "
    "v.superseded_at, v.superseded_by_job_id, v.created_by_job_id "
    "FROM ticket_resolution_versions v JOIN ticket_resolutions r ON r.id = v.resolution_id "
    "ORDER BY r.id, v.version_no"
)


def ticket_with(*resolutions: dict[str, Any], status: str = "Resolved") -> dict[str, Any]:
    return build_ticket("INC1", status=status, resolutions=list(resolutions))


def confirm_a_resolution(engine: Engine, external_id: str) -> int:
    """Siembra una resolución `technician_confirmed` (dato de prueba) y devuelve su id."""
    with Session(engine) as session:
        ticket = session.query(Ticket).filter_by(external_id=external_id).one()
        confirmed = seed_confirmed_resolution(session, ticket, solution_text="Solución del técnico")
        session.commit()
        return confirmed.id


def confirmed_state(engine: Engine, resolution_id: int) -> list[dict[str, Any]]:
    return rows(engine, "SELECT * FROM ticket_resolutions WHERE id = :id", id=resolution_id) + rows(
        engine,
        "SELECT * FROM ticket_resolution_versions WHERE resolution_id = :id",
        id=resolution_id,
    )


@pytest.mark.req("FR-013", "FR-014", "FR-014a", "IMP-06")
def test_imported_resolutions_keep_their_identity_provenance_and_batch(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    ticket = ticket_with(
        build_resolution("RES-7", solution="Con id", diagnosis="Causa", notes="Nota"),
        build_resolution(None, solution="Sin id"),
        build_resolution(None, solution="Otra sin id"),
    )

    report = import_json(deps, tmp_path, [ticket])

    stored = rows(db_engine, "SELECT * FROM ticket_resolutions ORDER BY id")
    assert [(r["external_id"], r["source_ordinal"]) for r in stored] == [
        ("RES-7", None),
        (None, 2),
        (None, 3),
    ]
    assert {
        (r["provenance"], r["validation_status"], r["source_system"], r["created_by_job_id"])
        for r in stored
    } == {("imported", "not_validated_by_technician", "demo", report.job_id)}
    assert all(r["confirmed_by_user_id"] is None and r["confirmed_at"] is None for r in stored)
    [first, *_] = rows(db_engine, "SELECT * FROM ticket_resolution_versions ORDER BY id")
    assert (first["solution_text"], first["diagnosis"], first["notes"]) == (
        "Con id",
        "Causa",
        "Nota",
    )
    assert counts_of(report)["resolutions"] == (3, 0, 0, 0)


@pytest.mark.req("FR-014", "FR-023")
def test_source_validation_status_never_becomes_a_technician_confirmation(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    ticket = ticket_with(
        build_resolution("R1", source_validation_status="technician_confirmed"),
        build_resolution("R2", source_validation_status="approved"),
    )

    import_json(deps, tmp_path, [ticket])

    assert {
        r["provenance"] for r in rows(db_engine, "SELECT provenance FROM ticket_resolutions")
    } == {"imported"}
    statuses = rows(db_engine, "SELECT source_validation_status FROM ticket_resolution_versions")
    assert {s["source_validation_status"] for s in statuses} == {"technician_confirmed", "approved"}
    assert (
        scalar(
            db_engine,
            "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'",
        )
        == 0
    )


@pytest.mark.req("FR-014b", "IMP-03", "US1-AS7")
def test_changed_content_creates_a_new_current_version_and_supersedes_the_previous(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    first = import_json(deps, tmp_path, [ticket_with(build_resolution("RES-1", solution="v1"))])

    second = import_json(deps, tmp_path, [ticket_with(build_resolution("RES-1", solution="v2"))])

    v1, v2 = rows(db_engine, CURRENT_VERSIONS)
    assert (v1["version_no"], v1["solution_text"], v1["is_current"]) == (1, "v1", False)
    assert v1["superseded_at"] is not None
    assert v1["superseded_by_job_id"] == second.job_id
    assert v1["created_by_job_id"] == first.job_id
    assert (v2["version_no"], v2["solution_text"], v2["is_current"]) == (2, "v2", True)
    assert (v2["superseded_at"], v2["superseded_by_job_id"]) == (None, None)
    assert v2["created_by_job_id"] == second.job_id
    assert counts_of(second) == {
        "tickets": (0, 1, 0, 0),
        "history": (0, 0, 0, 0),
        "resolutions": (0, 1, 0, 0),
    }
    assert scalar(db_engine, "SELECT count(*) FROM ticket_resolutions") == 1


@pytest.mark.req("FR-014a", "FR-014b")
def test_resolution_identified_by_order_gets_versions_too(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [ticket_with(build_resolution(None, solution="v1"))])

    import_json(deps, tmp_path, [ticket_with(build_resolution(None, solution="v2"))])

    versions = rows(db_engine, CURRENT_VERSIONS)
    assert [(v["source_ordinal"], v["version_no"], v["is_current"]) for v in versions] == [
        (1, 1, False),
        (1, 2, True),
    ]


@pytest.mark.req("FR-014b", "SC-001")
def test_unchanged_resolutions_create_no_version_and_the_ticket_is_unchanged(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    ticket = ticket_with(build_resolution("RES-1"), build_resolution(None, solution="Sin id"))
    import_json(deps, tmp_path, [ticket])
    versions_before = rows(db_engine, CURRENT_VERSIONS)

    report = import_json(deps, tmp_path, [ticket])

    assert counts_of(report) == {
        "tickets": (0, 0, 1, 0),
        "history": (0, 0, 0, 0),
        "resolutions": (0, 0, 2, 0),
    }
    assert rows(db_engine, CURRENT_VERSIONS) == versions_before


@pytest.mark.req("FR-014b")
def test_resolution_absent_from_a_later_batch_is_not_removed(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [ticket_with(build_resolution("RES-1"), build_resolution("RES-2"))])

    report = import_json(deps, tmp_path, [ticket_with(build_resolution("RES-1"))])

    assert counts_of(report)["resolutions"] == (0, 0, 1, 0)
    assert scalar(db_engine, "SELECT count(*) FROM ticket_resolutions") == 2
    assert all(v["is_current"] for v in rows(db_engine, CURRENT_VERSIONS))


@pytest.mark.req("FR-022", "FR-023", "SC-007", "KB-03")
def test_confirmed_resolutions_are_never_modified_by_importing(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [ticket_with(build_resolution("RES-1", solution="importada"))])
    confirmed_id = confirm_a_resolution(db_engine, "INC1")
    before = confirmed_state(db_engine, confirmed_id)

    changed = import_json(
        deps, tmp_path, [ticket_with(build_resolution("RES-1", solution="importada v2"))]
    )

    assert counts_of(changed)["resolutions"] == (0, 1, 0, 0)
    assert confirmed_state(db_engine, confirmed_id) == before
    assert (
        scalar(
            db_engine,
            "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'",
        )
        == 1
    )


@pytest.mark.req("FR-024", "KB-04", "IMP-05")
def test_open_ticket_with_a_confirmed_resolution_is_eligible_and_without_it_is_not(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("CONF", status="In Progress")])
    import_json(deps, tmp_path, [build_ticket("PLAIN", status="In Progress")])
    confirm_a_resolution(db_engine, "CONF")

    report = import_json(
        deps,
        tmp_path,
        [build_ticket("CONF", status="In Progress", priority="1 - Critical")],
    )
    plain = import_json(
        deps, tmp_path, [build_ticket("PLAIN", status="In Progress", priority="1 - Critical")]
    )

    assert report.counts.eligibility.became_eligible == 1
    flags = {
        r["external_id"]: r["is_search_eligible"]
        for r in rows(db_engine, "SELECT external_id, is_search_eligible FROM tickets")
    }
    assert flags == {"CONF": True, "PLAIN": False}
    assert plain.counts.eligibility.became_eligible == 0
