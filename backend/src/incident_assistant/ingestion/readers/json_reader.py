"""Lector de lotes JSON (`schema_version` 1.0): un fichero con historial y resoluciones anidados.

Contrato: `contracts/batch-file-format.md` y `contracts/ticket-batch.schema.json`. Solo comprueba
la estructura; los errores dentro de un elemento rechazan únicamente ese registro y se devuelven
como `FieldProblem` para que la validación los traduzca en rechazos (FR-017, FR-017b).
"""

import json
from collections.abc import Mapping
from typing import Any

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.readers.base import (
    FieldProblem,
    RawBatch,
    RawRecord,
    ReadRequest,
    decode_text,
    read_file_bytes,
)

SUPPORTED_SCHEMA_VERSION = "1.0"
ROLE = FileRole.BATCH


def _malformed() -> StructuralError:
    return StructuralError("malformed_json", file_role=ROLE)


def _children(
    raw_list: object, parent_position: int
) -> tuple[list[RawRecord], tuple[FieldProblem, ...]]:
    """Registros hijo de la lista de un ticket; una lista que no lo es se reporta en el ticket."""
    if raw_list is None:
        return [], ()
    if not isinstance(raw_list, list):
        return [], (FieldProblem("invalid_type"),)
    records = []
    for index, item in enumerate(raw_list, start=1):
        if isinstance(item, Mapping):
            records.append(RawRecord(ROLE, index, dict(item), parent_position))
        else:
            problems = (FieldProblem("invalid_type"),)
            records.append(RawRecord(ROLE, index, {}, parent_position, problems))
    return records, ()


class JsonBatchReader:
    def read(self, request: ReadRequest) -> RawBatch:
        if request.tickets_file is None:
            raise StructuralError("file_not_found", file_role=ROLE)
        content = read_file_bytes(request.tickets_file, ROLE, request.max_file_bytes)
        text = decode_text(content, "utf-8-sig", ROLE)
        if not text.strip():
            raise StructuralError("empty_file", file_role=ROLE)
        try:
            root: Any = json.loads(text)
        except json.JSONDecodeError, RecursionError:
            raise _malformed() from None
        if not isinstance(root, dict):
            raise _malformed()
        if root.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
            raise StructuralError("unsupported_schema_version", file_role=ROLE)
        source_system = root.get("source_system")
        if source_system is not None and not isinstance(source_system, str):
            raise _malformed()
        tickets = root.get("tickets")
        if not isinstance(tickets, list):
            raise _malformed()
        if not tickets:
            raise StructuralError("empty_file", file_role=ROLE)
        return self._records(tickets, source_system)

    def _records(self, tickets: list[Any], source_system: str | None) -> RawBatch:
        ticket_records: list[RawRecord] = []
        history: list[RawRecord] = []
        resolutions: list[RawRecord] = []
        for position, item in enumerate(tickets, start=1):
            if not isinstance(item, dict):
                invalid = (FieldProblem("invalid_type"),)
                ticket_records.append(RawRecord(ROLE, position, {}, problems=invalid))
                continue
            fields = dict(item)
            entries, history_problem = _children(fields.pop("history", None), position)
            solutions, resolution_problem = _children(fields.pop("resolutions", None), position)
            problems = tuple(
                FieldProblem(problem.code, name)
                for name, found in (
                    ("history", history_problem),
                    ("resolutions", resolution_problem),
                )
                for problem in found
            )
            ticket_records.append(RawRecord(ROLE, position, fields, problems=problems))
            history.extend(entries)
            resolutions.extend(solutions)
        return RawBatch(
            tickets=tuple(ticket_records),
            history=tuple(history),
            resolutions=tuple(resolutions),
            batch_source_system=source_system,
        )
