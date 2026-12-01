"""Utilidades compartidas por los tests unitarios de ingestión (sin base de datos)."""

import json
from pathlib import Path
from typing import Any

from incident_assistant.ingestion.readers.base import RawBatch, ReadRequest
from incident_assistant.ingestion.readers.csv_reader import CsvBatchReader
from incident_assistant.ingestion.readers.json_reader import JsonBatchReader
from tests.support.builders import csv_batch, json_batch

MAX_FILE_BYTES = 50 * 1024 * 1024


def json_request(path: Path, **overrides: Any) -> ReadRequest:
    values: dict[str, Any] = {
        "tickets_file": path,
        "history_file": None,
        "resolutions_file": None,
        "max_file_bytes": MAX_FILE_BYTES,
    }
    return ReadRequest(**(values | overrides))


def write_json(tmp_path: Path, payload: object, name: str = "batch.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def read_json_tickets(
    tmp_path: Path, tickets: list[dict[str, Any]], source_system: str | None = "demo"
) -> RawBatch:
    path = write_json(tmp_path, json_batch(tickets, source_system))
    return JsonBatchReader().read(json_request(path))


def read_csv_tickets(
    tmp_path: Path, tickets: list[dict[str, Any]], source_system: str | None = "demo"
) -> RawBatch:
    tickets_path, history_path, resolutions_path = csv_batch(tickets, source_system).write(tmp_path)
    request = ReadRequest(
        tickets_file=tickets_path,
        history_file=history_path,
        resolutions_file=resolutions_path,
        max_file_bytes=MAX_FILE_BYTES,
    )
    return CsvBatchReader().read(request)
