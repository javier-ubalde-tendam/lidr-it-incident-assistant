"""Aceptación de US2 (validar un lote sin modificar datos) vía `main(argv)` de la CLI.

Un test por escenario US2-AS1…AS3 sobre PostgreSQL real y los datasets de `data/samples/`.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli.import_tickets import main
from incident_assistant.config import Settings
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import data_changes, scalar, snapshot
from tests.support.json_schema import validate_schema


class Cli:
    def __init__(self, deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> None:
        self._deps = deps
        self._capsys = capsys
        self.stderr = ""

    def run(self, *argv: str) -> tuple[int, dict[str, Any]]:
        code = main(["--output", "json", *argv], self._deps)
        captured = self._capsys.readouterr()
        self.stderr = captured.err
        return code, json.loads(captured.out)


@pytest.fixture
def cli(deps: AppDependencies, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(deps, capsys)


def initial_csv(samples_dir: Path) -> list[str]:
    return [
        "--file",
        str(samples_dir / "tickets-initial.csv"),
        "--history-file",
        str(samples_dir / "history-initial.csv"),
        "--resolutions-file",
        str(samples_dir / "resolutions-initial.csv"),
    ]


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


def comparable(report: dict[str, Any]) -> dict[str, Any]:
    """Informe sin los datos propios de cada ejecución (modo, identidad, instantes, duración)."""
    volatile = {"mode", "job_id", "started_at", "finished_at", "duration_ms"}
    return {key: value for key, value in report.items() if key not in volatile}


# --- US2-AS1 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-004", "IMP-01", "SC-003", "US2-AS1")
def test_us2_as1_dry_run_leaves_the_store_in_exactly_the_same_state(
    cli: Cli, db_engine: Engine, samples_dir: Path, contracts_dir: Path
) -> None:
    assert cli.run(*initial_csv(samples_dir))[0] == 0
    before = snapshot(db_engine)
    FakeEmbeddingProvider.reset_instantiations()

    outcomes = [
        cli.run("--dry-run", *incremental_csv(samples_dir)),
        cli.run(
            "--dry-run",
            "--file",
            str(samples_dir / "tickets-mixed-invalid.csv"),
            "--source-system",
            "demo",
        ),
    ]

    assert [code for code, _ in outcomes] == [0, 3]
    schema = json.loads((contracts_dir / "import-report.schema.json").read_text(encoding="utf-8"))
    for _, report in outcomes:
        assert (report["mode"], report["job_id"]) == ("dry_run", None)
        assert validate_schema(report, schema) == []
    assert snapshot(db_engine).diff(before) == []
    assert FakeEmbeddingProvider.instantiations == 0


@pytest.mark.req("FR-004", "FR-039", "US2-AS1")
def test_us2_as1_text_report_identifies_the_dry_run_mode(
    deps: AppDependencies, capsys: pytest.CaptureFixture[str], samples_dir: Path
) -> None:
    code = main(["--dry-run", *initial_csv(samples_dir)], deps)

    assert code == 0
    first_line = capsys.readouterr().out.splitlines()[0]
    assert "modo=dry_run" in first_line
    assert "estado=completed" in first_line


# --- US2-AS2 -----------------------------------------------------------------------------------


@pytest.mark.req("FR-004", "FR-041", "SC-003", "IMP-01", "US2-AS2")
@pytest.mark.parametrize("batch", ["incremental", "mixed"])
def test_us2_as2_dry_run_and_the_real_import_report_the_same_counts_errors_and_exit_code(
    cli: Cli, samples_dir: Path, batch: str
) -> None:
    if batch == "incremental":
        assert cli.run(*initial_csv(samples_dir))[0] == 0
        argv = incremental_csv(samples_dir)
    else:
        argv = ["--file", str(samples_dir / "tickets-mixed-invalid.csv"), "--source-system", "demo"]

    dry_code, dry = cli.run("--dry-run", *argv)
    real_code, real = cli.run(*argv)

    assert (dry["mode"], real["mode"]) == ("dry_run", "apply")
    assert dry_code == real_code
    assert comparable(dry) == comparable(real)
    assert dry["counts"]["errors"] == real["counts"]["errors"]
    assert dry["issues"] == real["issues"]


@pytest.mark.req("FR-004", "SC-003", "US2-AS2")
def test_us2_as2_dry_run_over_a_batch_that_was_already_imported_predicts_nothing_to_do(
    cli: Cli, samples_dir: Path
) -> None:
    argv = initial_csv(samples_dir)
    cli.run(*argv)

    code, dry = cli.run("--dry-run", *argv)

    assert code == 0
    assert dry["counts"]["tickets"] == {"created": 0, "updated": 0, "unchanged": 12, "rejected": 0}


# --- US2-AS3 -----------------------------------------------------------------------------------


def _unreadable(directory: Path) -> Path:
    path = directory / "directorio.json"
    path.mkdir()
    return path


def _unsupported(directory: Path) -> Path:
    path = directory / "lote.txt"
    path.write_text("no es un lote", encoding="utf-8")
    return path


def _empty_json(directory: Path) -> Path:
    path = directory / "vacio.json"
    path.write_text("", encoding="utf-8")
    return path


def _empty_csv(directory: Path) -> Path:
    path = directory / "vacio.csv"
    path.write_text("external_id,short_description,description,status,opened_at\n", "utf-8")
    return path


def _missing(directory: Path) -> Path:
    return directory / "no-existe.json"


@pytest.mark.req("FR-004", "FR-017b", "FR-041", "IMP-01", "US2-AS3")
@pytest.mark.parametrize(
    ("make_file", "code"),
    [
        (_missing, "file_not_found"),
        (_unreadable, "file_unreadable"),
        (_unsupported, "unsupported_format"),
        (_empty_json, "empty_file"),
        (_empty_csv, "empty_file"),
    ],
)
@pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "apply"])
def test_us2_as3_unusable_files_fail_with_an_identifiable_error_and_do_not_touch_the_data(
    cli: Cli,
    db_engine: Engine,
    samples_dir: Path,
    tmp_path: Path,
    make_file: Any,
    code: str,
    dry_run: bool,
) -> None:
    assert cli.run(*initial_csv(samples_dir))[0] == 0
    before = snapshot(db_engine)
    flags = ["--dry-run"] if dry_run else []
    argv = ["--file", str(make_file(tmp_path)), "--source-system", "demo"]

    exit_code, report = cli.run(*flags, *argv)

    assert (exit_code, report["status"], report["exit_code"]) == (1, "failed", 1)
    assert report["fatal_error"]["code"] == code
    assert [i["code"] for i in report["issues"]] == [code]
    assert counts_of_report(report)["tickets"] == (0, 0, 0, 0)
    assert report["mode"] == ("dry_run" if dry_run else "apply")
    assert data_changes(before, snapshot(db_engine)) == []
    if dry_run:
        assert snapshot(db_engine).diff(before) == []
    else:
        assert scalar(db_engine, "SELECT count(*) FROM ingestion_jobs WHERE status = 'failed'") == 1


def counts_of_report(report: dict[str, Any]) -> dict[str, tuple[int, ...]]:
    return {
        name: tuple(report["counts"][name].values())
        for name in ("tickets", "history", "resolutions")
    }


@pytest.mark.req("FR-004", "FR-017b", "FR-041")
def test_us2_as3_dry_run_against_an_unmigrated_database_fails_in_a_controlled_way(
    database_factory: Any, capsys: pytest.CaptureFixture[str], samples_dir: Path
) -> None:
    settings = Settings(database_url=database_factory(), embedding_provider="none")  # type: ignore[call-arg]
    unmigrated = build_dependencies(settings)
    try:
        code = main(
            ["--output", "json", "--dry-run", "--file", str(samples_dir / "tickets-initial.json")],
            unmigrated,
        )
    finally:
        unmigrated.close()

    report = json.loads(capsys.readouterr().out)
    assert (code, report["status"], report["fatal_error"]["code"]) == (
        1,
        "failed",
        "database_error",
    )
    assert report["job_id"] is None
