"""Salida de `kb_query search` y `kb_query resolutions`: texto o JSON del contrato.

Contrato: contracts/cli-kb-query.md. El JSON conserva las claves del contrato; el texto escapa los
caracteres de control del contenido (extractos y soluciones proceden de datos no confiables).
La consulta nunca se reproduce: solo su tipo y, en consultas por ticket, su identidad (FR-020).
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from incident_assistant.resolutions.views import (
    ResolutionLookup,
    ResolutionVersionView,
    ResolutionView,
)
from incident_assistant.retrieval.models import SearchResponse
from incident_assistant.text_safety import escape_control_characters

PROVENANCE_CONFIRMED = "technician_confirmed"


@dataclass(frozen=True)
class SearchQuery:
    kind: Literal["text", "ticket"]
    ticket_id: int | None = None
    source_key: str | None = None


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _dump(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False)


def _one_line(value: str) -> str:
    return escape_control_characters(" ".join(value.split()))


def _block(value: str, indent: str) -> str:
    lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(f"{indent}{escape_control_characters(line)}" for line in lines)


# --- search ------------------------------------------------------------------------------------


def search_document(query: SearchQuery, response: SearchResponse) -> dict[str, Any]:
    return {
        "query": {
            "kind": query.kind,
            "ticket_id": query.ticket_id,
            "source_key": query.source_key,
            "top_k": response.top_k,
            "min_similarity": response.min_similarity,
        },
        "embedding_model": response.embedding_model,
        "status": response.status,
        "results": [
            {
                "rank": rank,
                "ticket_id": result.ticket_id,
                "source_key": result.source_key,
                "similarity": result.similarity,
                "matched_unit_type": result.matched_unit_type,
                "chunk_no": result.chunk_no,
                "excerpt": result.excerpt,
            }
            for rank, result in enumerate(response.results, start=1)
        ],
    }


def render_search(query: SearchQuery, response: SearchResponse, output: str) -> str:
    if output == "json":
        return _dump(search_document(query, response))
    origin = "texto libre"
    if query.kind == "ticket":
        origin = f"ticket {_one_line(query.source_key or '-')} (id {query.ticket_id})"
    threshold = "-" if response.min_similarity is None else f"{response.min_similarity}"
    lines = [
        f"Consulta: {origin} · top_k={response.top_k} · umbral={threshold} · "
        f"modelo={response.embedding_model}"
    ]
    if response.status == "no_results":
        lines.append("Sin antecedentes similares (no_results).")
        return "\n".join(lines)
    lines.append(f"Antecedentes similares: {len(response.results)}")
    for rank, result in enumerate(response.results, start=1):
        lines.append(
            f"{rank:>3}. {result.similarity:.4f}  {_one_line(result.source_key)} "
            f"(id {result.ticket_id})  {result.matched_unit_type}#{result.chunk_no}"
        )
        lines.append(f"       {_one_line(result.excerpt)}")
    return "\n".join(lines)


# --- resolutions -------------------------------------------------------------------------------


def _resolution_document(
    view: ResolutionView, history: Sequence[ResolutionVersionView] | None
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "resolution_id": view.resolution_id,
        "provenance": view.provenance,
        "validation_status": view.validation_status,
        "solution_text": view.solution_text,
        "diagnosis": view.diagnosis,
        "notes": view.notes,
        "version_no": view.version_no,
    }
    if view.provenance == PROVENANCE_CONFIRMED:
        document["confirmed_by_user_id"] = view.confirmed_by_user_id
        document["confirmed_at"] = _iso(view.confirmed_at)
    else:
        document |= {
            "source_system": view.source_system,
            "external_id": view.external_id,
            "source_ordinal": view.source_ordinal,
            "source_validation_status": view.source_validation_status,
            "resolved_at_source": _iso(view.resolved_at_source),
            "resolved_by_source": view.resolved_by_source,
            "ingestion_job_id": str(view.ingestion_job_id) if view.ingestion_job_id else None,
        }
    if history is not None:
        document["history"] = [
            {
                "version_no": version.version_no,
                "superseded_at": _iso(version.superseded_at),
                "superseded_by_job_id": (
                    str(version.superseded_by_job_id) if version.superseded_by_job_id else None
                ),
            }
            for version in history
            if not version.is_current
        ]
    return document


def resolutions_document(
    lookup: ResolutionLookup,
    *,
    requested_ticket_id: int | None,
    requested_source_key: str | None,
    histories: Mapping[int, Sequence[ResolutionVersionView]] | None = None,
) -> dict[str, Any]:
    found = lookup.status != "ticket_not_found"
    return {
        "ticket": {
            "ticket_id": lookup.ticket_id if found else requested_ticket_id,
            "source_key": lookup.source_key if found else requested_source_key,
        },
        "status": lookup.status,
        "resolutions": [
            _resolution_document(
                view, None if histories is None else histories.get(view.resolution_id, ())
            )
            for view in lookup.resolutions
        ],
    }


def render_resolutions(
    lookup: ResolutionLookup,
    output: str,
    *,
    requested_ticket_id: int | None,
    requested_source_key: str | None,
    histories: Mapping[int, Sequence[ResolutionVersionView]] | None = None,
) -> str:
    document = resolutions_document(
        lookup,
        requested_ticket_id=requested_ticket_id,
        requested_source_key=requested_source_key,
        histories=histories,
    )
    if output == "json":
        return _dump(document)
    ticket = document["ticket"]
    label = _one_line(str(ticket["source_key"] or "-"))
    header = (
        f"Ticket {label} (id {ticket['ticket_id'] if ticket['ticket_id'] is not None else '-'})"
    )
    if lookup.status == "ticket_not_found":
        return f"{header}: ticket no encontrado (ticket_not_found)."
    if lookup.status == "no_resolutions":
        return f"{header}: sin resoluciones (no_resolutions)."
    lines = [f"{header}: {len(lookup.resolutions)} resolución(es)"]
    for number, view in enumerate(lookup.resolutions, start=1):
        lines.extend(_resolution_lines(number, view, histories))
    return "\n".join(lines)


def _resolution_lines(
    number: int,
    view: ResolutionView,
    histories: Mapping[int, Sequence[ResolutionVersionView]] | None,
) -> list[str]:
    origin = (
        f"confirmada por el usuario {view.confirmed_by_user_id} el {_iso(view.confirmed_at)}"
        if view.provenance == PROVENANCE_CONFIRMED
        else f"origen {_one_line(view.source_system or '-')}:"
        f"{_one_line(view.external_id or f'#{view.source_ordinal}')} · "
        f"lote {view.ingestion_job_id or '-'}"
    )
    lines = [
        f"[{number}] resolución {view.resolution_id} · {view.provenance} · "
        f"{view.validation_status} · v{view.version_no} · {origin}",
        "    Solución:",
        _block(view.solution_text, "      "),
    ]
    if view.diagnosis:
        lines += ["    Diagnóstico:", _block(view.diagnosis, "      ")]
    if view.notes:
        lines += ["    Notas:", _block(view.notes, "      ")]
    if histories is not None:
        previous = [v for v in histories.get(view.resolution_id, ()) if not v.is_current]
        if not previous:
            lines.append("    Historial: sin versiones anteriores")
        for version in previous:
            lines.append(
                f"    Historial: v{version.version_no} sustituida el {_iso(version.superseded_at)} "
                f"por el lote {version.superseded_by_job_id or '-'}"
            )
    return lines
