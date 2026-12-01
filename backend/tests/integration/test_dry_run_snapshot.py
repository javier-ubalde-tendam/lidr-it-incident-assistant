"""El dry-run no modifica nada: tablas, secuencias, jobs, locks ni proveedor (FR-004, SC-003)."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import (
    counts_of,
    scalar,
    snapshot,
    write_json_batch,
)

NON_READ_ONLY = re.compile(
    r"nextval|setval|pg_advisory|pg_try_advisory|\bFOR\s+(UPDATE|SHARE|NO\s+KEY)\b|\bLOCK\b",
    re.IGNORECASE,
)


def csv_request(directory: Path, *, dry_run: bool, **overrides: Any) -> ImportRequest:
    return ImportRequest(
        tickets_file=directory / "tickets.csv",
        history_file=directory / "history.csv",
        resolutions_file=directory / "resolutions.csv",
        dry_run=dry_run,
        **overrides,
    )


@pytest.fixture
def stored_initial_batch(deps: AppDependencies, samples_dir: Path) -> None:
    request = ImportRequest(
        tickets_file=samples_dir / "tickets-initial.csv",
        history_file=samples_dir / "history-initial.csv",
        resolutions_file=samples_dir / "resolutions-initial.csv",
    )
    assert deps.ingestion_service.run(request).exit_code == 0


@pytest.fixture
def executed_statements(db_engine: Engine, deps: AppDependencies) -> Iterator[list[str]]:
    statements: list[str] = []

    def record(_connection: Any, _cursor: Any, statement: str, *_args: Any, **_kwargs: Any) -> None:
        statements.append(statement)

    event.listen(deps.engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(deps.engine, "before_cursor_execute", record)


@pytest.mark.req("FR-004", "SC-003", "IMP-01", "US2-AS1")
def test_dry_run_of_a_mixed_batch_leaves_every_table_and_sequence_identical(
    deps: AppDependencies, db_engine: Engine, stored_initial_batch: None, samples_dir: Path
) -> None:
    before = snapshot(db_engine)
    mixed = ImportRequest(
        tickets_file=samples_dir / "tickets-mixed-invalid.csv", source_system="demo", dry_run=True
    )
    incremental = csv_request(samples_dir / "incremental", dry_run=True)

    reports = [deps.ingestion_service.run(request) for request in (mixed, incremental)]

    assert [report.mode for report in reports] == ["dry_run", "dry_run"]
    assert counts_of(reports[0])["tickets"] == (4, 0, 0, 4)
    assert counts_of(reports[1])["tickets"] == (3, 6, 1, 0)
    assert snapshot(db_engine).diff(before) == []


@pytest.mark.req("FR-004", "SC-003", "IMP-01")
def test_dry_run_on_an_empty_store_creates_nothing_and_consumes_no_sequence(
    deps: AppDependencies, db_engine: Engine, samples_dir: Path
) -> None:
    before = snapshot(db_engine)

    report = deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json", dry_run=True)
    )

    assert (report.status, report.mode, report.job_id) == ("completed", "dry_run", None)
    assert report.counts.tickets.created == 12
    assert snapshot(db_engine).diff(before) == []
    assert scalar(db_engine, "SELECT count(*) FROM tickets") == 0


@pytest.mark.req("FR-004", "SC-003", "IMP-07")
def test_dry_run_never_creates_ingestion_jobs_or_job_issues(
    deps: AppDependencies, db_engine: Engine, samples_dir: Path
) -> None:
    report = deps.ingestion_service.run(
        ImportRequest(
            tickets_file=samples_dir / "tickets-mixed-invalid.csv",
            source_system="demo",
            dry_run=True,
        )
    )

    assert report.counts.errors == 4
    assert report.counts.warnings == 4
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs") == 0
    assert scalar(db_engine, "SELECT count(*) FROM ingestion_job_issues") == 0


@pytest.mark.req("FR-004", "SC-003", "IMP-01")
def test_dry_run_only_issues_read_statements_without_locks_or_sequences(
    deps: AppDependencies,
    stored_initial_batch: None,
    samples_dir: Path,
    executed_statements: list[str],
) -> None:
    deps.ingestion_service.run(csv_request(samples_dir / "incremental", dry_run=True))

    assert executed_statements, "el dry-run debe leer el estado almacenado"
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in executed_statements)
    assert [s for s in executed_statements if NON_READ_ONLY.search(s)] == []


@pytest.mark.req("FR-004", "SC-003", "IMP-01")
def test_dry_run_with_a_failing_input_issues_no_statement_at_all(
    deps: AppDependencies, tmp_path: Path, executed_statements: list[str]
) -> None:
    report = deps.ingestion_service.run(
        ImportRequest(tickets_file=tmp_path / "no-existe.json", dry_run=True)
    )

    assert (report.status, report.exit_code) == ("failed", 1)
    assert executed_statements == []


@pytest.mark.req("FR-004", "SC-003", "IMP-01")
def test_dry_run_does_not_instantiate_the_embedding_provider(
    deps: AppDependencies, samples_dir: Path
) -> None:
    FakeEmbeddingProvider.reset_instantiations()

    deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json", dry_run=True)
    )

    assert FakeEmbeddingProvider.instantiations == 0


@pytest.mark.req("FR-004", "SC-003", "FR-022")
def test_dry_run_predicts_child_and_resolution_changes_without_applying_them(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    original = build_ticket(
        "INC1",
        history=[build_history_entry("J-1")],
        resolutions=[build_resolution("RES-1", solution="v1")],
    )
    first = write_json_batch(tmp_path, [original])
    assert deps.ingestion_service.run(ImportRequest(tickets_file=first)).exit_code == 0
    before = snapshot(db_engine)
    changed = original | {
        "description": "Descripción cambiada",
        "history": [build_history_entry("J-1"), build_history_entry("J-2", content="Nueva")],
        "resolutions": [build_resolution("RES-1", solution="v2")],
    }
    second = write_json_batch(tmp_path, [changed])

    report: ImportReport = deps.ingestion_service.run(
        ImportRequest(tickets_file=second, dry_run=True)
    )

    assert counts_of(report) == {
        "tickets": (0, 1, 0, 0),
        "history": (1, 0, 1, 0),
        "resolutions": (0, 1, 0, 0),
    }
    assert snapshot(db_engine).diff(before) == []
