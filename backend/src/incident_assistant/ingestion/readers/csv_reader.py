"""Lector de lotes CSV: hasta tres ficheros (tickets, historial, resoluciones) enlazados por clave.

Contrato: `contracts/batch-file-format.md`. El contenido se conserva como texto literal (FR-021):
nunca se interpreta ni se evalúa, incluidas las fórmulas tipo `=CMD(...)`.
"""

import csv
import io
from collections.abc import Iterator
from pathlib import Path

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.readers.base import (
    RawBatch,
    RawRecord,
    ReadRequest,
    decode_text,
    input_files,
    read_file_bytes,
    resolve_format,
)

REQUIRED_COLUMNS: dict[FileRole, tuple[str, ...]] = {
    FileRole.TICKETS: ("external_id", "short_description", "description", "status"),
    FileRole.HISTORY: ("ticket_external_id", "entry_at", "content"),
    FileRole.RESOLUTIONS: ("ticket_external_id", "solution"),
}

# Las descripciones admiten hasta 100.000 caracteres; el límite por defecto de `csv` es menor.
csv.field_size_limit(10 * 1024 * 1024)


def _malformed(role: FileRole) -> StructuralError:
    return StructuralError("malformed_csv", file_role=role)


def _rows(text: str, delimiter: str, role: FileRole) -> Iterator[list[str]]:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        yield from reader
    except csv.Error:
        raise _malformed(role) from None


class CsvBatchReader:
    def read(self, request: ReadRequest) -> RawBatch:
        if resolve_format(request) != "csv":
            raise StructuralError("unsupported_format")
        records: dict[FileRole, tuple[RawRecord, ...]] = {
            FileRole.TICKETS: (),
            FileRole.HISTORY: (),
            FileRole.RESOLUTIONS: (),
        }
        for role, path in input_files(request, "csv"):
            records[role] = self._read_file(path, role, request)
        if not any(records.values()):
            raise StructuralError("empty_file")
        return RawBatch(
            tickets=records[FileRole.TICKETS],
            history=records[FileRole.HISTORY],
            resolutions=records[FileRole.RESOLUTIONS],
        )

    def _read_file(self, path: Path, role: FileRole, request: ReadRequest) -> tuple[RawRecord, ...]:
        content = read_file_bytes(path, role, request.max_file_bytes)
        text = decode_text(content, request.encoding, role).removeprefix("\ufeff")
        rows = (row for row in _rows(text, request.delimiter, role) if row)
        header = next(rows, None)
        if header is None:
            raise StructuralError("empty_file", file_role=role)
        columns = [name.strip() for name in header]
        if len(set(columns)) != len(columns):
            raise _malformed(role)
        missing = [name for name in REQUIRED_COLUMNS[role] if name not in columns]
        if missing:
            raise StructuralError(
                "missing_required_columns", file_role=role, field=",".join(missing)[:64]
            )
        records = []
        for position, row in enumerate(rows, start=1):
            if len(row) > len(columns):
                raise _malformed(role)
            cells = row + [""] * (len(columns) - len(row))
            records.append(RawRecord(role, position, dict(zip(columns, cells, strict=True))))
        return tuple(records)
