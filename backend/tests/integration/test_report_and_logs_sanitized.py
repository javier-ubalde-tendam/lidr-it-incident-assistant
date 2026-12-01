"""Informes, registro de ejecuciones y logs sin textos de tickets, datos personales ni secretos.

FR-020 · AC-05 (parcial) · SC-008 (parcial). Cita `data-model.md` `ingestion_job_issues.message`:
motivo legible **sin valores** del registro; las advertencias solo llevan clave, campo y categoría.
"""

import dataclasses
import json
import logging
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies, build_ingestion_service
from incident_assistant.cli.import_tickets import main
from incident_assistant.cli.render import render
from incident_assistant.ingestion.issues import MESSAGES
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.ingestion.validation import ValidatedHistoryEntry
from incident_assistant.logging_setup import TextFormatter
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    FICTITIOUS_SECRETS,
    build_history_entry,
    build_ticket,
)
from tests.support.importing import (
    found_in,
    import_csv,
    import_json,
    log_dump,
    rows,
    write_json_batch,
)
from tests.support.scenarios import PRIVATE_PHRASES, private_ticket

SENSITIVE_VALUES = (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values(), *PRIVATE_PHRASES)
EXPECTED_WARNING_FIELDS = {"short_description", "summary", "content", "solution", "notes"}
SECRET_MASKED = re.compile(r"^Secreto enmascarado \(categoría: [a-z_]+\)\.$")


def job_tables_dump(engine: Engine) -> str:
    return json.dumps(
        {
            table: rows(engine, f"SELECT * FROM {table}")
            for table in ("ingestion_jobs", "ingestion_job_issues")
        },
        default=str,
        ensure_ascii=False,
    )


def outputs_of(report: ImportReport, engine: Engine, caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        report.model_dump_json(),
        render(report, "text"),
        render(report, "json"),
        job_tables_dump(engine),
        log_dump(caplog),
    ]


class PoisonedJournal(JournalRepository):
    """Falla al insertar la entrada con un error cuyo mensaje incluye datos sensibles."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def insert(
        self, session: Session, ticket_id: int, entry: ValidatedHistoryEntry, job_id: UUID
    ) -> None:
        raise self._error


@pytest.mark.req("FR-020", "AC-05", "SC-008")
@pytest.mark.parametrize("importer", [import_json, import_csv], ids=["json", "csv"])
def test_report_job_registry_and_logs_contain_no_ticket_text_pii_or_secrets(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    importer: Any,
) -> None:
    caplog.set_level(logging.DEBUG)

    report = importer(deps, tmp_path, [private_ticket()])
    repeated = importer(deps, tmp_path, [private_ticket()])

    assert (report.exit_code, repeated.exit_code) == (0, 0)
    assert caplog.records, "la importación debe registrar al menos su cierre"
    assert found_in(outputs_of(repeated, db_engine, caplog), SENSITIVE_VALUES) == []
    assert found_in([report.model_dump_json()], SENSITIVE_VALUES) == []


@pytest.mark.req("FR-019", "FR-020", "AC-05", "SC-008")
def test_warnings_identify_key_field_and_category_without_the_value(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    report = import_json(deps, tmp_path, [private_ticket()])

    warnings = [i for i in report.issues if i.code == "secret_masked"]
    assert {i.field for i in warnings} == EXPECTED_WARNING_FIELDS
    assert {i.source_key for i in warnings} == {"demo:INC-PRIV"}
    assert all(SECRET_MASKED.match(i.message) for i in warnings)
    stored = rows(
        db_engine,
        "SELECT severity, code, entity, source_key, field, message FROM ingestion_job_issues "
        "ORDER BY id",
    )
    assert stored == [
        {
            "severity": i.severity.value,
            "code": i.code,
            "entity": i.entity.value,
            "source_key": i.source_key,
            "field": i.field,
            "message": i.message,
        }
        for i in report.issues
    ]


@pytest.mark.req("FR-020", "FR-016", "AC-05")
def test_rejected_records_are_reported_with_fixed_templates_never_with_their_content(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    invalid = [
        private_ticket("INC-BAD-STATUS", status="Estado privado inventado"),
        private_ticket("INC-NO-DESC", description=""),
        private_ticket("INC-LONG", short_description=PRIVATE_PHRASES[0] * 100),
        private_ticket("INC-OK"),
    ]

    report = import_json(deps, tmp_path, invalid)

    assert report.counts.tickets.rejected == 3
    templates = {message.format(detail="") for message in MESSAGES.values()}
    for issue in report.issues:
        assert issue.code in MESSAGES
        assert issue.message in templates or SECRET_MASKED.match(issue.message)
    assert found_in(outputs_of(report, db_engine, caplog), (*SENSITIVE_VALUES, "inventado")) == []


@pytest.mark.req("FR-020", "AC-05", "FR-018")
def test_a_persistence_failure_reports_the_ticket_without_the_driver_error_message(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    leak = f"detalle SQL con {FICTITIOUS_SECRETS['password']} y {PRIVATE_PHRASES[1]}"
    journal = PoisonedJournal(DataError("INSERT ...", {"content": leak}, Exception(leak)))
    service = build_ingestion_service(deps.settings, deps.session_factory, journal=journal)

    report = service.run(ImportRequest(tickets_file=write_json_batch(tmp_path, [private_ticket()])))

    assert [(i.code, i.source_key) for i in report.issues if i.severity.value == "error"] == [
        ("persistence_error", "demo:INC-PRIV")
    ]
    assert found_in(outputs_of(report, db_engine, caplog), (*SENSITIVE_VALUES, leak)) == []
    [warning] = [r for r in caplog.records if r.getMessage() == "ticket_persistence_failed"]
    assert (warning.__dict__["code"], warning.__dict__["status"]) == (
        "persistence_error",
        "DataError",
    )


@pytest.mark.req("FR-020", "AC-05", "FR-041")
def test_an_unexpected_error_is_logged_with_its_type_and_location_but_not_its_message(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    leak = f"fallo interno con {FICTITIOUS_SECRETS['password']} y {PRIVATE_PHRASES[1]}"
    service = build_ingestion_service(
        deps.settings, deps.session_factory, journal=PoisonedJournal(RuntimeError(leak))
    )
    failing = dataclasses.replace(deps, ingestion_service=service)
    path = write_json_batch(tmp_path, [private_ticket()])

    code = main(["--file", str(path), "--output", "json"], failing)

    captured = capsys.readouterr()
    assert code == 1
    assert found_in([captured.out, captured.err, log_dump(caplog)], (*SENSITIVE_VALUES, leak)) == []
    assert "RuntimeError" in captured.err
    [record] = [r for r in caplog.records if r.getMessage() == "import_unexpected_error"]
    assert record.exc_info is None
    assert record.__dict__["status"] == "RuntimeError"
    assert record.__dict__["location"].startswith(
        "tests.integration.test_report_and_logs_sanitized:"
    )
    [job] = rows(db_engine, "SELECT status, fatal_error_code FROM ingestion_jobs")
    assert (job["status"], job["fatal_error_code"]) == ("failed", "unexpected_error")
    assert found_in([job_tables_dump(db_engine)], (*SENSITIVE_VALUES, leak)) == []


@pytest.mark.req("FR-020", "FR-021", "AC-05", "AC-06")
def test_control_characters_in_untrusted_identifiers_cannot_forge_report_or_log_lines(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    hostile_id = "INC-X\x1b[2J\nERROR forged line\r\x07"
    journal = PoisonedJournal(DataError("INSERT ...", {}, Exception("fallo")))
    service = build_ingestion_service(deps.settings, deps.session_factory, journal=journal)
    batch = [
        build_ticket(hostile_id, history=[build_history_entry("J-1")]),
        build_ticket("INC-BAD", status="Quizás"),
    ]

    report = service.run(ImportRequest(tickets_file=write_json_batch(tmp_path, batch)))

    text = render(report, "text")
    assert not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", text)
    assert not any(line.startswith("ERROR forged") for line in text.splitlines())
    assert "INC-X" in text
    formatter = TextFormatter()
    for record in caplog.records:
        line = formatter.format(record)
        assert "\n" not in line and not re.search(r"[\x00-\x1f\x7f-\x9f]", line)
    assert any("INC-X" in (issue.source_key or "") for issue in report.issues)
