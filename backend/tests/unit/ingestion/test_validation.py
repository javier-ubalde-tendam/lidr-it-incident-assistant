from collections.abc import Collection, Set
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from incident_assistant.domain.enums import TicketStatus
from incident_assistant.ingestion.issues import Entity, FileRole, ImportIssue, StructuralError
from incident_assistant.ingestion.readers.base import RawBatch, ReadRequest
from incident_assistant.ingestion.readers.csv_reader import CsvBatchReader
from incident_assistant.ingestion.readers.json_reader import JsonBatchReader
from incident_assistant.ingestion.records import SourceKey
from incident_assistant.ingestion.validation import BatchValidator, ValidatedBatch
from incident_assistant.protection.protector import DataProtector
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRETS,
    build_history_entry,
    build_resolution,
    build_ticket,
)
from tests.unit.ingestion.helpers import (
    MAX_FILE_BYTES,
    json_request,
    read_csv_tickets,
    read_json_tickets,
    write_json,
)

PROTECTOR = DataProtector()


def validate(
    raw: RawBatch,
    *,
    param: str | None = None,
    stored: Collection[SourceKey] = (),
    timezone: str = "UTC",
    max_records: int = 10_000,
) -> ValidatedBatch:
    def find_stored(keys: Collection[SourceKey]) -> Set[SourceKey]:
        return {key for key in keys if key in stored}

    validator = BatchValidator(
        PROTECTOR, default_timezone=ZoneInfo(timezone), max_records=max_records
    )
    return validator.validate(raw, source_system_param=param, find_stored_tickets=find_stored)


def issues_of(result: ValidatedBatch, code: str) -> list[ImportIssue]:
    return [issue for issue in result.issues if issue.code == code]


def codes(result: ValidatedBatch) -> list[tuple[str, str, int | None, str | None]]:
    return [(i.code, i.entity.value, i.position, i.field) for i in result.issues]


def validate_json(tmp_path: Path, tickets: list[dict[str, Any]], **kwargs: Any) -> ValidatedBatch:
    return validate(read_json_tickets(tmp_path, tickets), **kwargs)


# --- Tickets válidos y normalización ----------------------------------------------------------


@pytest.mark.req("FR-016", "FR-006", "IMP-04")
def test_valid_ticket_is_normalized(tmp_path: Path) -> None:
    ticket = build_ticket(
        "  INC1  ",
        status="Resuelto",
        summary="  ",
        category=" Software ",
        opened_at="2025-03-01 08:15:00",
        resolved_at="2025-03-02T09:00:00+01:00",
        closed_at=None,
    )

    result = validate_json(tmp_path, [ticket])

    assert result.issues == ()
    [valid] = result.tickets
    assert valid.key == SourceKey("demo", "INC1")
    assert str(valid.key) == "demo:INC1"
    assert valid.status is TicketStatus.RESOLVED
    assert valid.source_status == "Resuelto"
    assert valid.summary is None
    assert valid.category == "Software"
    assert valid.opened_at == datetime(2025, 3, 1, 8, 15, tzinfo=UTC)
    assert valid.resolved_at == datetime(2025, 3, 2, 8, 0, tzinfo=UTC)
    assert valid.closed_at is None
    assert (result.read.tickets, result.rejected.tickets) == (1, 0)


@pytest.mark.req("FR-016", "IMP-04")
def test_naive_dates_use_the_default_timezone(tmp_path: Path) -> None:
    result = validate_json(
        tmp_path, [build_ticket(opened_at="2025-07-01 10:00:00")], timezone="Europe/Madrid"
    )

    assert result.tickets[0].opened_at == datetime(2025, 7, 1, 8, 0, tzinfo=UTC)


@pytest.mark.req("FR-008", "FR-009")
def test_fingerprint_is_stable_and_sensitive_to_real_changes(tmp_path: Path) -> None:
    base = build_ticket("INC1", description="Línea 1\nLínea 2")
    same_text_other_eol = build_ticket("INC1", description="  Línea 1\r\nLínea 2  ")
    changed = build_ticket("INC1", description="Línea 1\nLínea 3")
    priority = build_ticket("INC1", description="Línea 1\nLínea 2", priority="1 - Critical")

    fingerprints = [
        validate_json(tmp_path, [ticket]).tickets[0].source_fingerprint
        for ticket in (base, same_text_other_eol, changed, priority)
    ]

    assert fingerprints[0] == fingerprints[1]
    assert len({fingerprints[0], fingerprints[2], fingerprints[3]}) == 3


# --- Rechazo por campo -----------------------------------------------------------------------


@pytest.mark.req("FR-016", "FR-017", "IMP-04")
@pytest.mark.parametrize("field", ["external_id", "short_description", "description", "status"])
@pytest.mark.parametrize("blank", [None, "", "   "])
def test_missing_required_fields_reject_only_that_ticket(
    tmp_path: Path, field: str, blank: str | None
) -> None:
    broken = build_ticket("INC1") | {field: blank}
    result = validate_json(tmp_path, [broken, build_ticket("INC2")])

    assert [t.key.external_id for t in result.tickets] == ["INC2"]
    assert codes(result) == [("missing_required_field", "ticket", 1, field)]
    assert result.rejected.tickets == 1
    assert result.issues[0].file_role is FileRole.BATCH


@pytest.mark.req("FR-016", "FR-017")
@pytest.mark.parametrize(
    ("overrides", "code", "field"),
    [
        ({"short_description": "x" * 1001}, "field_too_long", "short_description"),
        ({"external_id": "x" * 129}, "field_too_long", "external_id"),
        ({"description": 12345}, "invalid_type", "description"),
        ({"opened_at": "ayer por la tarde"}, "invalid_datetime", "opened_at"),
        ({"closed_at": "2025-13-45 10:00:00"}, "invalid_datetime", "closed_at"),
        ({"resolved_at": 20250301}, "invalid_datetime", "resolved_at"),
        ({"status": "Quizás"}, "unknown_status", "status"),
        ({"source_system": "con espacios"}, "invalid_source_system", "source_system"),
    ],
)
def test_invalid_values_are_rejected_with_code_and_field(
    tmp_path: Path, overrides: dict[str, Any], code: str, field: str
) -> None:
    result = validate_json(tmp_path, [build_ticket("INC1") | overrides])

    assert result.tickets == ()
    assert (code, "ticket", 1, field) in codes(result)


@pytest.mark.req("FR-020")
def test_messages_never_contain_record_values(tmp_path: Path) -> None:
    distinctive = "VALOR-DISTINTIVO-9f3a"
    tickets = [
        build_ticket(f"INC-{distinctive}", status=distinctive, opened_at=distinctive),
        build_ticket("INC2", description=12345, short_description=distinctive * 100),
    ]

    result = validate_json(tmp_path, tickets)

    assert result.issues
    for issue in result.issues:
        assert distinctive not in issue.message
        assert distinctive not in (issue.field or "")


@pytest.mark.req("FR-002a", "FR-006")
def test_source_system_resolution_order(tmp_path: Path) -> None:
    from_record = build_ticket("A") | {"source_system": "propio"}
    raw = read_json_tickets(tmp_path, [from_record, build_ticket("B")], source_system="raiz")
    no_root = read_json_tickets(tmp_path, [build_ticket("C")], source_system=None)

    with_root = validate(raw, param="parametro")
    with_param = validate(no_root, param="parametro")
    without_any = validate(no_root)
    invalid_param = validate(no_root, param="no válido!")

    assert [str(t.key) for t in with_root.tickets] == ["propio:A", "raiz:B"]
    assert [str(t.key) for t in with_param.tickets] == ["parametro:C"]
    assert codes(without_any) == [("source_system_missing", "ticket", 1, "source_system")]
    assert codes(invalid_param) == [("invalid_source_system", "ticket", 1, "source_system")]


@pytest.mark.req("FR-016")
def test_unknown_fields_warn_once_per_file_and_field(tmp_path: Path) -> None:
    tickets = [
        build_ticket("INC1") | {"campo_extra": "x"},
        build_ticket("INC2") | {"campo_extra": "y", "otro": "z"},
    ]

    result = validate_json(tmp_path, tickets)

    assert len(result.tickets) == 2
    unknown = issues_of(result, "unknown_field")
    assert sorted(issue.field or "" for issue in unknown) == ["campo_extra", "otro"]
    assert all(
        issue.severity.value == "warning" and issue.entity is Entity.FILE for issue in unknown
    )
    assert result.rejected.tickets == 0


# --- Claves duplicadas -----------------------------------------------------------------------


@pytest.mark.req("FR-017a", "IMP-03", "IMP-04")
def test_duplicate_ticket_key_rejects_all_appearances_and_their_children(tmp_path: Path) -> None:
    tickets = [
        build_ticket("DUP", history=[build_history_entry("J-1")]),
        build_ticket("OK"),
        build_ticket("DUP", description="Otra descripción", resolutions=[build_resolution("R1")]),
    ]

    result = validate_json(tmp_path, tickets)

    assert [t.key.external_id for t in result.tickets] == ["OK"]
    assert [(i.position, i.source_key) for i in issues_of(result, "duplicate_ticket_key")] == [
        (1, "demo:DUP"),
        (3, "demo:DUP"),
    ]
    assert {i.entity for i in issues_of(result, "parent_ticket_rejected")} == {
        Entity.HISTORY,
        Entity.RESOLUTION,
    }
    assert (result.rejected.tickets, result.rejected.history, result.rejected.resolutions) == (
        2,
        1,
        1,
    )


# --- Hijos ------------------------------------------------------------------------------------


@pytest.mark.req("FR-017", "IMP-04")
def test_rejected_ticket_drags_its_children_but_invalid_child_does_not_drag_ticket(
    tmp_path: Path,
) -> None:
    tickets = [
        build_ticket("BAD", status="Quizás", history=[build_history_entry("J-1")]),
        build_ticket(
            "GOOD",
            history=[
                build_history_entry("J-2"),
                build_history_entry("J-3", entry_at="nunca"),
                build_history_entry("J-4", entry_type="otro"),
                build_history_entry("J-5", content=""),
            ],
            resolutions=[build_resolution("R-1", solution=" ")],
        ),
    ]

    result = validate_json(tmp_path, tickets)

    [good] = result.tickets
    assert [h.external_id for h in good.history] == ["J-2"]
    assert good.resolutions == ()
    found = {(i.code, i.entity.value, i.position, i.source_key, i.field) for i in result.issues}
    assert ("unknown_status", "ticket", 1, "demo:BAD", "status") in found
    assert ("parent_ticket_rejected", "history", 1, "demo:BAD", None) in found
    assert ("invalid_datetime", "history", 2, "demo:GOOD", "entry_at") in found
    assert ("invalid_entry_type", "history", 3, "demo:GOOD", "entry_type") in found
    assert ("missing_required_field", "history", 4, "demo:GOOD", "content") in found
    assert ("missing_required_field", "resolution", 1, "demo:GOOD", "solution") in found
    assert (result.rejected.tickets, result.rejected.history, result.rejected.resolutions) == (
        1,
        4,
        1,
    )
    assert (result.read.tickets, result.read.history, result.read.resolutions) == (2, 5, 1)


@pytest.mark.req("FR-002b", "IMP-04")
def test_csv_children_must_reference_a_ticket_in_the_batch_or_stored(tmp_path: Path) -> None:
    extra_history = tmp_path / "extra-history.csv"
    extra_history.write_text(
        "source_system,ticket_external_id,entry_at,content\n"
        "demo,STORED,2025-03-05T10:00:00Z,Nota sobre ticket almacenado\n"
        "demo,GHOST,2025-03-05T10:00:00Z,Nota sobre ticket inexistente\n"
        "demo,IN-BATCH,2025-03-06T10:00:00Z,Nota sobre ticket del lote\n",
        encoding="utf-8",
    )
    tickets_only = tmp_path / "only-tickets.csv"
    tickets_only.write_text(
        "source_system,external_id,short_description,description,status\n"
        "demo,IN-BATCH,t,d,Resolved\n",
        encoding="utf-8",
    )
    raw = CsvBatchReader().read(
        ReadRequest(
            tickets_file=tickets_only,
            history_file=extra_history,
            resolutions_file=None,
            max_file_bytes=MAX_FILE_BYTES,
        )
    )

    result = validate(raw, stored={SourceKey("demo", "STORED")})

    assert [h.content for h in result.tickets[0].history] == ["Nota sobre ticket del lote"]
    [child_only] = result.child_only
    assert child_only.key == SourceKey("demo", "STORED")
    assert [h.content for h in child_only.history] == ["Nota sobre ticket almacenado"]
    assert [(i.code, i.position, i.source_key) for i in result.issues] == [
        ("orphan_child_record", 2, "demo:GHOST")
    ]
    assert result.rejected.history == 1


@pytest.mark.req("FR-002b", "FR-016")
def test_csv_child_without_ticket_reference_is_rejected(tmp_path: Path) -> None:
    tickets_only = tmp_path / "t.csv"
    tickets_only.write_text(
        "external_id,short_description,description,status\nA,t,d,Resolved\n", encoding="utf-8"
    )
    history = tmp_path / "h.csv"
    history.write_text(
        "ticket_external_id,entry_at,content\n"
        ",2025-03-05T10:00:00Z,Sin ticket\n"
        "A,2025-03-05T10:00:00Z,Sin sistema\n",
        encoding="utf-8",
    )
    raw = CsvBatchReader().read(
        ReadRequest(
            tickets_file=tickets_only,
            history_file=history,
            resolutions_file=None,
            max_file_bytes=MAX_FILE_BYTES,
        )
    )

    result = validate(raw, param="demo")

    assert [(i.code, i.entity.value, i.position, i.field) for i in result.issues] == [
        ("missing_required_field", "history", 1, "ticket_external_id")
    ]
    assert [h.content for h in result.tickets[0].history] == ["Sin sistema"]


@pytest.mark.req("FR-012", "FR-014a", "IMP-03")
def test_resolution_identity_uses_external_id_or_order_of_appearance(tmp_path: Path) -> None:
    ticket = build_ticket(
        "INC1",
        resolutions=[
            build_resolution(None, solution="primera"),
            build_resolution("RES-2", solution="segunda"),
            build_resolution(None, solution="tercera"),
            build_resolution(None, solution=""),
        ],
    )
    other = build_ticket("INC2", resolutions=[build_resolution(None, solution="otra")])

    result = validate_json(tmp_path, [ticket, other])

    first, second = result.tickets
    assert [(r.external_id, r.source_ordinal, r.solution_text) for r in first.resolutions] == [
        (None, 1, "primera"),
        ("RES-2", None, "segunda"),
        (None, 3, "tercera"),
    ]
    assert [(r.external_id, r.source_ordinal) for r in second.resolutions] == [(None, 1)]
    assert len(first.resolutions[0].content_hash) == 64


@pytest.mark.req("FR-014a")
def test_csv_resolution_ordinal_follows_row_order_per_ticket(tmp_path: Path) -> None:
    tickets = [
        build_ticket("A", resolutions=[build_resolution(None, solution="a1")]),
        build_ticket(
            "B",
            resolutions=[
                build_resolution(None, solution="b1"),
                build_resolution(None, solution="b2"),
            ],
        ),
    ]

    result = validate(read_csv_tickets(tmp_path, tickets))

    assert [[r.source_ordinal for r in t.resolutions] for t in result.tickets] == [[1], [1, 2]]


@pytest.mark.req("FR-012", "IMP-03")
def test_repeated_history_is_collapsed_and_conflicting_ids_are_rejected(tmp_path: Path) -> None:
    same = build_history_entry("J-1", content="Igual")
    ticket = build_ticket(
        "INC1",
        history=[
            same,
            dict(same),
            build_history_entry(None, content="Sin id"),
            build_history_entry(None, content="Sin id"),
            build_history_entry("J-2", content="Versión A"),
            build_history_entry("J-2", content="Versión B"),
        ],
    )

    result = validate_json(tmp_path, [ticket])

    [valid] = result.tickets
    assert sorted((h.external_id or "", h.content) for h in valid.history) == [
        ("", "Sin id"),
        ("J-1", "Igual"),
    ]
    assert [i.position for i in issues_of(result, "duplicate_history_collapsed")] == [2, 4]
    assert [i.position for i in issues_of(result, "duplicate_child_key")] == [5, 6]
    assert result.rejected.history == 2


@pytest.mark.req("FR-014a", "IMP-03")
def test_repeated_resolution_external_id_rejects_every_appearance(tmp_path: Path) -> None:
    ticket = build_ticket(
        "INC1",
        resolutions=[
            build_resolution("R1", solution="a"),
            build_resolution("R1", solution="a"),
            build_resolution("R2"),
        ],
    )

    result = validate_json(tmp_path, [ticket])

    assert [r.external_id for r in result.tickets[0].resolutions] == ["R2"]
    assert [(i.code, i.position) for i in result.issues] == [
        ("duplicate_child_key", 1),
        ("duplicate_child_key", 2),
    ]


@pytest.mark.req("FR-014")
def test_source_validation_status_is_informative_only(tmp_path: Path) -> None:
    ticket = build_ticket(
        "INC1",
        resolutions=[build_resolution("R1", source_validation_status="technician_confirmed")],
    )

    result = validate_json(tmp_path, [ticket])

    [resolution] = result.tickets[0].resolutions
    assert resolution.source_validation_status == "technician_confirmed"
    assert not hasattr(resolution, "provenance")


# --- Límites y secretos ----------------------------------------------------------------------


@pytest.mark.req("FR-042")
def test_batch_over_the_ticket_limit_is_fatal(tmp_path: Path) -> None:
    raw = read_json_tickets(tmp_path, [build_ticket(f"INC{i}") for i in range(3)])

    with pytest.raises(StructuralError) as error:
        validate(raw, max_records=2)

    assert error.value.code == "batch_too_large"
    assert validate(raw, max_records=3).tickets


@pytest.mark.req("FR-019", "FR-020", "IMP-04")
def test_secrets_are_masked_in_every_free_text_field_with_warnings_without_values(
    tmp_path: Path,
) -> None:
    secret = FICTITIOUS_SECRETS["password"]
    key = FICTITIOUS_SECRETS["api_key"]
    ticket = build_ticket(
        "INC1",
        short_description=f"Falla {secret}",
        description=f"Descripción con {secret}",
        summary=f"Resumen con {key}",
        history=[build_history_entry("J-1", content=f"Nota {key}")],
        resolutions=[
            build_resolution(
                "R1",
                solution=f"Solución {secret}",
                diagnosis=f"Causa {key}",
                notes=f"Notas {secret}",
            )
        ],
    )

    result = validate_json(tmp_path, [ticket])

    [valid] = result.tickets
    values = {"Hunter2-ficticia-0001", "sk-ficticia-0000000000000000000000"}
    texts = [
        valid.short_description,
        valid.description,
        valid.summary,
        valid.history[0].content,
        valid.resolutions[0].solution_text,
        valid.resolutions[0].diagnosis,
        valid.resolutions[0].notes,
    ]
    assert all(text and not any(value in text for value in values) for text in texts)
    assert "[SECRET:" in valid.description
    warnings = issues_of(result, "secret_masked")
    assert {(w.entity.value, w.field) for w in warnings} == {
        ("ticket", "short_description"),
        ("ticket", "description"),
        ("ticket", "summary"),
        ("history", "content"),
        ("resolution", "solution"),
        ("resolution", "diagnosis"),
        ("resolution", "notes"),
    }
    for warning in warnings:
        assert warning.source_key == "demo:INC1"
        assert warning.severity.value == "warning"
        assert not any(value in warning.message for value in values)
    assert {"secret:password", "secret:api_key"} <= set(valid.protection_categories)
    assert result.rejected.tickets == 0


@pytest.mark.req("FR-019", "FR-019a", "IMP-01")
def test_masked_text_is_idempotent_for_the_fingerprint(tmp_path: Path) -> None:
    ticket = build_ticket("INC1", description=f"Con {FICTITIOUS_SECRETS['password']}")

    first = validate_json(tmp_path, [ticket]).tickets[0]
    second = validate_json(tmp_path, [ticket]).tickets[0]

    assert first.source_fingerprint == second.source_fingerprint
    assert first.description == second.description


@pytest.mark.req("FR-019a")
def test_personal_data_is_kept_in_stored_text_but_flagged(tmp_path: Path) -> None:
    ticket = build_ticket("INC1", description=f"Contacto {FICTITIOUS_PII['email']}")

    [valid] = validate_json(tmp_path, [ticket]).tickets

    assert FICTITIOUS_PII["email"] in valid.description
    assert valid.protection_categories == ("pii:email",)


@pytest.mark.req("FR-019")
def test_clean_ticket_has_no_protection_categories(tmp_path: Path) -> None:
    [valid] = validate_json(tmp_path, [build_ticket("INC1")]).tickets

    assert valid.protection_categories == ()


@pytest.mark.req("FR-002", "FR-002a", "IMP-01")
def test_example_batch_of_the_json_contract_is_accepted_without_issues(tmp_path: Path) -> None:
    """Ejemplo literal de `contracts/batch-file-format.md` (schema_version 1.0)."""
    example = {
        "schema_version": "1.0",
        "source_system": "servicenow-demo",
        "tickets": [
            {
                "external_id": "INC0001042",
                "short_description": "Outlook no arranca",
                "description": "Tras la actualización de Office, Outlook se cierra al abrirse…",
                "summary": "Outlook falla al iniciar tras actualización",
                "status": "Resolved",
                "category": "Software",
                "priority": "3 - Moderate",
                "assignment_group": "Service Desk L2",
                "opened_at": "2025-03-01 08:15:00",
                "resolved_at": "2025-03-02 09:00:00",
                "closed_at": None,
                "history": [
                    {
                        "external_id": "J-1",
                        "entry_at": "2025-03-01T08:20:00Z",
                        "author": "Agente SD",
                        "entry_type": "comment",
                        "content": "Se solicita captura del error.",
                    }
                ],
                "resolutions": [
                    {
                        "external_id": "RES-77",
                        "solution": "Reparar perfil de Outlook y reinstalar complemento X.",
                        "diagnosis": "Complemento incompatible",
                        "notes": None,
                        "resolved_at": "2025-03-02T09:00:00Z",
                        "resolved_by": "Service Desk L2",
                        "source_validation_status": "approved",
                    }
                ],
            }
        ],
    }
    path = write_json(tmp_path, example)

    result = validate(JsonBatchReader().read(json_request(path)))

    assert result.issues == ()
    [ticket] = result.tickets
    assert str(ticket.key) == "servicenow-demo:INC0001042"
    assert (len(ticket.history), len(ticket.resolutions)) == (1, 1)
