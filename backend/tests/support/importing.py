"""Utilidades para ejecutar importaciones reales en los tests de integración y aceptación."""

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import csv_batch, json_batch
from tests.support.db_snapshot import DbSnapshot, take_snapshot

DEMO = "demo"
JOB_TABLES = frozenset({"ingestion_jobs", "ingestion_job_issues"})


def write_json_batch(
    directory: Path, tickets: list[dict[str, Any]], source_system: str | None = DEMO
) -> Path:
    path = directory / "batch.json"
    path.write_text(json.dumps(json_batch(tickets, source_system), ensure_ascii=False), "utf-8")
    return path


def import_json(
    deps: AppDependencies,
    directory: Path,
    tickets: list[dict[str, Any]],
    *,
    source_system: str | None = DEMO,
    max_records: int | None = None,
) -> ImportReport:
    path = write_json_batch(directory, tickets, source_system)
    request = ImportRequest(tickets_file=path, max_records=max_records)
    return deps.ingestion_service.run(request)


def import_csv(
    deps: AppDependencies,
    directory: Path,
    tickets: list[dict[str, Any]],
    *,
    source_system: str | None = DEMO,
) -> ImportReport:
    tickets_path, history_path, resolutions_path = csv_batch(tickets, source_system).write(
        directory
    )
    request = ImportRequest(
        tickets_file=tickets_path, history_file=history_path, resolutions_file=resolutions_path
    )
    return deps.ingestion_service.run(request)


def rows(engine: Engine, sql: str, **params: Any) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [dict(row._mapping) for row in connection.execute(text(sql), params)]


def scalar(engine: Engine, sql: str, **params: Any) -> Any:
    with engine.connect() as connection:
        return connection.execute(text(sql), params).scalar()


def data_changes(before: DbSnapshot, after: DbSnapshot) -> list[str]:
    """Diferencias entre snapshots ignorando el registro de ejecuciones (jobs e incidencias)."""
    ignored_tables = {f"table:{name}" for name in JOB_TABLES}
    ignored_sequences = {f"sequence:{name}_id_seq" for name in JOB_TABLES}
    return [
        change for change in after.diff(before) if change not in ignored_tables | ignored_sequences
    ]


def snapshot(engine: Engine) -> DbSnapshot:
    return take_snapshot(engine)


def issue_signature(report: ImportReport) -> list[tuple[Any, ...]]:
    """Incidencias de error por registro, sin identificadores de ejecución."""
    return [
        (i.code, i.entity.value, i.position, i.source_key, i.field)
        for i in report.issues
        if i.severity.value == "error"
    ]


def counts_of(report: ImportReport) -> dict[str, tuple[int, ...]]:
    c = report.counts
    return {
        "tickets": (c.tickets.created, c.tickets.updated, c.tickets.unchanged, c.tickets.rejected),
        "history": (c.history.added, c.history.updated, c.history.unchanged, c.history.rejected),
        "resolutions": (
            c.resolutions.created,
            c.resolutions.new_versions,
            c.resolutions.unchanged,
            c.resolutions.rejected,
        ),
    }


def log_dump(caplog: pytest.LogCaptureFixture) -> str:
    """Todo lo capturado por los logs: mensajes, tracebacks con sus excepciones y campos extra."""
    formatter = logging.Formatter()
    return "\n".join(
        f"{formatter.format(record)}\n{record.__dict__!r}" for record in caplog.records
    )


def found_in(texts: Sequence[str], forbidden: Sequence[str]) -> list[str]:
    """Valores prohibidos que aparecen en alguno de los textos."""
    return [value for value in forbidden if any(value in text for text in texts)]


def tables_containing(engine: Engine, forbidden: Sequence[str]) -> list[str]:
    """Tablas de `public` en cuyas filas (cualquier columna, incl. JSONB y arrays) aparece algún
    valor prohibido."""
    found: set[str] = set()
    tables = rows(engine, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    for table in (row["tablename"] for row in tables):
        for value in forbidden:
            hits = scalar(
                engine,
                f'SELECT count(*) FROM "{table}" t WHERE to_jsonb(t)::text LIKE :pattern',
                pattern=f"%{value}%",
            )
            if hits:
                found.add(table)
    return sorted(found)
