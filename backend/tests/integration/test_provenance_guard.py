"""Una resolución importada nunca obtiene procedencia ni validación humana (FR-014, FR-023).

Cita `data-model.md` `ticket_resolutions.provenance` y `ticket_resolutions.validation_status`:
`imported` ⇔ `not_validated_by_technician`; solo `technician_confirmed` exige usuario e instante.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_resolution, build_ticket, ensure_user
from tests.support.importing import import_csv, import_json, rows, scalar
from tests.support.scenarios import AI_SUGGESTION, CLAIMS, tickets_with_claims

CONSTRAINT = "provenance_validation_consistent"
CONFIRMED_AT = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def assert_all_imported_and_not_validated(engine: Engine, expected: int) -> None:
    stored = rows(
        engine,
        "SELECT provenance, validation_status, confirmed_by_user_id, confirmed_at "
        "FROM ticket_resolutions",
    )
    assert len(stored) == expected
    assert {tuple(r.values()) for r in stored} == {
        ("imported", "not_validated_by_technician", None, None)
    }


@pytest.mark.req("FR-014", "FR-023", "IMP-06", "US5-AS3")
@pytest.mark.parametrize("importer", [import_json, import_csv], ids=["json", "csv"])
def test_resolutions_declared_as_approved_or_suggested_by_ai_are_stored_as_imported(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path, importer: Any
) -> None:
    report = importer(deps, tmp_path, tickets_with_claims())

    assert report.exit_code == 0
    assert_all_imported_and_not_validated(db_engine, len(CLAIMS) + 2)
    declared = rows(
        db_engine,
        "SELECT v.source_validation_status FROM ticket_resolution_versions v ORDER BY v.id",
    )
    assert {d["source_validation_status"] for d in declared} >= set(CLAIMS)
    suggested = rows(
        db_engine,
        "SELECT v.solution_text FROM ticket_resolution_versions v "
        "JOIN ticket_resolutions r ON r.id = v.resolution_id WHERE r.external_id = 'RES-AI'",
    )
    assert [s["solution_text"] for s in suggested] == [AI_SUGGESTION]


@pytest.mark.req("FR-014", "FR-023", "FR-024", "IMP-06", "KB-04")
def test_a_claimed_approval_does_not_make_an_open_ticket_eligible(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, tickets_with_claims(status="In Progress"))

    assert scalar(db_engine, "SELECT count(*) FROM tickets WHERE is_search_eligible") == 0
    assert_all_imported_and_not_validated(db_engine, len(CLAIMS) + 2)


@pytest.mark.req("FR-014", "FR-023", "IMP-06")
def test_reimporting_a_claim_never_promotes_the_stored_resolution(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1", resolutions=[build_resolution("R")])])

    import_json(
        deps,
        tmp_path,
        [
            build_ticket(
                "INC-1",
                resolutions=[
                    build_resolution(
                        "R", solution="Texto nuevo", source_validation_status="confirmed"
                    )
                ],
            )
        ],
    )

    assert_all_imported_and_not_validated(db_engine, 1)
    assert scalar(db_engine, "SELECT count(*) FROM ticket_resolution_versions") == 2


# --- Restricción CHECK de la base de datos -------------------------------------------------


def _insert_resolution(engine: Engine, ticket_id: int, **values: Any) -> None:
    columns = {
        "ticket_id": ticket_id,
        "provenance": "imported",
        "validation_status": "not_validated_by_technician",
        "source_system": "demo",
        "external_id": "RES-X",
        "source_ordinal": None,
        "confirmed_by_user_id": None,
        "confirmed_at": None,
    } | values
    names = ", ".join(columns)
    placeholders = ", ".join(f":{name}" for name in columns)
    with engine.begin() as connection:
        connection.execute(
            text(f"INSERT INTO ticket_resolutions ({names}) VALUES ({placeholders})"), columns
        )


@pytest.fixture
def stored_ticket_id(deps: AppDependencies, tmp_path: Path) -> int:
    import_json(deps, tmp_path, [build_ticket("INC-1")])
    return int(scalar(deps.engine, "SELECT id FROM tickets"))


@pytest.mark.req("FR-014", "FR-023", "IMP-06", "US5-AS3")
@pytest.mark.parametrize(
    "values",
    [
        {"validation_status": "technician_confirmed"},
        {"confirmed_by_user_id": 7},
        {"confirmed_by_user_id": 7, "confirmed_at": CONFIRMED_AT},
        {"provenance": "technician_confirmed"},
        {"provenance": "technician_confirmed", "validation_status": "technician_confirmed"},
        {"provenance": "ai_suggestion"},
    ],
    ids=[
        "imported-with-confirmed-status",
        "imported-with-confirming-user",
        "imported-with-user-and-instant",
        "confirmed-provenance-with-imported-status",
        "confirmed-without-user-or-instant",
        "unknown-provenance",
    ],
)
def test_the_database_rejects_an_imported_resolution_presented_as_validated(
    deps: AppDependencies, stored_ticket_id: int, values: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError) as failure:
        _insert_resolution(deps.engine, stored_ticket_id, **values)

    assert CONSTRAINT in str(failure.value)


@pytest.mark.req("FR-014", "FR-023", "IMP-06")
def test_only_a_confirmed_resolution_with_user_and_instant_is_accepted(
    deps: AppDependencies, stored_ticket_id: int
) -> None:
    with Session(deps.engine) as session:
        ensure_user(session, 7)
        session.commit()
    _insert_resolution(
        deps.engine,
        stored_ticket_id,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        external_id=None,
        confirmed_by_user_id=7,
        confirmed_at=CONFIRMED_AT,
    )

    assert (
        scalar(
            deps.engine,
            "SELECT count(*) FROM ticket_resolutions WHERE provenance = 'technician_confirmed'",
        )
        == 1
    )
