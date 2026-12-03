"""Incorporación opcional de resoluciones revisadas manualmente.

Las resoluciones nunca se infieren de los datos de origen: solo entran si una persona las ha
redactado y vinculado a comentarios de origen mediante sus identificadores estables.

Formato del fichero (JSON):

    {"resolutions": [{
        "id": "rev-0001",                          # obligatorio, único; estabiliza el external_id
        "ticket_external_id": "1004298",           # obligatorio, ticket de la selección
        "source_comment_ids": ["comment:211718014"],   # obligatorio, comentarios del ticket
        "solution": "...",                         # obligatorio
        "diagnosis": null, "notes": null, "resolved_at": null,
        "source_validation_status": "manual_review_unconfirmed"   # opcional; o synthetic_unreviewed
    }]}
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from adapters.base import TicketCandidate

from common.normalize import normalize_timestamp

REVIEW_STATUS = "manual_review_unconfirmed"
SYNTHETIC_STATUS = "synthetic_unreviewed"
# Nunca `technician_confirmed`: solo la futura MVP-13 puede confirmar resoluciones (FR-014).
ALLOWED_VALIDATION_STATUSES = frozenset({REVIEW_STATUS, SYNTHETIC_STATUS})
RESOLUTION_PREFIX = "reviewed:"


class ReviewedResolutionsError(ValueError):
    """Errores del fichero de revisión; los mensajes no incluyen texto de las resoluciones."""


def _text(entry: dict[str, Any], key: str, position: int, *, required: bool = False) -> str | None:
    value = entry.get(key)
    if value is None or value == "":
        if required:
            raise ReviewedResolutionsError(f"resolución #{position}: falta '{key}'")
        return None
    if not isinstance(value, str):
        raise ReviewedResolutionsError(f"resolución #{position}: '{key}' debe ser texto")
    return value.strip() or None


def apply_reviewed_resolutions(
    candidates: Sequence[TicketCandidate], path: Path
) -> tuple[int, int]:
    """Añade las resoluciones revisadas a los tickets; devuelve (resoluciones, tickets)."""
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError, json.JSONDecodeError:
        raise ReviewedResolutionsError(
            "fichero de resoluciones revisadas ilegible o no es JSON"
        ) from None
    entries = document.get("resolutions") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise ReviewedResolutionsError("la raíz debe ser un objeto con la lista 'resolutions'")
    by_ticket = {candidate.external_id: candidate for candidate in candidates}
    seen_ids: set[str] = set()
    touched: set[str] = set()
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ReviewedResolutionsError(f"resolución #{position}: debe ser un objeto")
        review_id = _text(entry, "id", position, required=True)
        ticket_id = _text(entry, "ticket_external_id", position, required=True)
        solution = _text(entry, "solution", position, required=True)
        if review_id in seen_ids:
            raise ReviewedResolutionsError(f"resolución #{position}: 'id' duplicado")
        seen_ids.add(review_id)  # type: ignore[arg-type]
        candidate = by_ticket.get(ticket_id)  # type: ignore[arg-type]
        if candidate is None:
            raise ReviewedResolutionsError(
                f"resolución #{position}: ticket no incluido en la selección"
            )
        sources = entry.get("source_comment_ids")
        if (
            not isinstance(sources, list)
            or not sources
            or not all(isinstance(s, str) for s in sources)
        ):
            raise ReviewedResolutionsError(f"resolución #{position}: 'source_comment_ids' inválido")
        unknown = [s for s in sources if s not in candidate.source_refs]
        if unknown:
            raise ReviewedResolutionsError(
                f"resolución #{position}: comentarios de origen no pertenecen al ticket"
            )
        resolved_raw = _text(entry, "resolved_at", position)
        resolved_at = normalize_timestamp(resolved_raw)
        if resolved_raw and resolved_at is None:
            raise ReviewedResolutionsError(f"resolución #{position}: 'resolved_at' inválido")
        validation_status = _text(entry, "source_validation_status", position) or REVIEW_STATUS
        if validation_status not in ALLOWED_VALIDATION_STATUSES:
            raise ReviewedResolutionsError(
                f"resolución #{position}: 'source_validation_status' no permitido"
            )
        notes = _text(entry, "notes", position)
        provenance = "Source comments: " + ", ".join(sorted(sources))
        candidate.ticket["resolutions"].append(
            {
                "external_id": f"{RESOLUTION_PREFIX}{review_id}",
                "solution": solution,
                "diagnosis": _text(entry, "diagnosis", position),
                "notes": f"{notes}\n{provenance}" if notes else provenance,
                "resolved_at": resolved_at,
                "resolved_by": None,
                "source_validation_status": validation_status,
            }
        )
        touched.add(candidate.external_id)
    return len(entries), len(touched)
