import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.ingestion.issues import (
    Entity,
    FileRole,
    StructuralError,
    error_issue,
    warning_issue,
)
from incident_assistant.ingestion.planner import ImportPlanner, PlanCounts
from incident_assistant.ingestion.readers.base import BatchInput
from incident_assistant.ingestion.report import ImportReport, build_report
from incident_assistant.ingestion.validation import BatchValidator, EntityCounts
from incident_assistant.protection.protector import DataProtector
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRETS,
    build_history_entry,
    build_resolution,
    build_ticket,
)
from tests.support.json_schema import validate_schema
from tests.support.stored_state import InMemoryStoredState
from tests.unit.ingestion.helpers import read_json_tickets

STARTED = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
SHA = "a" * 64


@pytest.fixture
def schema(contracts_dir: Path) -> dict[str, object]:
    return json.loads((contracts_dir / "import-report.schema.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def dump(report: ImportReport) -> dict[str, object]:
    return json.loads(report.model_dump_json())  # type: ignore[no-any-return]


def report_for(tmp_path: Path, tickets: list[dict[str, object]]) -> ImportReport:
    store = InMemoryStoredState()
    raw = read_json_tickets(tmp_path, tickets)
    validator = BatchValidator(DataProtector(), default_timezone=ZoneInfo("UTC"), max_records=100)
    validated = validator.validate(
        raw, source_system_param="p", find_stored_tickets=store.existing_ticket_keys
    )
    plan = ImportPlanner(EligibilityPolicy(), store).plan(validated)
    return build_report(
        job_id=None,
        mode="apply",
        started_at=STARTED,
        finished_at=STARTED + timedelta(milliseconds=1500),
        app_version="0.1.0",
        source_system_param="p",
        inputs=[BatchInput(FileRole.BATCH, "lote.json", "json", SHA, 1234)],
        read=validated.read,
        rejected=validated.rejected,
        plan_counts=plan.counts,
        issues=validated.issues,
    )


@pytest.mark.req("FR-039")
def test_report_of_a_clean_import_validates_against_the_contract_schema(
    tmp_path: Path, schema: dict[str, object]
) -> None:
    report = report_for(tmp_path, [build_ticket("A"), build_ticket("B", status="New")])

    assert validate_schema(dump(report), schema) == []
    assert (report.status, report.exit_code) == ("completed", 0)
    assert report.counts.tickets.created == 2
    assert report.counts.records_read.total == 2
    assert report.duration_ms == 1500
    assert report.fatal_error is None
    assert (report.counts.warnings, report.counts.errors) == (0, 0)


@pytest.mark.req("FR-039", "FR-041")
def test_report_with_rejections_is_completed_with_errors_and_valid(
    tmp_path: Path, schema: dict[str, object]
) -> None:
    tickets = [
        build_ticket("A"),
        build_ticket("B", status="Quizás"),
        build_ticket("C", description=""),
    ]

    report = report_for(tmp_path, tickets)

    assert validate_schema(dump(report), schema) == []
    assert (report.status, report.exit_code) == ("completed_with_errors", 3)
    assert (report.counts.tickets.created, report.counts.tickets.rejected) == (1, 2)
    assert report.counts.errors == 2
    assert [(i.code, i.position, i.source_key, i.field) for i in report.issues] == [
        ("unknown_status", 2, "demo:B", "status"),
        ("missing_required_field", 3, "demo:C", "description"),
    ]


@pytest.mark.req("FR-039", "FR-041")
def test_fatal_report_is_failed_with_exit_code_1_and_valid(schema: dict[str, object]) -> None:
    fatal = StructuralError("malformed_csv", file_role=FileRole.TICKETS).to_issue()
    report = build_report(
        job_id=None,
        mode="apply",
        started_at=STARTED,
        finished_at=STARTED,
        app_version="0.1.0",
        source_system_param=None,
        inputs=[],
        read=EntityCounts(),
        rejected=EntityCounts(),
        plan_counts=PlanCounts(),
        issues=[fatal],
        fatal=fatal,
    )

    assert validate_schema(dump(report), schema) == []
    assert (report.status, report.exit_code) == ("failed", 1)
    assert report.fatal_error is not None
    assert report.fatal_error.code == "malformed_csv"


@pytest.mark.req("FR-020", "SC-008")
def test_report_never_contains_ticket_text_secrets_or_personal_data(tmp_path: Path) -> None:
    secret = FICTITIOUS_SECRETS["password"]
    distinctive = "TEXTO-DISTINTIVO-DEL-TICKET"
    personal = f"{FICTITIOUS_PII['email']} {FICTITIOUS_PII['iban']}"
    tickets = [
        build_ticket(
            "A",
            short_description=f"{distinctive} corto",
            description=f"{distinctive} {secret} {personal}",
            history=[build_history_entry("J", content=f"{distinctive} {secret}")],
            resolutions=[build_resolution("R", solution=f"{distinctive} {secret}")],
        ),
        build_ticket("B", status="Estado-inventado", description=f"{distinctive} {secret}"),
    ]

    report = report_for(tmp_path, tickets)
    serialized = report.model_dump_json()

    for forbidden in (
        distinctive,
        "Hunter2-ficticia-0001",
        FICTITIOUS_PII["email"],
        FICTITIOUS_PII["iban"],
        "Estado-inventado",
    ):
        assert forbidden not in serialized
    assert report.counts.warnings >= 1
    assert {issue.code for issue in report.issues} >= {"secret_masked", "unknown_status"}


@pytest.mark.req("FR-039")
def test_issue_messages_are_fixed_templates_without_values() -> None:
    warning = warning_issue(
        "secret_masked", Entity.TICKET, source_key="s:A", field="description", detail="password"
    )
    error = error_issue("unknown_status", Entity.TICKET, field="status")

    assert warning.message == "Secreto enmascarado (categoría: password)."
    assert error.message == "Estado de origen no reconocido."
