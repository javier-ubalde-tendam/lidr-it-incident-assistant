"""Lectura de una versión exacta de una resolución, vigente o histórica (T023; FR-021, KB-06).

Garantiza la trazabilidad de las citas del Investigador: se muestra la versión citada aunque la
vigente haya cambiado. Desde la migración 0005 (T039) las vistas leen sus campos nuevos, que en
las resoluciones importadas son nulos.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.resolutions import TicketResolutionVersion
from incident_assistant.resolutions.views import ResolutionVersionView, ResolutionView
from tests.support.builders import seed_imported_resolution, seed_ticket
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req("002:FR-021", "002:FR-023", "KB-06", "002:R-15")

SUPERSEDED_AT = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
FUTURE_FIELDS = {
    "steps_text": None,
    "references_text": None,
    "created_by_user_id": None,
    "change_reason": None,
}


def add_versions(session: Session, resolution_id: int, *texts: str) -> list[int]:
    """Versiones 1..n; solo la última es vigente (las anteriores, sustituidas)."""
    ids: list[int] = []
    for number, solution in enumerate(texts, start=1):
        is_current = number == len(texts)
        version = TicketResolutionVersion(
            resolution_id=resolution_id,
            version_no=number,
            solution_text=solution,
            diagnosis=f"diagnóstico {number}",
            notes=f"nota {number}",
            content_hash=f"{number:064d}",
            is_current=is_current,
            superseded_at=None if is_current else SUPERSEDED_AT,
            source_validation_status="synthetic_unreviewed",
        )
        session.add(version)
        session.flush()
        ids.append(version.id)
    return ids


class Seeded:
    def __init__(self, session: Session) -> None:
        ticket = seed_ticket(session, "INC0000010")
        resolution = seed_imported_resolution(session, ticket, external_id="RES-10")
        session.execute(
            text("DELETE FROM ticket_resolution_versions WHERE resolution_id = :id"),
            {"id": resolution.id},
        )
        self.ticket_id = ticket.id
        self.resolution_id = resolution.id
        self.version_ids = add_versions(
            session, resolution.id, "Primera solución", "Segunda solución"
        )
        session.commit()


@pytest.fixture
def seeded(deps: AppDependencies, db_engine: Engine) -> Seeded:
    with Session(db_engine) as session:
        return Seeded(session)


def test_the_current_version_is_returned_by_its_number(
    deps: AppDependencies, seeded: Seeded
) -> None:
    version = deps.resolution_service.get_resolution_version(seeded.resolution_id, 2)

    assert version is not None
    assert (version.resolution_id, version.version_no, version.is_current) == (
        seeded.resolution_id,
        2,
        True,
    )
    assert version.solution_text == "Segunda solución"
    assert version.version_id == seeded.version_ids[1]
    assert version.superseded_at is None


def test_a_superseded_version_is_returned_with_its_own_content(
    deps: AppDependencies, seeded: Seeded
) -> None:
    version = deps.resolution_service.get_resolution_version(seeded.resolution_id, 1)

    assert version is not None
    assert version.solution_text == "Primera solución"
    assert (version.diagnosis, version.notes) == ("diagnóstico 1", "nota 1")
    assert version.is_current is False
    assert version.superseded_at == SUPERSEDED_AT
    assert version.version_id == seeded.version_ids[0]
    assert version.version_id != seeded.version_ids[1]


def test_an_unknown_resolution_or_version_returns_nothing(
    deps: AppDependencies, seeded: Seeded
) -> None:
    service = deps.resolution_service

    assert service.get_resolution_version(seeded.resolution_id, 3) is None
    assert service.get_resolution_version(seeded.resolution_id, 0) is None
    assert service.get_resolution_version(999_999, 1) is None


def test_the_version_is_scoped_to_its_resolution(
    deps: AppDependencies, seeded: Seeded, db_engine: Engine
) -> None:
    with Session(db_engine) as session:
        other_ticket = seed_ticket(session, "INC0000011")
        other = seed_imported_resolution(session, other_ticket, external_id="RES-11")
        session.commit()
        other_id = other.id

    assert deps.resolution_service.get_resolution_version(other_id, 1) is not None
    assert deps.resolution_service.get_resolution_version(other_id, 2) is None


def test_exact_version_and_current_lookup_expose_the_same_version_id(
    deps: AppDependencies, seeded: Seeded
) -> None:
    lookup = deps.resolution_service.get_ticket_resolutions(seeded.ticket_id)
    [current] = lookup.resolutions
    exact = deps.resolution_service.get_resolution_version(
        current.resolution_id, current.version_no
    )

    assert current.version_id == seeded.version_ids[1]
    assert exact is not None and exact.version_id == current.version_id


def test_the_history_exposes_the_version_id_of_every_version(
    deps: AppDependencies, seeded: Seeded
) -> None:
    history = deps.resolution_service.get_resolution_history(seeded.resolution_id)

    assert [(v.version_no, v.version_id) for v in history] == [
        (1, seeded.version_ids[0]),
        (2, seeded.version_ids[1]),
    ]


@pytest.mark.parametrize("view_type", [ResolutionView, ResolutionVersionView])
def test_future_fields_keep_their_defaults_until_migration_0005(
    deps: AppDependencies, seeded: Seeded, view_type: type
) -> None:
    lookup = deps.resolution_service.get_ticket_resolutions(seeded.ticket_id)
    exact = deps.resolution_service.get_resolution_version(seeded.resolution_id, 1)
    view: Any = lookup.resolutions[0] if view_type is ResolutionView else exact

    assert isinstance(view, view_type)
    for name, default in FUTURE_FIELDS.items():
        assert getattr(view, name) == default


def test_synthetic_origin_stays_recoverable_from_the_existing_mechanisms(
    deps: AppDependencies, seeded: Seeded
) -> None:
    [current] = deps.resolution_service.get_ticket_resolutions(seeded.ticket_id).resolutions
    historical = deps.resolution_service.get_resolution_version(seeded.resolution_id, 1)

    assert (current.provenance, current.validation_status) == (
        "imported",
        "not_validated_by_technician",
    )
    assert current.source_validation_status == "synthetic_unreviewed"
    assert historical is not None
    assert historical.source_validation_status == "synthetic_unreviewed"


def test_the_lookup_is_read_only_and_reads_the_columns_of_migration_0005(
    deps: AppDependencies, seeded: Seeded
) -> None:
    # T039: las vistas ampliadas en T023 pasan a rellenar los campos de 0005 (antes no se leían).
    with captured_sql(deps.engine) as statements:
        version = deps.resolution_service.get_resolution_version(seeded.resolution_id, 1)

    assert statements
    assert all(statement.lstrip().startswith("select") for statement in statements)
    sql = " ".join(statements)
    for column in ("steps_text", "references_text", "created_by_user_id", "change_reason"):
        assert column in sql
        assert version is not None and getattr(version, column) is None  # importada


def test_the_resolution_content_and_provenance_are_not_modified(
    deps: AppDependencies, seeded: Seeded, db_engine: Engine
) -> None:
    query = (
        "SELECT r.provenance, r.validation_status, v.id, v.version_no, v.solution_text, "
        "v.content_hash, v.is_current, v.source_validation_status "
        "FROM ticket_resolutions r JOIN ticket_resolution_versions v ON v.resolution_id = r.id "
        "ORDER BY v.id"
    )
    with db_engine.connect() as connection:
        before = connection.execute(text(query)).all()

    deps.resolution_service.get_resolution_version(seeded.resolution_id, 1)
    deps.resolution_service.get_ticket_resolutions(seeded.ticket_id)
    deps.resolution_service.get_resolution_history(seeded.resolution_id)

    with db_engine.connect() as connection:
        assert connection.execute(text(query)).all() == before
