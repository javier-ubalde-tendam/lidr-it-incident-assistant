"""Límites de lote aplicados antes de procesar (FR-042; P-08).

El tope de 10.000 se aplica al número de tickets del lote; el de 50 MB, a cada fichero.
"""

from dataclasses import dataclass

from incident_assistant.ingestion.issues import FileRole, StructuralError

BYTES_PER_MB = 1024 * 1024


@dataclass(frozen=True)
class ImportLimits:
    max_records: int
    max_file_bytes: int

    @classmethod
    def from_megabytes(cls, *, max_records: int, max_file_mb: int) -> ImportLimits:
        return cls(max_records=max_records, max_file_bytes=max_file_mb * BYTES_PER_MB)


def check_file_size(size_bytes: int, max_file_bytes: int, *, file_role: FileRole) -> None:
    if size_bytes > max_file_bytes:
        raise StructuralError("file_too_large", file_role=file_role)


def check_ticket_count(ticket_count: int, max_records: int) -> None:
    if ticket_count > max_records:
        raise StructuralError("batch_too_large")
