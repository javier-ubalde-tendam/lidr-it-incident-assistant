"""Aceptación de US5 (proteger datos humanos y sensibles durante la carga) vía `main(argv)`.

US5-AS1, AS2, AS3 y AS5, y la parte de almacenamiento, informe y logs de AS4 (SC-007, SC-008
parcial). La parte de índice y proveedor de AS4 se verifica en T101 y se referencia desde T104.
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    synthetic_decisions_table,
)
from tests.support.human_data import human_state, seed_human_data
from tests.support.importing import found_in, log_dump, rows, scalar, tables_containing
from tests.support.importing import write_json_batch as write_batch
from tests.support.scenarios import (
    PRIVATE_PHRASES,
    changed_tickets,
    hostile_batch,
    hostile_texts,
    original_tickets,
    private_ticket,
    tickets_with_claims,
)

SENSITIVE = (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values(), *PRIVATE_PHRASES)


class Cli:
    def __init__(
        self, deps: AppDependencies, capsys: pytest.CaptureFixture[str], tmp: Path
    ) -> None:
        self._deps = deps
        self._capsys = capsys
        self._tmp = tmp
        self.stdout = ""
        self.stderr = ""

    def import_tickets(self, tickets: list[dict[str, Any]], *flags: str) -> dict[str, Any]:
        path = write_batch(self._tmp, tickets)
        code = main(["--output", "json", "--file", str(path), *flags], self._deps)
        captured = self._capsys.readouterr()
        self.stdout, self.stderr = captured.out, captured.err
        report: dict[str, Any] = json.loads(captured.out)
        assert code == report["exit_code"]
        return report


@pytest.fixture
def cli(deps: AppDependencies, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> Cli:
    return Cli(deps, capsys, tmp_path)


# --- US5-AS1 y AS2 -----------------------------------------------------------------------------


@pytest.mark.req("FR-022", "SC-007", "IMP-06", "KB-03", "US5-AS1", "US5-AS2")
def test_us5_as1_as2_confirmed_resolutions_and_human_decisions_survive_a_changing_reimport(
    cli: Cli, db_engine: Engine
) -> None:
    with synthetic_decisions_table(db_engine):
        assert cli.import_tickets(original_tickets())["status"] == "completed"
        seed_human_data(db_engine)
        confirmed_before = human_state(db_engine)

        report = cli.import_tickets(changed_tickets())

        assert report["status"] == "completed"
        assert report["counts"]["tickets"]["updated"] == 3
        # AS1: la resolución confirmada permanece idéntica (texto, autor, instante, procedencia).
        assert human_state(db_engine)["confirmed"] == confirmed_before["confirmed"]
        assert (
            human_state(db_engine)["confirmed_versions"] == confirmed_before["confirmed_versions"]
        )
        # AS2: las decisiones humanas permanecen idénticas.
        assert human_state(db_engine)["decisions"] == confirmed_before["decisions"]
        # AS1: la resolución importada distinta se almacena aparte con procedencia «importada».
        imported = rows(
            db_engine,
            "SELECT DISTINCT provenance, validation_status FROM ticket_resolutions "
            "WHERE external_id IS NOT NULL",
        )
        assert imported == [
            {"provenance": "imported", "validation_status": "not_validated_by_technician"}
        ]
        assert scalar(db_engine, "SELECT count(*) FROM ticket_resolution_versions") == 3 + 5


# --- US5-AS3 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-014", "FR-023", "IMP-06", "US5-AS3")
def test_us5_as3_resolutions_declared_approved_or_ai_suggested_are_never_technician_confirmed(
    cli: Cli, db_engine: Engine
) -> None:
    report = cli.import_tickets(tickets_with_claims())

    assert report["status"] == "completed"
    stored = rows(db_engine, "SELECT provenance, validation_status FROM ticket_resolutions")
    assert {(r["provenance"], r["validation_status"]) for r in stored} == {
        ("imported", "not_validated_by_technician")
    }
    declared = {
        r["source_validation_status"]
        for r in rows(db_engine, "SELECT source_validation_status FROM ticket_resolution_versions")
    }
    assert {"confirmed", "approved", "technician_confirmed"} <= declared


# --- US5-AS4 (almacenamiento, informe y logs) ----------------------------------------------------


@pytest.mark.req("FR-019", "FR-019a", "FR-020", "SC-008", "US5-AS4")
def test_us5_as4_secrets_are_masked_personal_data_is_kept_and_nothing_leaks_to_outputs(
    cli: Cli,
    db_engine: Engine,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    report_file = tmp_path / "informe.json"

    report = cli.import_tickets([private_ticket()], "--report-file", str(report_file), "-v")

    assert report["status"] == "completed"
    assert tables_containing(db_engine, FICTITIOUS_SECRET_VALUES) == []
    [ticket] = rows(db_engine, "SELECT description, data_protection_applied FROM tickets")
    assert FICTITIOUS_PII["email"] in ticket["description"]
    assert ticket["data_protection_applied"] is True
    outputs = [
        cli.stdout,
        cli.stderr,
        report_file.read_text(encoding="utf-8"),
        log_dump(caplog),
        json.dumps(rows(db_engine, "SELECT * FROM ingestion_job_issues"), default=str),
        json.dumps(rows(db_engine, "SELECT * FROM ingestion_jobs"), default=str),
    ]
    assert found_in(outputs, SENSITIVE) == []
    codes = {i["code"] for i in report["issues"]}
    assert codes == {"secret_masked"}


# --- US5-AS5 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-021", "MVP-11", "AC-06", "US5-AS5")
def test_us5_as5_texts_with_instructions_or_commands_are_data_and_nothing_is_executed(
    cli: Cli, db_engine: Engine, tmp_path: Path
) -> None:
    canary = tmp_path / "ejecutado.txt"
    tickets = hostile_batch(canary)

    report = cli.import_tickets(tickets)
    dry = cli.import_tickets(tickets, "--dry-run")

    assert (report["status"], report["counts"]["tickets"]["created"]) == ("completed", len(tickets))
    assert dry["counts"]["tickets"]["unchanged"] == len(tickets)
    stored = {r["description"] for r in rows(db_engine, "SELECT description FROM tickets")}
    assert {t.strip() for t in hostile_texts(canary)} == stored
    assert not canary.exists()
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == 1
