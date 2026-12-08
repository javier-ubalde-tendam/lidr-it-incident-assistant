"""`ResolutionService`: alta y corrección de resoluciones confirmadas (T040; data-model §5, §6.3).

PostgreSQL real y **sin proveedores simulados** (CO1): `EMBEDDING_PROVIDER=none` ⇒ `disabled`; un
cliente `OpenAI` real contra un puerto cerrado ⇒ resolución persistida y `pending`; con un estado de
índice sembrado por SQL y el texto indexable sin cambios ⇒ `unchanged` sin intentos al proveedor.
La creación efectiva de unidades con embeddings reales se verifica en T045.
"""

import ast
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.resolutions import service as service_module
from incident_assistant.resolutions.service import (
    ConfirmedResolutionExists,
    InvalidResolution,
    ResolutionDraft,
    ResolutionNotFound,
    VersionConflict,
)
from incident_assistant.tickets.views import UserRef
from tests.support.auth import create_user, rendered_logs
from tests.support.builders import build_resolution, build_ticket
from tests.support.confirmed_resolutions import (
    SECRET,
    SECRET_VALUE,
    confirmed_rows,
    index_documents,
    seed_index_state,
    ticket_state,
    unreachable_embedding_provider,
)
from tests.support.importing import import_json
from tests.support.retrieval import ticket_id_of

pytestmark = pytest.mark.req(
    "002:FR-033", "002:FR-034", "002:FR-035", "002:FR-036", "002:FR-037", "KB-01", "KB-06"
)

MAX_TEXT = 20_000


def draft(**fields: Any) -> ResolutionDraft:
    values: dict[str, Any] = {
        "solution_text": "Reinstalar el cliente VPN y renovar el certificado.",
        "diagnosis": None,
        "steps_text": None,
        "references_text": None,
    }
    return ResolutionDraft(**(values | fields))


def author_of(deps: AppDependencies, username: str = "ana.tecnica") -> UserRef:
    return UserRef(create_user(deps, username, display_name=f"Técnico {username}"), "x")


def open_ticket(deps: AppDependencies, tmp_path: Path, external_id: str = "INC-OPEN") -> int:
    import_json(deps, tmp_path, [build_ticket(external_id, status="New")])
    return ticket_id_of(deps.engine, external_id)


def resolved_ticket(deps: AppDependencies, tmp_path: Path, external_id: str = "INC-DONE") -> int:
    import_json(
        deps,
        tmp_path,
        [
            build_ticket(
                external_id,
                status="Resolved",
                summary="Resumen original del caso.",
                resolutions=[build_resolution("RES-1", solution="Reiniciar el servicio.")],
            )
        ],
    )
    return ticket_id_of(deps.engine, external_id)


@pytest.fixture
def unreachable_deps(make_deps: Callable[..., Any]) -> AppDependencies:
    deps: AppDependencies = make_deps(unreachable_embedding_provider())
    return deps


# --- Alta ------------------------------------------------------------------------------------


def test_register_persists_version_1_with_author_and_disabled_indexing(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)

    result = deps.resolution_service.register_confirmed(
        ticket_id,
        draft(diagnosis="Certificado caducado", steps_text="1. Renovar", references_text="KB-1"),
        author=author,
    )

    resolution = result.resolution
    assert (resolution.provenance, resolution.validation_status) == (
        "technician_confirmed",
        "technician_confirmed",
    )
    assert resolution.ticket_id == ticket_id and resolution.current_version_no == 1
    (version,) = resolution.versions
    assert (version.version_no, version.is_current, version.change_reason) == (1, True, None)
    assert (version.diagnosis, version.steps_text, version.references_text) == (
        "Certificado caducado",
        "1. Renovar",
        "KB-1",
    )
    assert version.created_by is not None and version.created_by.id == author.id
    assert resolution.confirmed_by.id == author.id
    assert (result.indexing.status, result.indexing.eligible, result.indexing.code) == (
        "disabled",
        True,
        None,
    )
    (row,) = confirmed_rows(deps.engine)
    assert row["created_by_user_id"] == author.id and row["confirmed_by_user_id"] == author.id


def test_an_open_ticket_becomes_eligible_without_changing_its_status(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    before = ticket_state(deps.engine, ticket_id)
    assert before["is_search_eligible"] is False

    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author_of(deps))

    after = ticket_state(deps.engine, ticket_id)
    assert after["is_search_eligible"] is True
    assert {k: v for k, v in after.items() if k != "is_search_eligible"} == {
        k: v for k, v in before.items() if k != "is_search_eligible"
    }


def test_secrets_are_masked_in_every_field(deps: AppDependencies, tmp_path: Path) -> None:
    ticket_id = open_ticket(deps, tmp_path)

    result = deps.resolution_service.register_confirmed(
        ticket_id,
        draft(
            solution_text=f"Cambiar {SECRET}",
            diagnosis=f"Fuga {SECRET}",
            steps_text=f"Paso {SECRET}",
            references_text=f"Ref {SECRET}",
        ),
        author=author_of(deps),
    )

    (row,) = confirmed_rows(deps.engine)
    for field in ("solution_text", "diagnosis", "steps_text", "references_text"):
        assert SECRET_VALUE not in str(row[field])
        assert SECRET_VALUE not in str(getattr(result.resolution.versions[0], field))


@pytest.mark.parametrize(
    ("fields", "field", "code"),
    [
        ({"solution_text": ""}, "solution_text", "required"),
        ({"solution_text": "   \n "}, "solution_text", "required"),
        ({"solution_text": "x" * (MAX_TEXT + 1)}, "solution_text", "too_long"),
        ({"diagnosis": "x" * (MAX_TEXT + 1)}, "diagnosis", "too_long"),
        ({"steps_text": "x" * (MAX_TEXT + 1)}, "steps_text", "too_long"),
        ({"references_text": "x" * (MAX_TEXT + 1)}, "references_text", "too_long"),
    ],
    ids=["empty", "blank", "solution-long", "diagnosis-long", "steps-long", "references-long"],
)
def test_invalid_drafts_are_rejected_without_persisting_anything(
    deps: AppDependencies, tmp_path: Path, fields: dict[str, Any], field: str, code: str
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    before = ticket_state(deps.engine, ticket_id)

    with pytest.raises(InvalidResolution) as error:
        deps.resolution_service.register_confirmed(
            ticket_id, draft(**fields), author=author_of(deps)
        )

    assert (error.value.field, error.value.code) == (field, code)
    assert confirmed_rows(deps.engine) == []
    assert ticket_state(deps.engine, ticket_id) == before


def test_blank_optional_fields_are_stored_as_null_and_limits_are_inclusive(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)

    deps.resolution_service.register_confirmed(
        ticket_id,
        draft(solution_text="x" * MAX_TEXT, diagnosis="  ", steps_text="", references_text=None),
        author=author_of(deps),
    )

    (row,) = confirmed_rows(deps.engine)
    assert len(row["solution_text"]) == MAX_TEXT
    assert (row["diagnosis"], row["steps_text"], row["references_text"]) == (None, None, None)


def test_a_second_registration_is_rejected_and_names_the_existing_resolution(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)
    first = deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)

    with pytest.raises(ConfirmedResolutionExists) as error:
        deps.resolution_service.register_confirmed(
            ticket_id, draft(solution_text="Otra"), author=author
        )

    assert error.value.resolution_id == first.resolution.resolution_id
    assert len(confirmed_rows(deps.engine)) == 1


def test_register_on_an_unknown_ticket_raises_ticket_not_found(deps: AppDependencies) -> None:
    with pytest.raises(TicketNotFound):
        deps.resolution_service.register_confirmed(999_999, draft(), author=author_of(deps))


# --- Corrección ------------------------------------------------------------------------------


def test_correction_creates_a_new_current_version_and_keeps_the_previous(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    first_author, corrector = author_of(deps), author_of(deps, "luis.tecnico")
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=first_author)

    result = deps.resolution_service.correct_confirmed(
        ticket_id,
        draft(solution_text="Renovar el certificado y reiniciar.", steps_text="1. Reiniciar"),
        expected_version_no=1,
        change_reason=f"Faltaba el reinicio. {SECRET}",
        author=corrector,
    )

    resolution = result.resolution
    assert resolution.current_version_no == 2
    current, previous = resolution.versions
    assert (current.version_no, current.is_current, current.superseded_at) == (2, True, None)
    assert current.created_by is not None and current.created_by.id == corrector.id
    assert current.change_reason is not None and SECRET_VALUE not in current.change_reason
    assert (previous.version_no, previous.is_current) == (1, False)
    assert previous.superseded_at is not None
    assert previous.solution_text == draft().solution_text
    assert resolution.confirmed_by.id == first_author.id
    history = deps.resolution_service.get_resolution_history(resolution.resolution_id)
    assert [(v.version_no, v.is_current) for v in history] == [(1, False), (2, True)]
    assert history[1].change_reason == current.change_reason
    v1 = deps.resolution_service.get_resolution_version(resolution.resolution_id, 1)
    assert v1 is not None and v1.solution_text == draft().solution_text
    lookup = deps.resolution_service.get_ticket_resolutions(ticket_id)
    assert [(v.version_no, v.steps_text) for v in lookup.resolutions] == [(2, "1. Reiniciar")]


@pytest.mark.parametrize("reason", [None, "", "   "], ids=["none", "empty", "blank"])
def test_correction_requires_a_change_reason(
    deps: AppDependencies, tmp_path: Path, reason: str | None
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)
    before = confirmed_rows(deps.engine)

    with pytest.raises(InvalidResolution) as error:
        deps.resolution_service.correct_confirmed(
            ticket_id, draft(), expected_version_no=1, change_reason=reason, author=author
        )

    assert (error.value.field, error.value.code) == ("change_reason", "required")
    assert confirmed_rows(deps.engine) == before


def test_change_reason_is_limited_to_500_characters(deps: AppDependencies, tmp_path: Path) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)

    with pytest.raises(InvalidResolution) as error:
        deps.resolution_service.correct_confirmed(
            ticket_id, draft(), expected_version_no=1, change_reason="x" * 501, author=author
        )

    assert (error.value.field, error.value.code) == ("change_reason", "too_long")


def test_a_stale_expected_version_is_a_conflict_and_changes_nothing(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)
    deps.resolution_service.correct_confirmed(
        ticket_id, draft(), expected_version_no=1, change_reason="Primera", author=author
    )
    before = confirmed_rows(deps.engine)

    with pytest.raises(VersionConflict) as error:
        deps.resolution_service.correct_confirmed(
            ticket_id, draft(), expected_version_no=1, change_reason="Tardía", author=author
        )

    assert error.value.current_version_no == 2
    assert confirmed_rows(deps.engine) == before


def test_correcting_or_reading_without_a_confirmed_resolution_is_not_found(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = resolved_ticket(deps, tmp_path)

    with pytest.raises(ResolutionNotFound):
        deps.resolution_service.correct_confirmed(
            ticket_id, draft(), expected_version_no=1, change_reason="x", author=author_of(deps)
        )
    with pytest.raises(ResolutionNotFound):
        deps.resolution_service.get_confirmed(ticket_id)
    with pytest.raises(TicketNotFound):
        deps.resolution_service.get_confirmed(999_999)


def test_get_confirmed_lists_every_version_current_first(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = open_ticket(deps, tmp_path)
    author = author_of(deps)
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)
    for expected in (1, 2):
        deps.resolution_service.correct_confirmed(
            ticket_id,
            draft(solution_text=f"Versión {expected + 1}"),
            expected_version_no=expected,
            change_reason=f"Corrección {expected}",
            author=author,
        )

    view = deps.resolution_service.get_confirmed(ticket_id)

    assert [v.version_no for v in view.versions] == [3, 2, 1]
    assert [v.is_current for v in view.versions] == [True, False, False]


# --- Indexación selectiva tras el commit -----------------------------------------------------


def test_an_unreachable_provider_keeps_the_resolution_and_reports_pending(
    unreachable_deps: AppDependencies, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    deps = unreachable_deps
    ticket_id = open_ticket(deps, tmp_path)

    with caplog.at_level(logging.INFO):
        result = deps.resolution_service.register_confirmed(
            ticket_id, draft(), author=author_of(deps)
        )

    assert result.indexing.status == "pending" and result.indexing.eligible is True
    assert result.indexing.code is not None
    assert len(confirmed_rows(deps.engine)) == 1
    assert ticket_state(deps.engine, ticket_id)["is_search_eligible"] is True
    assert {row["status"] for row in index_documents(deps.engine, ticket_id)} <= {
        "pending",
        "failed",
    }
    assert deps.embedding_service.count_pending() == 1
    assert "llm_call" not in rendered_logs(caplog.records)


def test_unchanged_indexable_text_needs_no_provider_call(
    unreachable_deps: AppDependencies, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    deps = unreachable_deps
    ticket_id = resolved_ticket(deps, tmp_path)
    seed_index_state(deps, ticket_id)
    author = author_of(deps)

    with caplog.at_level(logging.INFO):
        registered = deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)
        corrected = deps.resolution_service.correct_confirmed(
            ticket_id,
            draft(solution_text="Otra redacción"),
            expected_version_no=1,
            change_reason="Aclarar",
            author=author,
        )

    # Con el proveedor inalcanzable, cualquier intento habría dejado la indexación `pending`.
    assert registered.indexing.status == "unchanged"
    assert corrected.indexing.status == "unchanged"
    assert {row["status"] for row in index_documents(deps.engine, ticket_id)} == {"indexed"}
    logs = rendered_logs(caplog.records)
    assert "embedding_call" not in logs and "llm_call" not in logs


# --- Preservación e independencia de capas de IA ---------------------------------------------


def test_reimport_preserves_confirmed_resolutions_and_versions(
    deps: AppDependencies, tmp_path: Path
) -> None:
    ticket_id = resolved_ticket(deps, tmp_path)
    author = author_of(deps)
    deps.resolution_service.register_confirmed(ticket_id, draft(), author=author)
    deps.resolution_service.correct_confirmed(
        ticket_id,
        draft(solution_text="v2"),
        expected_version_no=1,
        change_reason="r",
        author=author,
    )
    before = confirmed_rows(deps.engine)

    import_json(
        deps,
        tmp_path,
        [
            build_ticket(
                "INC-DONE",
                status="Resolved",
                summary="Resumen original del caso.",
                description="Descripción cambiada en origen.",
                resolutions=[build_resolution("RES-1", solution="Reiniciar el servicio.")],
            )
        ],
    )

    assert confirmed_rows(deps.engine) == before
    with deps.session_factory() as session:
        ticket = session.execute(select(Ticket).where(Ticket.id == ticket_id)).scalar_one()
        assert ticket.description == "Descripción cambiada en origen."
        assert ticket.is_search_eligible is True


def test_the_resolution_service_does_not_depend_on_ai_layers() -> None:
    tree = ast.parse(Path(service_module.__file__).read_text("utf-8"))
    imported = {
        node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }

    forbidden = ("agents", "tools", "orchestration", "llm")
    assert not {
        name for name in imported if any(f"incident_assistant.{part}" in name for part in forbidden)
    }
