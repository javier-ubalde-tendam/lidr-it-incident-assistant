"""Límites de la feature 001 que condicionan la generación de lotes.

Referencia: contracts/batch-file-format.md y contracts/ticket-batch.schema.json. Solo se usan para
dimensionar lotes y descartar de forma explícita tickets que no cabrían; la validación definitiva
sigue siendo `import_tickets.py --dry-run`.
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "1.0"
MAX_TICKETS_PER_BATCH = 10_000
MAX_FILE_BYTES = 50 * 1024 * 1024
BATCH_ENVELOPE_OVERHEAD_BYTES = 1024

_TICKET_LIMITS = {
    "external_id": 128,
    "short_description": 1000,
    "description": 100_000,
    "summary": 100_000,
    "status": 64,
    "category": 255,
    "priority": 64,
    "assignment_group": 255,
}
_HISTORY_LIMITS = {"external_id": 128, "author": 255, "content": 100_000}
_RESOLUTION_LIMITS = {
    "external_id": 128,
    "solution": 100_000,
    "diagnosis": 100_000,
    "notes": 100_000,
    "resolved_by": 255,
    "source_validation_status": 64,
}


def _exceeding(record: dict[str, Any], limits: dict[str, int], prefix: str) -> list[str]:
    return [
        f"{prefix}{name}"
        for name, maximum in limits.items()
        if isinstance(record.get(name), str) and len(record[name]) > maximum
    ]


def length_violations(ticket: dict[str, Any]) -> list[str]:
    """Nombres de campo (sin valores) cuya longitud supera el máximo del esquema."""
    found = _exceeding(ticket, _TICKET_LIMITS, "")
    for entry in ticket.get("history", []):
        found += _exceeding(entry, _HISTORY_LIMITS, "history.")
    for resolution in ticket.get("resolutions", []):
        found += _exceeding(resolution, _RESOLUTION_LIMITS, "resolutions.")
    return sorted(set(found))
