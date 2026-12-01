"""Salida de las CLIs: informe legible (`text`) o documento del contrato (`json`).

Ningún formato incluye textos de tickets, datos personales ni secretos (FR-020).
"""

import json
from collections import Counter
from dataclasses import asdict

from incident_assistant.embeddings.models import IndexStats
from incident_assistant.ingestion.issues import Severity
from incident_assistant.ingestion.report import ImportReport, ReportIssue
from incident_assistant.text_safety import escape_control_characters

MAX_ISSUE_LINES = 200


def render_json(report: ImportReport) -> str:
    return report.model_dump_json(indent=2)


def render_text(report: ImportReport) -> str:
    counts = report.counts
    read = counts.records_read
    job = str(report.job_id) if report.job_id else "-"
    lines = [
        f"Importación {job}  modo={report.mode}  estado={report.status}  "
        f"duración={report.duration_ms / 1000:.1f} s"
    ]
    if report.inputs:
        files = " · ".join(
            f"{escape_control_characters(item.file_name)} ({item.format})" for item in report.inputs
        )
        lines.append(f"Ficheros: {files}")
    lines += [
        f"Tickets       leídos {read.tickets} · creados {counts.tickets.created} · "
        f"actualizados {counts.tickets.updated} · omitidos {counts.tickets.unchanged} · "
        f"rechazados {counts.tickets.rejected}",
        f"Historial     leídas {read.history} · añadidas {counts.history.added} · "
        f"actualizadas {counts.history.updated} · sin cambios {counts.history.unchanged} · "
        f"rechazadas {counts.history.rejected}",
        f"Resoluciones  leídas {read.resolutions} · creadas {counts.resolutions.created} · "
        f"nuevas versiones {counts.resolutions.new_versions} · "
        f"sin cambios {counts.resolutions.unchanged} · rechazadas {counts.resolutions.rejected}",
        f"Elegibilidad  pasan a elegibles {counts.eligibility.became_eligible} · "
        f"dejan de serlo {counts.eligibility.became_ineligible}",
        _indexing_line(report),
    ]
    if report.embedding_model and report.mode == "apply":
        usage = counts.embedding_usage
        lines.append(
            f"Proveedor     {report.embedding_model} · {usage.requests} peticiones · "
            f"{usage.input_tokens} tokens"
        )
    if counts.warnings:
        by_code = Counter(i.code for i in report.issues if i.severity is Severity.WARNING)
        summary = ", ".join(f"{code} {total}" for code, total in sorted(by_code.items()))
        lines.append(f"Advertencias  {counts.warnings} ({summary})")
    if report.issues:
        lines.append(
            "Errores y advertencias (fichero · posición · clave · campo · código · motivo):"
        )
        ordered = sorted(report.issues, key=lambda issue: issue.severity is Severity.WARNING)
        lines += [_issue_line(issue) for issue in ordered[:MAX_ISSUE_LINES]]
        if len(ordered) > MAX_ISSUE_LINES:
            lines.append(f"  … y {len(ordered) - MAX_ISSUE_LINES} más (usa --report-file)")
    return "\n".join(lines)


def _indexing_line(report: ImportReport) -> str:
    indexing = report.counts.indexing
    if report.mode == "dry_run":
        return (
            f"Indexación    se indexarían {indexing.would_index} tickets (sin llamar al proveedor)"
        )
    return (
        f"Indexación    tickets indexados {indexing.tickets_indexed} · "
        f"unidades {indexing.units_indexed} · chunks {indexing.chunks_written} · "
        f"fallos {indexing.failures} · pendientes {indexing.pending_remaining}"
    )


def _issue_line(issue: ReportIssue) -> str:
    cells = (
        issue.file_role.value if issue.file_role else "-",
        str(issue.position) if issue.position is not None else "-",
        escape_control_characters(issue.source_key) if issue.source_key else "-",
        escape_control_characters(issue.field) if issue.field else "-",
        issue.code,
        issue.message,
    )
    marker = "E" if issue.severity is Severity.ERROR else "W"
    return f"  {marker} " + " · ".join(cells)


def render(report: ImportReport, output: str) -> str:
    return render_json(report) if output == "json" else render_text(report)


def render_index_stats(stats: IndexStats, output: str) -> str:
    """Recuentos del índice (SC-005, SC-006); nunca incluye texto de tickets."""
    if output == "json":
        return json.dumps(asdict(stats), indent=2, ensure_ascii=False)

    def counts(values: dict[str, int]) -> str:
        return " · ".join(
            f"{escape_control_characters(key)} {total}" for key, total in values.items()
        )

    return "\n".join(
        [
            f"Chunks por tipo de unidad    {counts(stats.chunks_by_unit_type)}",
            f"Chunks por elegibilidad      {counts(stats.chunks_by_eligibility)}",
            f"Unidades por estado          {counts(stats.units_by_status)}",
            f"Chunks por modelo            {counts(stats.chunks_by_embedding_model) or '-'}",
            f"Tickets nunca elegibles con chunks  {stats.never_eligible_tickets_with_chunks}",
        ]
    )
