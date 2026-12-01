"""Contrato de lectura de lotes: protocolo `BatchReader`, `RawBatch` y utilidades comunes.

Las fuentes son sustituibles (Constitution V): un futuro conector ServiceNow producirá el mismo
`RawBatch`. Los lectores solo comprueban la estructura del fichero; la validación por registro
corresponde a `ingestion.validation`.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.limits import check_file_size

type FileFormat = Literal["csv", "json"]
type RequestedFormat = Literal["auto", "csv", "json"]

SUPPORTED_EXTENSIONS: dict[str, FileFormat] = {".csv": "csv", ".json": "json"}


@dataclass(frozen=True)
class ReadRequest:
    tickets_file: Path | None
    history_file: Path | None
    resolutions_file: Path | None
    max_file_bytes: int
    file_format: RequestedFormat = "auto"
    encoding: str = "utf-8-sig"
    delimiter: str = ","


@dataclass(frozen=True)
class FieldProblem:
    """Problema detectado al leer un registro; se traduce en su rechazo individual."""

    code: str
    field: str | None = None


@dataclass(frozen=True)
class RawRecord:
    """Registro sin validar. `position` es 1-based: fila de datos en CSV; índice del ticket en
    JSON o, para historial y resoluciones, índice dentro de la lista de su ticket."""

    file_role: FileRole
    position: int
    fields: Mapping[str, object]
    parent_position: int | None = None
    problems: tuple[FieldProblem, ...] = ()


@dataclass(frozen=True)
class BatchInput:
    role: FileRole
    file_name: str
    format: FileFormat
    sha256: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class RawBatch:
    tickets: tuple[RawRecord, ...]
    history: tuple[RawRecord, ...]
    resolutions: tuple[RawRecord, ...]
    batch_source_system: str | None = None


class BatchReader(Protocol):
    def read(self, request: ReadRequest) -> RawBatch: ...


def resolve_format(request: ReadRequest) -> FileFormat:
    """Formato efectivo del lote; `auto` se deduce de la extensión del fichero principal."""
    files = [
        path
        for path in (request.tickets_file, request.history_file, request.resolutions_file)
        if path is not None
    ]
    if not files:
        raise StructuralError("file_not_found")
    if request.file_format != "auto":
        resolved: FileFormat = request.file_format
    else:
        reference = request.tickets_file or files[0]
        found = SUPPORTED_EXTENSIONS.get(reference.suffix.lower())
        if found is None:
            raise StructuralError("unsupported_format")
        resolved = found
    if resolved == "json" and (request.history_file or request.resolutions_file):
        raise StructuralError("unsupported_format", file_role=FileRole.BATCH)
    return resolved


def input_files(request: ReadRequest, fmt: FileFormat) -> list[tuple[FileRole, Path]]:
    """Ficheros del lote con su rol en el formato efectivo."""
    if fmt == "json":
        return [(FileRole.BATCH, request.tickets_file)] if request.tickets_file else []
    candidates = (
        (FileRole.TICKETS, request.tickets_file),
        (FileRole.HISTORY, request.history_file),
        (FileRole.RESOLUTIONS, request.resolutions_file),
    )
    return [(role, path) for role, path in candidates if path is not None]


def read_file_bytes(path: Path, role: FileRole, max_file_bytes: int) -> bytes:
    """Lee el fichero completo tras comprobar existencia, tipo y tamaño máximo (FR-042)."""
    if not path.exists():
        raise StructuralError("file_not_found", file_role=role)
    try:
        if not path.is_file():
            raise StructuralError("file_unreadable", file_role=role)
        check_file_size(path.stat().st_size, max_file_bytes, file_role=role)
        return path.read_bytes()
    except OSError:
        raise StructuralError("file_unreadable", file_role=role) from None


def decode_text(content: bytes, encoding: str, role: FileRole) -> str:
    try:
        return content.decode(encoding)
    except UnicodeDecodeError:
        raise StructuralError("invalid_encoding", file_role=role) from None


def describe_inputs(request: ReadRequest) -> tuple[BatchInput, ...]:
    """Metadatos de los ficheros (sin contenido) para el informe y el registro de ejecución.

    Es de mejor esfuerzo: un fichero ilegible se describe sin huella ni tamaño, y un formato no
    resoluble no produce entradas (los errores los reporta la lectura).
    """
    try:
        fmt = resolve_format(request)
    except StructuralError:
        return ()
    described = []
    for role, path in input_files(request, fmt):
        sha256: str | None = None
        size: int | None = None
        try:
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    digest.update(chunk)
            sha256, size = digest.hexdigest(), path.stat().st_size
        except OSError:
            pass
        described.append(BatchInput(role, path.name, fmt, sha256, size))
    return tuple(described)
