"""El dry-run predice exactamente lo que hará la importación real posterior (US2-AS2, SC-003)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from tests.support.importing import counts_of, scalar


def issues_of(report: ImportReport) -> list[tuple[Any, ...]]:
    """Todas las incidencias (errores y advertencias) sin identificadores de ejecución."""
    return [
        (
            i.severity.value,
            i.code,
            i.entity.value,
            i.file_role,
            i.position,
            i.source_key,
            i.field,
            i.message,
        )
        for i in report.issues
    ]


def dry_then_real(
    deps: AppDependencies, request: ImportRequest
) -> tuple[ImportReport, ImportReport]:
    dry = deps.ingestion_service.run(replace(request, dry_run=True))
    real = deps.ingestion_service.run(replace(request, dry_run=False))
    return dry, real


def assert_same_prediction(dry: ImportReport, real: ImportReport) -> None:
    assert (dry.mode, real.mode) == ("dry_run", "apply")
    assert counts_of(dry) == counts_of(real)
    assert dry.counts.records_read == real.counts.records_read
    assert dry.counts.eligibility == real.counts.eligibility
    assert (dry.counts.warnings, dry.counts.errors) == (real.counts.warnings, real.counts.errors)
    assert issues_of(dry) == issues_of(real)
    assert (dry.status, dry.exit_code) == (real.status, real.exit_code)
    assert dry.fatal_error == real.fatal_error


@pytest.mark.req("FR-004", "SC-003", "US2-AS2")
def test_mixed_batch_dry_run_matches_the_real_import_counts_and_errors(
    deps: AppDependencies, samples_dir: Path
) -> None:
    request = ImportRequest(
        tickets_file=samples_dir / "tickets-mixed-invalid.csv", source_system="demo"
    )

    dry, real = dry_then_real(deps, request)

    assert (dry.status, dry.exit_code) == ("completed_with_errors", 3)
    assert counts_of(dry)["tickets"] == (4, 0, 0, 4)
    assert dry.job_id is None
    assert real.job_id is not None
    assert_same_prediction(dry, real)


@pytest.mark.req("FR-004", "SC-003", "US2-AS2")
def test_incremental_dry_run_over_a_stored_batch_matches_the_real_import(
    deps: AppDependencies, samples_dir: Path
) -> None:
    initial = ImportRequest(
        tickets_file=samples_dir / "tickets-initial.csv",
        history_file=samples_dir / "history-initial.csv",
        resolutions_file=samples_dir / "resolutions-initial.csv",
    )
    deps.ingestion_service.run(initial)
    directory = samples_dir / "incremental"
    incremental = ImportRequest(
        tickets_file=directory / "tickets.csv",
        history_file=directory / "history.csv",
        resolutions_file=directory / "resolutions.csv",
    )

    dry, real = dry_then_real(deps, incremental)

    assert counts_of(dry) == {
        "tickets": (3, 6, 1, 0),
        "history": (2, 0, 2, 0),
        "resolutions": (3, 1, 1, 0),
    }
    assert dry.counts.eligibility.became_eligible == 3
    assert dry.counts.eligibility.became_ineligible == 1
    assert_same_prediction(dry, real)


@pytest.mark.req("FR-004", "SC-003", "US2-AS2")
def test_dry_run_of_an_already_imported_batch_predicts_everything_unchanged(
    deps: AppDependencies, samples_dir: Path
) -> None:
    request = ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    deps.ingestion_service.run(request)

    dry, real = dry_then_real(deps, request)

    assert counts_of(dry)["tickets"] == (0, 0, 12, 0)
    assert_same_prediction(dry, real)


@pytest.mark.req("FR-004", "FR-017b", "SC-003", "US2-AS2")
def test_batch_over_the_record_limit_fails_identically_in_both_modes(
    deps: AppDependencies, db_engine: Engine, samples_dir: Path
) -> None:
    request = ImportRequest(tickets_file=samples_dir / "tickets-initial.json", max_records=3)

    dry, real = dry_then_real(deps, request)

    assert dry.fatal_error is not None
    assert dry.fatal_error.code == "batch_too_large"
    assert_same_prediction(dry, real)
    assert scalar(db_engine, "SELECT count(*) FROM tickets") == 0
