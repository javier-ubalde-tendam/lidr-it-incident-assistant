"""`ResolutionService`: recuperación relacional de resoluciones por ID de ticket.

Texto, diagnóstico, procedencia, estado de validación, versión y lote de origen; confirmadas
primero; estados explícitos de ausencia; historial de versiones auditable; ninguna importada
aparece como confirmada (FR-036, FR-037; SC-010; MVP-05, KB-05; US4-AS4–AS6).
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.resolutions.service import ResolutionDraft
from incident_assistant.tickets.views import UserRef
from tests.support.auth import create_user
from tests.support.builders import (
    build_resolution,
    build_ticket,
    seed_confirmed_resolution,
)
from tests.support.importing import import_json
from tests.support.indexing import confirm_resolution
from tests.support.retrieval import ticket_id_of
from tests.support.scenarios import tickets_with_claims

pytestmark = pytest.mark.req("FR-036", "FR-037", "SC-010", "MVP-05", "KB-05")

IMPORTED_STATE = "not_validated_by_technician"
CONFIRMED_STATE = "technician_confirmed"


def resolutions_of(deps: AppDependencies, engine: Any, external_id: str) -> Any:
    return deps.resolution_service.get_ticket_resolutions(ticket_id_of(engine, external_id))


def test_imported_resolution_exposes_content_provenance_version_and_batch(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    report = import_json(
        deps,
        tmp_path,
        [
            build_ticket(
                "INC-1",
                resolutions=[
                    build_resolution(
                        "RES-1",
                        solution="Reparar la instalación de Office.",
                        diagnosis="Complemento incompatible",
                        notes="Verificado en remoto",
                    )
                ],
            )
        ],
    )

    lookup = resolutions_of(deps, db_engine, "INC-1")

    assert lookup.status == "found"
    assert (lookup.ticket_id, lookup.source_key) == (ticket_id_of(db_engine, "INC-1"), "demo:INC-1")
    (view,) = lookup.resolutions
    assert (view.provenance, view.validation_status) == ("imported", IMPORTED_STATE)
    assert view.solution_text == "Reparar la instalación de Office."
    assert (view.diagnosis, view.notes) == ("Complemento incompatible", "Verificado en remoto")
    assert view.version_no == 1
    assert (view.source_system, view.external_id, view.source_ordinal) == ("demo", "RES-1", None)
    assert view.source_validation_status == "approved"
    assert view.resolved_at_source == datetime(2025, 3, 2, 9, 0, tzinfo=UTC)
    assert view.resolved_by_source == "Service Desk L2"
    assert view.ingestion_job_id is not None and str(view.ingestion_job_id) == str(report.job_id)
    assert (view.confirmed_by_user_id, view.confirmed_at) == (None, None)


def test_imported_resolution_without_external_id_exposes_its_source_ordinal(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1", resolutions=[build_resolution(None)])])

    (view,) = resolutions_of(deps, db_engine, "INC-1").resolutions

    assert view.external_id is None and view.source_ordinal is not None


def test_confirmed_resolution_is_distinct_and_listed_first(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(
        deps,
        tmp_path,
        [
            build_ticket(
                "INC-1",
                resolutions=[
                    build_resolution("RES-B", solution="Importada B"),
                    build_resolution("RES-A", solution="Importada A"),
                ],
            )
        ],
    )
    confirm_resolution(deps, "INC-1")

    views = resolutions_of(deps, db_engine, "INC-1").resolutions

    assert [view.provenance for view in views] == [
        "technician_confirmed",
        "imported",
        "imported",
    ]
    confirmed = views[0]
    assert confirmed.validation_status == CONFIRMED_STATE
    assert confirmed.confirmed_by_user_id == 1 and confirmed.confirmed_at is not None
    assert confirmed.solution_text == "Solución confirmada por el técnico."
    assert (confirmed.source_system, confirmed.external_id, confirmed.ingestion_job_id) == (
        None,
        None,
        None,
    )
    assert [view.external_id for view in views[1:]] == ["RES-A", "RES-B"]
    assert all(view.validation_status == IMPORTED_STATE for view in views[1:])


# Adaptación autorizada A-01 (T039; 2026-12-02): el antiguo
# `test_most_recently_confirmed_resolution_comes_first` sembraba dos resoluciones confirmadas
# independientes en el mismo ticket, incompatible con FR-035 (una confirmada vigente por ticket; las
# correcciones son versiones). Se sustituye solo esa expectativa por las tres pruebas siguientes.


def test_a_second_independent_confirmed_resolution_is_rejected(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1")])
    with deps.session_factory.begin() as session:
        ticket = session.get(Ticket, ticket_id_of(db_engine, "INC-1"))
        assert ticket is not None
        seed_confirmed_resolution(session, ticket, solution_text="Primera confirmación")

    with pytest.raises(IntegrityError), deps.session_factory.begin() as session:
        ticket = session.get(Ticket, ticket_id_of(db_engine, "INC-1"))
        assert ticket is not None
        seed_confirmed_resolution(session, ticket, solution_text="Segunda confirmación")

    views = resolutions_of(deps, db_engine, "INC-1").resolutions
    assert [view.solution_text for view in views] == ["Primera confirmación"]


def test_a_correction_is_the_current_confirmed_version_and_still_comes_first(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(
        deps,
        tmp_path,
        [build_ticket("INC-1", resolutions=[build_resolution("RES-A", solution="Importada A")])],
    )
    ticket_id = ticket_id_of(db_engine, "INC-1")
    author = UserRef(create_user(deps), "Ana Técnica")
    deps.resolution_service.register_confirmed(
        ticket_id, ResolutionDraft("Primera confirmación"), author=author
    )
    deps.resolution_service.correct_confirmed(
        ticket_id,
        ResolutionDraft("Segunda confirmación"),
        expected_version_no=1,
        change_reason="Corrección del técnico",
        author=author,
    )

    views = resolutions_of(deps, db_engine, "INC-1").resolutions

    assert [(view.provenance, view.solution_text, view.version_no) for view in views] == [
        ("technician_confirmed", "Segunda confirmación", 2),
        ("imported", "Importada A", 1),
    ]
    assert views[1].validation_status == IMPORTED_STATE


def test_previous_confirmed_versions_remain_available_for_history_and_citations(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1")])
    ticket_id = ticket_id_of(db_engine, "INC-1")
    author = UserRef(create_user(deps), "Ana Técnica")
    written = deps.resolution_service.register_confirmed(
        ticket_id, ResolutionDraft("Primera confirmación"), author=author
    )
    deps.resolution_service.correct_confirmed(
        ticket_id,
        ResolutionDraft("Segunda confirmación"),
        expected_version_no=1,
        change_reason="Corrección del técnico",
        author=author,
    )
    resolution_id = written.resolution.resolution_id

    history = deps.resolution_service.get_resolution_history(resolution_id)
    first = deps.resolution_service.get_resolution_version(resolution_id, 1)

    assert [(v.version_no, v.is_current, v.solution_text) for v in history] == [
        (1, False, "Primera confirmación"),
        (2, True, "Segunda confirmación"),
    ]
    assert first is not None and first.superseded_at is not None
    assert first.solution_text == "Primera confirmación"


def test_ticket_without_resolutions_reports_explicit_absence(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1")])

    lookup = resolutions_of(deps, db_engine, "INC-1")

    assert lookup.status == "no_resolutions"
    assert lookup.resolutions == []
    assert (lookup.ticket_id, lookup.source_key) == (ticket_id_of(db_engine, "INC-1"), "demo:INC-1")


def test_unknown_ticket_reports_ticket_not_found(deps: AppDependencies) -> None:
    lookup = deps.resolution_service.get_ticket_resolutions(999_999)

    assert (lookup.status, lookup.ticket_id, lookup.source_key, lookup.resolutions) == (
        "ticket_not_found",
        None,
        None,
        [],
    )


def test_only_current_versions_are_listed_and_history_is_auditable(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    first = import_json(
        deps,
        tmp_path,
        [build_ticket("INC-1", resolutions=[build_resolution("RES-1", solution="Versión uno")])],
    )
    second = import_json(
        deps,
        tmp_path,
        [build_ticket("INC-1", resolutions=[build_resolution("RES-1", solution="Versión dos")])],
    )

    (view,) = resolutions_of(deps, db_engine, "INC-1").resolutions
    history = deps.resolution_service.get_resolution_history(view.resolution_id)

    assert (view.version_no, view.solution_text) == (2, "Versión dos")
    assert str(view.ingestion_job_id) == str(second.job_id)
    assert [(v.version_no, v.solution_text, v.is_current) for v in history] == [
        (1, "Versión uno", False),
        (2, "Versión dos", True),
    ]
    superseded, current = history
    assert superseded.superseded_at is not None
    assert str(superseded.created_by_job_id) == str(first.job_id)
    assert str(superseded.superseded_by_job_id) == str(second.job_id)
    assert (current.superseded_at, current.superseded_by_job_id) == (None, None)


def test_history_of_an_unknown_resolution_is_empty(deps: AppDependencies) -> None:
    assert deps.resolution_service.get_resolution_history(999_999) == []


def test_no_imported_resolution_is_ever_presented_as_confirmed(
    deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, tickets_with_claims())

    for external_id in ("INC-1", "INC-2"):
        views = resolutions_of(deps, db_engine, external_id).resolutions
        assert views
        assert {(v.provenance, v.validation_status) for v in views} == {
            ("imported", IMPORTED_STATE)
        }
        assert all(v.confirmed_by_user_id is None and v.confirmed_at is None for v in views)
