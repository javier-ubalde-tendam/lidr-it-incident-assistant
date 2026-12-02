"""Informes y manifiestos del pipeline.

Contienen únicamente recuentos, nombres de fichero, tamaños y hashes: nunca texto de tickets.
Son deterministas (sin marcas de tiempo) para que la misma entrada y configuración produzcan
exactamente los mismos ficheros.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from adapters.base import DatasetAdapter, Extraction, TicketCandidate

from common.batch_writer import BatchInfo
from common.limits import SCHEMA_VERSION

REPORT_VERSION = "1.0"
_OPTIONAL_FIELDS = (
    "summary", "category", "priority", "assignment_group", "opened_at", "resolved_at", "closed_at",
)  # fmt: skip


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def describe_source_files(input_dir: Path, names: Sequence[str]) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "size_bytes": (input_dir / name).stat().st_size,
            "sha256": sha256_file(input_dir / name),
        }
        for name in names
    ]


def _distribution(candidates: Sequence[TicketCandidate], field: str) -> dict[str, int]:
    counts = Counter(str(c.ticket.get(field) or "null") for c in candidates)
    return dict(sorted(counts.items()))


def build_report(
    *,
    adapter: DatasetAdapter,
    declared_version: str,
    parameters: dict[str, Any],
    source_files: list[dict[str, Any]],
    extraction: Extraction,
    eligible: int,
    length_exclusions: Counter[str],
    selected: Sequence[TicketCandidate],
    batches: Sequence[BatchInfo] | None,
    resolutions_total: int,
) -> dict[str, Any]:
    reasons = Counter(extraction.exclusions) + length_exclusions
    totals: Counter[str] = Counter()
    for candidate in selected:
        totals.update(candidate.counters)
    history = [entry for c in selected for entry in c.ticket["history"]]
    transformed = len(selected) if batches is not None else 0
    report: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "mode": "prepare" if batches is not None else "analyze",
        "contains_ticket_text": False,
        "dataset": {"name": adapter.dataset_name, "declared_version": declared_version},
        "adapter": {
            "name": adapter.name,
            "transform_version": adapter.transform_version,
            "source_system": adapter.source_system,
        },
        "canonical_schema_version": SCHEMA_VERSION,
        "parameters": parameters,
        "source_files": source_files,
        "source_stats": extraction.source_stats,
        "tickets": {
            "read": extraction.tickets_read,
            "excluded": extraction.tickets_read - eligible,
            "eligible": eligible,
            "selected": len(selected),
            "not_selected_by_limit": eligible - len(selected),
            "transformed": transformed,
        },
        "exclusion_reasons": dict(sorted(reasons.items())),
        "reconstruction": dict(sorted(totals.items())),
        "history_entries": {
            "total": len(history),
            "comments": sum(1 for e in history if e["entry_type"] == "comment"),
            "system_changes": sum(1 for e in history if e["external_id"].startswith("change:")),
        },
        "resolutions": {
            "tickets_with_resolutions": sum(1 for c in selected if c.ticket["resolutions"]),
            "reviewed_resolutions_total": resolutions_total,
        },
        "absent_fields": {
            name: sum(1 for c in selected if c.ticket.get(name) is None)
            for name in _OPTIONAL_FIELDS
        },
        "derived_fields": adapter.field_derivations,
        "selected_distribution": {
            name: _distribution(selected, name) for name in ("status", "category", "priority")
        },
    }
    if batches is not None:
        report["batches"] = [info_to_dict(info) for info in batches]
    return report


def info_to_dict(info: BatchInfo) -> dict[str, Any]:
    return {
        "file": info.file,
        "tickets": info.tickets,
        "size_bytes": info.size_bytes,
        "sha256": info.sha256,
    }


def build_manifest(
    *,
    adapter: DatasetAdapter,
    declared_version: str,
    batches: Sequence[BatchInfo],
    report_file: str,
) -> dict[str, Any]:
    return {
        "manifest_version": "1.0",
        "canonical_schema_version": SCHEMA_VERSION,
        "dataset": {"name": adapter.dataset_name, "declared_version": declared_version},
        "adapter": {"name": adapter.name, "transform_version": adapter.transform_version},
        "source_system": adapter.source_system,
        "transformation_report": report_file,
        "batches": [info_to_dict(info) for info in batches],
    }
