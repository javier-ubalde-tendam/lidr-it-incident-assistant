"""Orquestación común: extracción -> límites -> selección -> lotes -> manifiesto e informe."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adapters.base import DatasetAdapter

from common import batch_writer, limits, report
from common.resolutions import apply_reviewed_resolutions
from common.selection import order_by_external_id, select_candidates


@dataclass(frozen=True)
class PrepareOptions:
    input_dir: Path
    output_dir: Path | None
    limit: int | None = None
    batch_size: int = 500
    seed: int = 1
    dataset_version: str | None = None
    analyze_only: bool = False
    overwrite: bool = False
    reviewed_resolutions: Path | None = None


def run(adapter: DatasetAdapter, options: PrepareOptions) -> dict[str, Any]:
    """Ejecuta el pipeline y devuelve el informe; en modo análisis no escribe nada."""
    if not options.analyze_only and options.output_dir is None:
        raise ValueError("--output es obligatorio salvo con --analyze")
    for name in adapter.source_files:
        if not (options.input_dir / name).is_file():
            raise FileNotFoundError(f"falta el fichero de origen {name} en {options.input_dir}")
    if not options.analyze_only and options.output_dir is not None:
        batch_writer.check_output_dir(options.output_dir, overwrite=options.overwrite)
    declared_version = options.dataset_version or (
        options.output_dir.name if options.output_dir else "unspecified"
    )
    source_files = report.describe_source_files(options.input_dir, adapter.source_files)
    extraction = adapter.extract(options.input_dir)

    length_exclusions: Counter[str] = Counter()
    eligible = []
    for candidate in extraction.candidates:
        violations = limits.length_violations(candidate.ticket)
        if violations:
            length_exclusions["field_length_exceeded"] += 1
        else:
            eligible.append(candidate)

    if options.analyze_only:
        selected = order_by_external_id(eligible)
    else:
        selected = select_candidates(eligible, options.limit, options.seed)
    resolutions_total = 0
    if options.reviewed_resolutions is not None and not options.analyze_only:
        resolutions_total, _ = apply_reviewed_resolutions(selected, options.reviewed_resolutions)
        for candidate in selected:
            if limits.length_violations(candidate.ticket):
                raise ValueError("una resolución revisada supera la longitud máxima de un campo")

    parameters = {
        "limit": options.limit,
        "seed": options.seed,
        "batch_size": options.batch_size,
        "reviewed_resolutions_file": (
            options.reviewed_resolutions.name if options.reviewed_resolutions else None
        ),
    }
    infos = None
    if not options.analyze_only and options.output_dir is not None:
        tickets = [candidate.ticket for candidate in selected]
        batches = batch_writer.split_batches(tickets, options.batch_size)
        batch_writer.prepare_output_dir(options.output_dir, overwrite=options.overwrite)
        infos = batch_writer.write_batches(options.output_dir, adapter.source_system, batches)

    document = report.build_report(
        adapter=adapter,
        declared_version=declared_version,
        parameters=parameters,
        source_files=source_files,
        extraction=extraction,
        eligible=len(eligible),
        length_exclusions=length_exclusions,
        selected=selected,
        batches=infos,
        resolutions_total=resolutions_total,
    )
    if infos is not None and options.output_dir is not None:
        manifest = report.build_manifest(
            adapter=adapter,
            declared_version=declared_version,
            batches=infos,
            report_file=batch_writer.REPORT_FILE,
        )
        (options.output_dir / batch_writer.REPORT_FILE).write_bytes(
            batch_writer.dump_json(document)
        )
        (options.output_dir / batch_writer.MANIFEST_FILE).write_bytes(
            batch_writer.dump_json(manifest)
        )
    return document
