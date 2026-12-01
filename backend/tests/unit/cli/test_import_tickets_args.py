import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from incident_assistant.cli.import_tickets import main, parse_args
from incident_assistant.ingestion.issues import Entity, FileRole, StructuralError, error_issue
from incident_assistant.ingestion.planner import PlanCounts
from incident_assistant.ingestion.report import ImportReport, build_report
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.ingestion.validation import EntityCounts

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def canned_report(status: str) -> ImportReport:
    issues = []
    fatal = None
    if status == "completed_with_errors":
        issues = [error_issue("unknown_status", Entity.TICKET, position=2, field="status")]
    if status == "failed":
        fatal = StructuralError("malformed_json", file_role=FileRole.BATCH).to_issue()
        issues = [fatal]
    return build_report(
        job_id=None,
        mode="apply",
        started_at=NOW,
        finished_at=NOW,
        app_version="0.1.0",
        source_system_param=None,
        inputs=[],
        read=EntityCounts(1, 0, 0),
        rejected=EntityCounts(1 if issues else 0, 0, 0),
        plan_counts=PlanCounts(tickets_created=1),
        issues=issues,
        fatal=fatal,
    )


class StubService:
    def __init__(self, report: ImportReport | Exception) -> None:
        self.report = report
        self.requests: list[ImportRequest] = []

    def run(self, request: ImportRequest) -> ImportReport:
        self.requests.append(request)
        if isinstance(self.report, Exception):
            raise self.report
        return self.report


def deps_with(service: StubService) -> Any:
    return SimpleNamespace(ingestion_service=service, close=lambda: None)


# --- Opciones de US1 (contracts/cli-import-tickets.md) ------------------------------------------


@pytest.mark.req("FR-001", "FR-003", "IMP-01")
def test_defaults_for_a_single_file() -> None:
    args = parse_args(["--file", "lote.csv"])

    assert args.output == "text"
    assert args.report_file is None
    assert args.verbose is False
    assert args.request == ImportRequest(
        tickets_file=Path("lote.csv"),
        history_file=None,
        resolutions_file=None,
        file_format="auto",
        source_system=None,
        encoding="utf-8-sig",
        delimiter=",",
        max_records=None,
    )


@pytest.mark.req("FR-001", "FR-003", "IMP-01")
def test_all_options_are_parsed() -> None:
    args = parse_args(
        [
            "--file",
            "/data/t.csv",
            "--history-file",
            "/data/h.csv",
            "--resolutions-file",
            "/data/r.csv",
            "--format",
            "csv",
            "--source-system",
            "servicenow-demo",
            "--encoding",
            "cp1252",
            "--delimiter",
            ";",
            "--max-records",
            "500",
            "--output",
            "json",
            "--report-file",
            "/reports/informe.json",
            "-v",
        ]
    )

    assert args.request == ImportRequest(
        tickets_file=Path("/data/t.csv"),
        history_file=Path("/data/h.csv"),
        resolutions_file=Path("/data/r.csv"),
        file_format="csv",
        source_system="servicenow-demo",
        encoding="cp1252",
        delimiter=";",
        max_records=500,
    )
    assert (args.output, args.report_file, args.verbose) == (
        "json",
        Path("/reports/informe.json"),
        True,
    )


@pytest.mark.req("FR-002b", "FR-003")
def test_history_or_resolutions_alone_are_valid() -> None:
    assert parse_args(["--history-file", "h.csv"]).request.tickets_file is None
    assert parse_args(["--resolutions-file", "r.csv"]).request.resolutions_file == Path("r.csv")


@pytest.mark.req("FR-041")
@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--file", "t.csv", "--format", "xml"],
        ["--file", "t.csv", "--output", "yaml"],
        ["--file", "t.csv", "--max-records", "0"],
        ["--file", "t.csv", "--max-records", "muchos"],
        ["--file", "t.csv", "--delimiter", ";;"],
        ["--file", "t.csv", "--delimiter", ""],
        ["--file", "t.csv", "--encoding", "codificacion-inexistente"],
        ["--file", "t.csv", "--opcion-desconocida"],
        ["--file", "t.json", "--history-file", "h.csv"],
        ["--file", "t.json", "--resolutions-file", "r.csv"],
        ["--file", "t.csv", "--format", "json", "--history-file", "h.csv"],
        ["--history-file", "h.csv", "--format", "json"],
    ],
)
def test_usage_errors_exit_with_code_2_and_touch_nothing(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    service = StubService(canned_report("completed"))

    assert main(argv, deps_with(service)) == 2

    assert service.requests == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "usage" in captured.err.lower()


@pytest.mark.req("FR-004", "FR-041", "IMP-01")
def test_dry_run_is_off_by_default_and_enabled_by_its_flag() -> None:
    assert parse_args(["--file", "t.csv"]).request.dry_run is False
    assert parse_args(["--file", "t.csv", "--dry-run"]).request.dry_run is True


@pytest.mark.req("FR-004", "FR-041")
def test_dry_run_requires_the_same_input_arguments_as_a_real_import() -> None:
    assert main(["--dry-run"], deps_with(StubService(canned_report("completed")))) == 2
    assert (
        main(
            ["--dry-run", "--file", "t.json", "--history-file", "h.csv"],
            deps_with(StubService(canned_report("completed"))),
        )
        == 2
    )


@pytest.mark.req("FR-004", "FR-041")
def test_dry_run_request_reaches_the_service_and_its_exit_code_is_returned(
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = StubService(canned_report("completed_with_errors"))

    code = main(["--file", "t.csv", "--dry-run", "--output", "json"], deps_with(service))

    assert code == 3
    [request] = service.requests
    assert request.dry_run is True
    assert json.loads(capsys.readouterr().out)["status"] == "completed_with_errors"


@pytest.mark.req("FR-004", "FR-041")
def test_dry_run_unexpected_errors_exit_with_code_1(
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = StubService(RuntimeError("boom"))

    assert main(["--file", "t.csv", "--dry-run"], deps_with(service)) == 1

    assert "RuntimeError" in capsys.readouterr().err


# --- Códigos de salida e informe --------------------------------------------------------------


@pytest.mark.req("FR-041", "FR-039")
@pytest.mark.parametrize(
    ("status", "exit_code"),
    [("completed", 0), ("completed_with_errors", 3), ("failed", 1)],
)
def test_exit_code_follows_the_report_status(
    status: str, exit_code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    service = StubService(canned_report(status))

    assert main(["--file", "t.csv", "--output", "json"], deps_with(service)) == exit_code

    report = json.loads(capsys.readouterr().out)
    assert (report["status"], report["exit_code"]) == (status, exit_code)
    assert len(service.requests) == 1


@pytest.mark.req("FR-039", "FR-020")
def test_text_output_summarizes_counts_and_errors_by_position(
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = StubService(canned_report("completed_with_errors"))

    main(["--file", "t.csv"], deps_with(service))

    out = capsys.readouterr().out
    assert "estado=completed_with_errors" in out
    assert "creados 1" in out
    assert "rechazados 1" in out
    assert "unknown_status" in out
    assert "status" in out
    assert "Estado de origen no reconocido." in out


@pytest.mark.req("FR-039")
def test_report_file_receives_the_json_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = canned_report("completed")
    destination = tmp_path / "informe.json"

    code = main(
        ["--file", "t.csv", "--report-file", str(destination)], deps_with(StubService(report))
    )

    assert code == 0
    assert json.loads(destination.read_text(encoding="utf-8")) == json.loads(
        report.model_dump_json()
    )
    assert "estado=completed" in capsys.readouterr().out


@pytest.mark.req("FR-041")
def test_unexpected_errors_exit_with_code_1_without_leaking_their_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_text = "texto-del-ticket-que-no-debe-aparecer"
    service = StubService(RuntimeError(secret_text))

    assert main(["--file", "t.csv"], deps_with(service)) == 1

    captured = capsys.readouterr()
    assert secret_text not in captured.out + captured.err
    assert "RuntimeError" in captured.err


# --- Opción `--no-index` (bloque E2) -----------------------------------------------------------


@pytest.mark.req("FR-031", "FR-004")
def test_indexing_is_enabled_by_default() -> None:
    assert parse_args(["--file", "t.csv"]).request.index is True


@pytest.mark.req("FR-031", "FR-004")
def test_no_index_disables_indexing_and_combines_with_dry_run() -> None:
    plain = parse_args(["--file", "t.csv", "--no-index"]).request
    both = parse_args(["--file", "t.csv", "--no-index", "--dry-run"]).request

    assert plain.index is False and plain.dry_run is False
    assert both.index is False and both.dry_run is True


@pytest.mark.req("FR-031")
def test_no_index_reaches_the_service() -> None:
    service = StubService(canned_report("completed"))

    main(["--file", "t.csv", "--no-index"], deps_with(service))

    assert [request.index for request in service.requests] == [False]
