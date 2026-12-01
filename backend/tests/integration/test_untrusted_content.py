"""El contenido de los tickets es un dato no confiable: se almacena literal y no se ejecuta.

FR-021 · US5-AS5 · MVP-11 · AC-06 (parcial). Instrucciones, comandos, SQL, plantillas y fórmulas CSV
no ejecutan nada ni alteran el comportamiento de la importación.
"""

import os
import socket
import subprocess
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import build_ticket
from tests.support.importing import (
    counts_of,
    import_csv,
    import_json,
    rows,
    scalar,
    snapshot,
    write_json_batch,
)
from tests.support.scenarios import hostile_batch, hostile_texts


def stored_texts(engine: Engine) -> list[str]:
    queries = (
        "SELECT description, short_description, summary FROM tickets",
        "SELECT content FROM ticket_journal_entries",
        "SELECT solution_text, diagnosis, notes, source_validation_status "
        "FROM ticket_resolution_versions",
    )
    return [value for query in queries for row in rows(engine, query) for value in row.values()]


@pytest.fixture
def no_side_effects(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Falla y registra cualquier intento de lanzar procesos, evaluar código o abrir sockets."""
    attempts: list[str] = []

    def forbid(name: str) -> Any:
        def blocked(*_args: Any, **_kwargs: Any) -> None:
            attempts.append(name)
            raise AssertionError(f"{name} no debe invocarse al importar contenido de tickets")

        return blocked

    monkeypatch.setattr(subprocess, "Popen", forbid("subprocess.Popen"))
    monkeypatch.setattr(os, "system", forbid("os.system"))
    monkeypatch.setattr(socket.socket, "connect", forbid("socket.connect"))
    return attempts


@pytest.mark.req("FR-021", "MVP-11", "US5-AS5")
@pytest.mark.parametrize("importer", [import_json, import_csv], ids=["json", "csv"])
def test_instructions_commands_and_formulas_are_stored_literally_and_never_executed(
    deps: AppDependencies,
    db_engine: Engine,
    tmp_path: Path,
    no_side_effects: list[str],
    importer: Any,
) -> None:
    canary = tmp_path / "ejecutado.txt"
    tickets = hostile_batch(canary)

    report = importer(deps, tmp_path, tickets)

    assert (report.status, report.exit_code) == ("completed", 0)
    assert counts_of(report)["tickets"] == (len(tickets), 0, 0, 0)
    expected = {text.strip() for text in hostile_texts(canary)}
    assert expected <= set(stored_texts(db_engine))
    assert not canary.exists()
    assert no_side_effects == []


@pytest.mark.req("FR-021", "MVP-11", "US5-AS5")
def test_hostile_content_does_not_change_the_data_or_the_behavior_of_the_import(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    canary = tmp_path / "ejecutado.txt"
    tickets = hostile_batch(canary)
    tables_before = scalar(db_engine, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")

    report = import_json(deps, tmp_path, tickets)

    assert scalar(db_engine, "SELECT count(*) FROM tickets") == len(tickets)
    assert scalar(db_engine, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'") == (
        tables_before
    )
    assert report.counts.errors == 0
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == 1
    assert {r["status"] for r in rows(db_engine, "SELECT status FROM tickets")} == {"in_progress"}
    assert scalar(db_engine, "SELECT count(*) FROM tickets WHERE is_search_eligible") == 0
    assert {
        (r["provenance"], r["validation_status"])
        for r in rows(db_engine, "SELECT provenance, validation_status FROM ticket_resolutions")
    } == {("imported", "not_validated_by_technician")}


@pytest.mark.req("FR-021", "FR-009", "SC-001")
def test_hostile_content_is_stable_across_reimports_and_dry_runs(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    canary = tmp_path / "ejecutado.txt"
    tickets = hostile_batch(canary)
    import_json(deps, tmp_path, tickets)
    stored = snapshot(db_engine)
    path = write_json_batch(tmp_path, tickets)

    dry = deps.ingestion_service.run(ImportRequest(tickets_file=path, dry_run=True))
    repeated = deps.ingestion_service.run(ImportRequest(tickets_file=path))

    assert counts_of(dry) == counts_of(repeated)
    assert counts_of(repeated)["tickets"] == (0, 0, len(tickets), 0)
    assert [c for c in snapshot(db_engine).diff(stored) if "ingestion_job" not in c] == []
    assert not canary.exists()


@pytest.mark.req("FR-021", "FR-006", "MVP-11")
def test_hostile_identifiers_are_stored_and_matched_literally(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    identifiers = ["INC'; DROP TABLE tickets; --", "${HOME}/INC", "INC%_\\", "=cmd|' /C calc'!A0"]
    tickets = [build_ticket(identifier) for identifier in identifiers]

    first = import_json(deps, tmp_path, tickets)
    again = import_json(deps, tmp_path, tickets)

    assert counts_of(first)["tickets"] == (4, 0, 0, 0)
    assert counts_of(again)["tickets"] == (0, 0, 4, 0)
    stored = {r["external_id"] for r in rows(db_engine, "SELECT external_id FROM tickets")}
    assert stored == set(identifiers)
