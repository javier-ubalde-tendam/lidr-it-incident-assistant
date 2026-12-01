"""Guarda del conjunto de escritura de la importación (data-model.md §5; FR-022; ✅ P-07).

Intercepta cada sentencia SQL que emite un `Engine`, reconoce las tablas que escribe y falla en
cuanto aparece una fuera del conjunto permitido, un borrado (salvo los chunks derivados del índice)
o una sentencia de esquema.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, event

ALLOWED_WRITE_TABLES = frozenset(
    {
        "tickets",
        "ticket_journal_entries",
        "ticket_resolutions",
        "ticket_resolution_versions",
        "index_documents",
        "index_chunks",
        "ingestion_jobs",
        "ingestion_job_issues",
    }
)

_WRITE = re.compile(
    r"""^\s*(?P<verb>INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?|COPY|MERGE\s+INTO)
        \s+(?:ONLY\s+)?"?(?:public"?\.\"?)?(?P<table>\w+)""",
    re.IGNORECASE | re.VERBOSE,
)
_SCHEMA_OR_LOCK = re.compile(
    r"^\s*(CREATE|ALTER|DROP|GRANT|REVOKE|LOCK|VACUUM|REINDEX|REFRESH|CALL|DO)\b", re.IGNORECASE
)
_FORBIDDEN_VERBS = ("DELETE", "TRUNCATE", "COPY", "MERGE")
# Dato derivado: la sustitución de las unidades de un texto cambiado borra sus chunks (FR-030).
ALLOWED_DELETE_TABLES = frozenset({"index_chunks"})


class WriteSetViolation(AssertionError):
    """La importación emitió una escritura que no le está permitida."""


def _flatten(parameters: object) -> list[object]:
    if isinstance(parameters, Mapping):
        return list(parameters.values())
    if isinstance(parameters, Sequence) and not isinstance(parameters, str | bytes):
        flat: list[object] = []
        for item in parameters:
            flat.extend(_flatten(item))
        return flat
    return [parameters]


class WriteSetGuard:
    """Registra las tablas escritas y las violaciones; `strict` las eleva en el acto."""

    def __init__(self, *, strict: bool = True) -> None:
        self._strict = strict
        self.written_tables: set[str] = set()
        self.violations: list[str] = []

    def inspect(self, statement: str, parameters: object) -> None:
        if _SCHEMA_OR_LOCK.match(statement):
            self._violation(f"sentencia de esquema o bloqueo: {statement[:60]}")
            return
        match = _WRITE.match(statement)
        if match is None:
            return
        verb = match.group("verb").split()[0].upper()
        table = match.group("table").lower()
        self.written_tables.add(table)
        if verb in _FORBIDDEN_VERBS and not (verb == "DELETE" and table in ALLOWED_DELETE_TABLES):
            self._violation(f"{verb} sobre {table}: la importación nunca borra ni copia en bloque")
        if table not in ALLOWED_WRITE_TABLES:
            self._violation(f"{verb} sobre la tabla no permitida {table}")
        values = _flatten(parameters)
        inserts_foreign_provenance = "technician_confirmed" in values or "imported" not in values
        if table == "ticket_resolutions" and verb == "INSERT" and inserts_foreign_provenance:
            self._violation("ticket_resolutions solo admite filas con provenance 'imported'")
        if (
            table == "ticket_resolution_versions"
            and verb == "UPDATE"
            and "ticket_resolutions.provenance" not in statement
        ):
            self._violation("las versiones solo se modifican si su resolución es importada")

    def _violation(self, message: str) -> None:
        self.violations.append(message)
        if self._strict:
            raise WriteSetViolation(message)


@contextmanager
def write_set_guard(engine: Engine, *, strict: bool = True) -> Iterator[WriteSetGuard]:
    guard = WriteSetGuard(strict=strict)

    def listener(
        _connection: Any, _cursor: Any, statement: str, parameters: object, *_args: Any
    ) -> None:
        guard.inspect(statement, parameters)

    event.listen(engine, "before_cursor_execute", listener)
    try:
        yield guard
    finally:
        event.remove(engine, "before_cursor_execute", listener)
