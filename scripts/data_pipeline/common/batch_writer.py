"""Generación de lotes JSON canónicos (`schema_version` 1.0) y gestión del directorio de salida."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common.limits import (
    BATCH_ENVELOPE_OVERHEAD_BYTES,
    MAX_FILE_BYTES,
    MAX_TICKETS_PER_BATCH,
    SCHEMA_VERSION,
)

BATCH_FILE_TEMPLATE = "batch-{number:04d}.json"
MANIFEST_FILE = "manifest.json"
REPORT_FILE = "transformation-report.json"
_GENERATED_PATTERNS = ("batch-*.json", MANIFEST_FILE, REPORT_FILE)


@dataclass(frozen=True)
class BatchInfo:
    file: str
    tickets: int
    size_bytes: int
    sha256: str


def dump_json(document: Any) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _estimated_size(ticket: dict[str, Any]) -> int:
    rendered = json.dumps(ticket, ensure_ascii=False, indent=2).encode("utf-8")
    return len(rendered) + 4 * (rendered.count(b"\n") + 1) + 2


def split_batches(
    tickets: Sequence[dict[str, Any]],
    batch_size: int,
    max_bytes: int = MAX_FILE_BYTES,
) -> list[list[dict[str, Any]]]:
    """Reparte los tickets en orden respetando el máximo de tickets y el tamaño de fichero."""
    if not 1 <= batch_size <= MAX_TICKETS_PER_BATCH:
        raise ValueError(f"batch_size debe estar entre 1 y {MAX_TICKETS_PER_BATCH}")
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_bytes = BATCH_ENVELOPE_OVERHEAD_BYTES
    for ticket in tickets:
        size = _estimated_size(ticket)
        if size + BATCH_ENVELOPE_OVERHEAD_BYTES > max_bytes:
            raise ValueError("un ticket individual supera el tamaño máximo de fichero")
        if current and (len(current) >= batch_size or current_bytes + size > max_bytes):
            batches.append(current)
            current, current_bytes = [], BATCH_ENVELOPE_OVERHEAD_BYTES
        current.append(ticket)
        current_bytes += size
    if current:
        batches.append(current)
    return batches


def _existing_results(output_dir: Path) -> list[Path]:
    return [path for pattern in _GENERATED_PATTERNS for path in output_dir.glob(pattern)]


def check_output_dir(output_dir: Path, *, overwrite: bool) -> None:
    if _existing_results(output_dir) and not overwrite:
        raise FileExistsError(
            f"{output_dir} ya contiene resultados; usa --overwrite para reemplazarlos"
        )


def prepare_output_dir(output_dir: Path, *, overwrite: bool) -> None:
    """Crea el directorio de salida sin pisar resultados previos salvo `overwrite` explícito."""
    check_output_dir(output_dir, overwrite=overwrite)
    for path in _existing_results(output_dir):
        path.unlink()
    output_dir.mkdir(parents=True, exist_ok=True)


def write_batches(
    output_dir: Path,
    source_system: str,
    batches: Iterable[Sequence[dict[str, Any]]],
    max_bytes: int = MAX_FILE_BYTES,
) -> list[BatchInfo]:
    infos: list[BatchInfo] = []
    for number, tickets in enumerate(batches, start=1):
        payload = dump_json(
            {
                "schema_version": SCHEMA_VERSION,
                "source_system": source_system,
                "tickets": list(tickets),
            }
        )
        if len(payload) > max_bytes:
            raise ValueError("el lote generado supera el tamaño máximo de fichero")
        name = BATCH_FILE_TEMPLATE.format(number=number)
        (output_dir / name).write_bytes(payload)
        infos.append(
            BatchInfo(name, len(tickets), len(payload), hashlib.sha256(payload).hexdigest())
        )
    return infos
