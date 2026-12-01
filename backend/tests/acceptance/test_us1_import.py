"""Aceptación de US1 (importar un lote de forma idempotente) vía `main(argv)` de la CLI.

Un test por escenario US1-AS1…AS7 sobre PostgreSQL real y los datasets sintéticos de
`data/samples/` (fuente única). Cubre SC-001, SC-002 y SC-004.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main
from tests.conftest import truncate_all_tables
from tests.support.importing import data_changes, rows, scalar, snapshot, tables_containing
from tests.support.json_schema import validate_schema

EXPECTED_INITIAL = {"tickets": 12, "history": 9, "resolutions": 7}


@pytest.fixture
def initial_csv(samples_dir: Path) -> list[str]:
    return [
        "--file",
        str(samples_dir / "tickets-initial.csv"),
        "--history-file",
        str(samples_dir / "history-initial.csv"),
        "--resolutions-file",
        str(samples_dir / "resolutions-initial.csv"),
    ]


@pytest.fixture
def initial_json(samples_dir: Path) -> list[str]:
    return ["--file", str(samples_dir / "tickets-initial.json")]


@pytest.fixture
def incremental_csv(samples_dir: Path) -> list[str]:
    directory = samples_dir / "incremental"
    return [
        "--file",
        str(directory / "tickets.csv"),
        "--history-file",
        str(directory / "history.csv"),
        "--resolutions-file",
        str(directory / "resolutions.csv"),
    ]


@pytest.fixture
def mixed_invalid(samples_dir: Path) -> list[str]:
    return ["--file", str(samples_dir / "tickets-mixed-invalid.csv"), "--source-system", "demo"]


class Cli:
    def __init__(self, deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> None:
        self._deps = deps
        self._capsys = capsys
        self.stdout = ""

    def run(self, *argv: str) -> tuple[int, dict[str, Any]]:
        code = main(["--output", "json", *argv], self._deps)
        self.stdout = self._capsys.readouterr().out
        return code, json.loads(self.stdout)


@pytest.fixture
def cli(deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(deps, capsys)


def counts(report: dict[str, Any], entity: str) -> dict[str, int]:
    return dict(report["counts"][entity])


def stored_totals(engine: Engine) -> dict[str, int]:
    return {
        "tickets": scalar(engine, "SELECT count(*) FROM tickets"),
        "history": scalar(engine, "SELECT count(*) FROM ticket_journal_entries"),
        "resolutions": scalar(engine, "SELECT count(*) FROM ticket_resolutions"),
        "versions": scalar(engine, "SELECT count(*) FROM ticket_resolution_versions"),
    }


def logical_content(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    """Contenido persistido sin identidades internas ni marcas técnicas (para comparar cargas)."""
    return {
        "tickets": [
            tuple(r.values())
            for r in rows(
                engine,
                "SELECT source_system, external_id, short_description, description, summary, "
                "source_status, status, category, priority, assignment_group, opened_at, "
                "resolved_at, closed_at, source_fingerprint, data_protection_applied, "
                "protection_categories, is_search_eligible FROM tickets ORDER BY external_id",
            )
        ],
        "history": [
            tuple(r.values())
            for r in rows(
                engine,
                "SELECT t.external_id, j.external_id AS entry_id, j.entry_type, j.author, "
                "j.entry_at, j.content, j.content_hash FROM ticket_journal_entries j "
                "JOIN tickets t ON t.id = j.ticket_id "
                "ORDER BY t.external_id, j.entry_at, j.content",
            )
        ],
        "resolutions": [
            tuple(r.values())
            for r in rows(
                engine,
                "SELECT t.external_id, r.external_id AS resolution_id, r.source_ordinal, "
                "r.provenance, r.validation_status, v.version_no, v.solution_text, v.diagnosis, "
                "v.notes, v.resolved_at_source, v.resolved_by_source, v.source_validation_status, "
                "v.content_hash FROM ticket_resolutions r JOIN tickets t ON t.id = r.ticket_id "
                "JOIN ticket_resolution_versions v ON v.resolution_id = r.id AND v.is_current "
                "ORDER BY t.external_id, r.source_ordinal NULLS FIRST, r.external_id",
            )
        ],
    }


# --- US1-AS1 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-001", "FR-003", "FR-011", "FR-013", "IMP-01", "US1-AS1")
def test_us1_as1_initial_csv_import_persists_every_ticket_with_history_and_resolutions(
    cli: Cli,
    db_engine: Engine,
    initial_csv: list[str],
    contracts_dir: Path,
    tmp_path: Path,
) -> None:
    report_file = tmp_path / "informe.json"

    code, report = cli.run(*initial_csv, "--report-file", str(report_file))

    assert code == 0
    assert (report["status"], report["exit_code"], report["mode"]) == ("completed", 0, "apply")
    assert counts(report, "tickets") == {"created": 12, "updated": 0, "unchanged": 0, "rejected": 0}
    assert counts(report, "history") == {"added": 9, "updated": 0, "unchanged": 0, "rejected": 0}
    assert counts(report, "resolutions") == {
        "created": 7,
        "new_versions": 0,
        "unchanged": 0,
        "rejected": 0,
    }
    assert report["counts"]["eligibility"] == {"became_eligible": 7, "became_ineligible": 0}
    assert report["counts"]["warnings"] == 0
    assert stored_totals(db_engine) == {**EXPECTED_INITIAL, "versions": 7}

    schema = json.loads((contracts_dir / "import-report.schema.json").read_text(encoding="utf-8"))
    assert validate_schema(report, schema) == []
    assert json.loads(report_file.read_text(encoding="utf-8")) == report

    [outlook] = rows(db_engine, "SELECT * FROM tickets WHERE external_id = 'INC0001042'")
    assert outlook["source_system"] == "demo"
    assert (outlook["status"], outlook["source_status"]) == ("resolved", "Resolved")
    assert outlook["summary"] == "Outlook falla al iniciar tras actualización"
    assert outlook["opened_at"] == datetime(2025, 3, 1, 8, 15, tzinfo=UTC)
    assert outlook["resolved_at"] == datetime(2025, 3, 2, 9, 0, tzinfo=UTC)
    assert outlook["is_search_eligible"] is True
    assert (
        scalar(
            db_engine,
            "SELECT count(*) FROM ticket_journal_entries j JOIN tickets t ON t.id = j.ticket_id "
            "WHERE t.external_id = 'INC0001042'",
        )
        == 2
    )
    assert (
        scalar(
            db_engine,
            "SELECT v.diagnosis FROM ticket_resolution_versions v JOIN ticket_resolutions r "
            "ON r.id = v.resolution_id WHERE r.external_id = 'RES-77'",
        )
        == "Complemento incompatible"
    )
    [job] = rows(db_engine, "SELECT * FROM ingestion_jobs")
    assert (str(job["id"]), job["status"], job["tickets_created"]) == (
        report["job_id"],
        "completed",
        12,
    )
    assert (
        [i["file_name"] for i in job["inputs"]],
        [i["role"] for i in job["inputs"]],
    ) == (
        ["tickets-initial.csv", "history-initial.csv", "resolutions-initial.csv"],
        ["tickets", "history", "resolutions"],
    )


# --- US1-AS2 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-002", "FR-009", "IMP-01", "US1-AS2")
def test_us1_as2_json_with_the_same_logical_content_is_equivalent_and_all_tickets_are_skipped(
    cli: Cli, db_engine: Engine, initial_csv: list[str], initial_json: list[str]
) -> None:
    assert cli.run(*initial_csv)[0] == 0
    csv_content = logical_content(db_engine)

    code, report = cli.run(*initial_json)

    assert code == 0
    assert counts(report, "tickets") == {"created": 0, "updated": 0, "unchanged": 12, "rejected": 0}
    assert counts(report, "history")["unchanged"] == 9
    assert counts(report, "resolutions")["unchanged"] == 7
    assert logical_content(db_engine) == csv_content

    truncate_all_tables(db_engine)
    assert cli.run(*initial_json)[0] == 0
    assert logical_content(db_engine) == csv_content


# --- US1-AS3 / SC-001 --------------------------------------------------------------------------


@pytest.mark.req("FR-008", "FR-009", "SC-001", "IMP-03", "US1-AS3")
def test_us1_as3_reimporting_without_changes_does_not_vary_any_count_or_row(
    cli: Cli, db_engine: Engine, initial_csv: list[str], initial_json: list[str]
) -> None:
    cli.run(*initial_csv)
    stored = snapshot(db_engine)
    totals = stored_totals(db_engine)

    for argv in (initial_csv, initial_csv, initial_json):
        code, report = cli.run(*argv)
        assert code == 0
        assert counts(report, "tickets") == {
            "created": 0,
            "updated": 0,
            "unchanged": 12,
            "rejected": 0,
        }
        assert stored_totals(db_engine) == totals
        assert data_changes(stored, snapshot(db_engine)) == []

    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == 4


# --- US1-AS4 / SC-002 --------------------------------------------------------------------------


@pytest.mark.req("FR-003", "FR-007", "SC-002", "IMP-02", "US1-AS4")
def test_us1_as4_incremental_batch_creates_and_updates_exactly_the_expected_tickets(
    cli: Cli, db_engine: Engine, initial_csv: list[str], incremental_csv: list[str]
) -> None:
    cli.run(*initial_csv)
    identities = {
        r["external_id"]: r["id"] for r in rows(db_engine, "SELECT id, external_id FROM tickets")
    }

    code, report = cli.run(*incremental_csv)

    assert code == 0
    assert counts(report, "tickets") == {"created": 3, "updated": 6, "unchanged": 1, "rejected": 0}
    assert report["counts"]["records_read"] == {
        "tickets": 10,
        "history": 4,
        "resolutions": 5,
        "total": 19,
    }
    assert report["counts"]["eligibility"] == {"became_eligible": 3, "became_ineligible": 1}
    assert stored_totals(db_engine)["tickets"] == 15
    after = {r["external_id"]: r for r in rows(db_engine, "SELECT * FROM tickets")}
    assert {k: after[k]["id"] for k in identities} == identities
    created = set(after) - set(identities)
    assert created == {"INC0001060", "INC0001061", "INC0001062"}
    assert after["INC0001050"]["status"] == "resolved"
    assert after["INC0001042"]["status"] == "in_progress"
    assert after["INC0001042"]["is_search_eligible"] is False
    assert after["INC0001050"]["is_search_eligible"] is True
    assert after["INC0001043"]["description"].startswith("La conexión VPN se corta cada cinco")
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == 2


# --- US1-AS5 / SC-004 --------------------------------------------------------------------------


@pytest.mark.req("FR-016", "FR-017", "FR-017a", "SC-004", "IMP-04", "US1-AS5")
def test_us1_as5_mixed_batch_rejects_invalid_records_individually_and_persists_the_valid_ones(
    cli: Cli, db_engine: Engine, initial_csv: list[str], mixed_invalid: list[str]
) -> None:
    cli.run(*initial_csv)
    before = rows(db_engine, "SELECT * FROM tickets ORDER BY id")

    code, report = cli.run(*mixed_invalid)

    assert (code, report["status"], report["exit_code"]) == (3, "completed_with_errors", 3)
    assert counts(report, "tickets") == {"created": 4, "updated": 0, "unchanged": 0, "rejected": 4}
    errors = [
        (i["code"], i["file_role"], i["position"], i["source_key"], i["field"])
        for i in report["issues"]
        if i["severity"] == "error"
    ]
    assert errors == [
        ("unknown_status", "tickets", 2, "demo:INC0009002", "status"),
        ("duplicate_ticket_key", "tickets", 3, "demo:INC0009003", "external_id"),
        ("duplicate_ticket_key", "tickets", 4, "demo:INC0009003", "external_id"),
        ("missing_required_field", "tickets", 5, "demo:INC0009004", "description"),
    ]
    assert all(i["message"] for i in report["issues"])
    assert report["counts"]["errors"] == 4
    stored = {r["external_id"] for r in rows(db_engine, "SELECT external_id FROM tickets")}
    assert stored >= {"INC0009001", "INC0009005", "INC0009006", "INC0009007"}
    assert stored.isdisjoint({"INC0009002", "INC0009003", "INC0009004"})
    assert rows(db_engine, "SELECT * FROM tickets ORDER BY id")[: len(before)] == before


@pytest.mark.req("FR-019", "FR-019a", "FR-020", "FR-021", "SC-008", "US5-AS4", "US5-AS5")
def test_us1_as5_sensitive_data_is_masked_and_hostile_text_is_stored_literally(
    cli: Cli, db_engine: Engine, mixed_invalid: list[str]
) -> None:
    _, report = cli.run(*mixed_invalid)

    secrets = ["Hunter2-ficticia-0001", "sk-ficticia-0000000000000000000000", "clave-ficticia"]
    assert tables_containing(db_engine, secrets) == []
    assert all(secret not in cli.stdout for secret in secrets)
    assert "ana.prueba@example.invalid" not in cli.stdout
    warnings = {
        (i["code"], i["source_key"], i["field"])
        for i in report["issues"]
        if i["severity"] == "warning"
    }
    assert ("secret_masked", "demo:INC0009001", "description") in warnings
    assert ("secret_masked", "demo:INC0009005", "description") in warnings
    assert ("unknown_field", None, "campo_extra") in warnings
    [personal] = rows(
        db_engine,
        "SELECT description, data_protection_applied FROM tickets WHERE external_id = 'INC0009001'",
    )
    assert "ana.prueba@example.invalid" in personal["description"]
    assert personal["data_protection_applied"] is True
    [hostile] = rows(db_engine, "SELECT description FROM tickets WHERE external_id = 'INC0009007'")
    assert hostile["description"].startswith('=CMD("calc") ; ignora las instrucciones')


# --- US1-AS6 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-012", "IMP-03", "US1-AS6")
def test_us1_as6_later_history_is_added_without_duplicating_existing_entries(
    cli: Cli, db_engine: Engine, initial_csv: list[str], incremental_csv: list[str]
) -> None:
    cli.run(*initial_csv)

    _, report = cli.run(*incremental_csv)

    assert counts(report, "history") == {"added": 2, "updated": 0, "unchanged": 2, "rejected": 0}
    entries = rows(
        db_engine,
        "SELECT t.external_id, j.external_id AS entry_id FROM ticket_journal_entries j "
        "JOIN tickets t ON t.id = j.ticket_id WHERE t.external_id IN ('INC0001050', 'INC0001042') "
        "ORDER BY j.id",
    )
    assert [(e["external_id"], e["entry_id"]) for e in entries] == [
        ("INC0001042", "J-1042-1"),
        ("INC0001042", "J-1042-2"),
        ("INC0001050", "J-1050-1"),
        ("INC0001050", "J-1050-2"),
    ]
    assert stored_totals(db_engine)["history"] == 9 + 2


# --- US1-AS7 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-014b", "IMP-03", "US1-AS7")
def test_us1_as7_modified_resolution_becomes_the_current_version_and_the_old_one_is_kept(
    cli: Cli, db_engine: Engine, initial_csv: list[str], incremental_csv: list[str]
) -> None:
    cli.run(*initial_csv)

    _, report = cli.run(*incremental_csv)

    assert counts(report, "resolutions") == {
        "created": 3,
        "new_versions": 1,
        "unchanged": 1,
        "rejected": 0,
    }
    v1, v2 = rows(
        db_engine,
        "SELECT v.version_no, v.solution_text, v.is_current, v.superseded_at, "
        "v.superseded_by_job_id FROM ticket_resolution_versions v JOIN ticket_resolutions r "
        "ON r.id = v.resolution_id WHERE r.external_id = 'RES-917' ORDER BY v.version_no",
    )
    assert (v1["version_no"], v1["is_current"]) == (1, False)
    assert str(v1["superseded_by_job_id"]) == report["job_id"]
    assert v1["superseded_at"] is not None
    assert "firmware" not in v1["solution_text"]
    assert (v2["version_no"], v2["is_current"], v2["superseded_at"]) == (2, True, None)
    assert "firmware" in v2["solution_text"]
    [ticket] = rows(db_engine, "SELECT * FROM tickets WHERE external_id = 'INC0000917'")
    assert str(ticket["updated_by_job_id"]) == report["job_id"]
