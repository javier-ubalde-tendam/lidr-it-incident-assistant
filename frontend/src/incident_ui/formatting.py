"""Presentación de datos de tickets: textos seguros, fechas y etiquetas en español."""

import re
from datetime import UTC, datetime

NOT_AVAILABLE = "No disponible"

STATUS_LABELS = {
    "new": "Nuevo",
    "in_progress": "En curso",
    "on_hold": "En espera",
    "resolved": "Resuelto",
    "closed": "Cerrado",
    "canceled": "Cancelado",
}
ENTRY_TYPE_LABELS = {
    "comment": "Comentario",
    "work_note": "Nota de trabajo",
}
SYSTEM_EVENT_LABEL = "Evento del sistema"
DECISION_LABELS = {
    "approved": "Aprobada",
    "modified": "Modificada",
    "rejected": "Rechazada",
}
PROVENANCE_LABELS = {
    "imported": "Importada",
    "technician_confirmed": "Confirmada por técnico",
}
VALIDATION_LABELS = {
    "not_validated_by_technician": "No validada por un técnico",
    "technician_confirmed": "Confirmada por técnico",
}

_ALWAYS_SPECIAL = re.compile(r"[\\`*_{}\[\]#!|~$<>&@]|:(?=//|[A-Za-z0-9_+\-]*[\[:])")
_LINE_START_MARKER = re.compile(r"(?m)^([ \t]*)(?:([-+=])|(\d+)([.)]))(?=[ \t\-=]|$)")
_SINGLE_NEWLINE = re.compile(r"(?<!\n)\n(?!\n)")
_ANONYMISATION_MARKER = re.compile(r"\bph_[A-Za-z0-9_]+")


def text_or_none(value: str | None) -> str | None:
    """Los textos ausentes o en blanco se tratan como no informados."""
    if value is None or not value.strip():
        return None
    return value


def _escape_line_start(match: re.Match[str]) -> str:
    indent, symbol, digits, punctuation = match.groups()
    if symbol:
        return f"{indent}\\{symbol}"
    return f"{indent}{digits}\\{punctuation}"


def escape_markdown(text: str) -> str:
    """Muestra un texto de ticket tal cual: sin formato, listas, enlaces ni fórmulas."""
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    escaped = _ALWAYS_SPECIAL.sub(lambda match: "\\" + match.group(0), normalised)
    escaped = _LINE_START_MARKER.sub(_escape_line_start, escaped)
    return _SINGLE_NEWLINE.sub("  \n", escaped)


def or_not_available(value: str | None) -> str:
    return escape_markdown(text_or_none(value) or NOT_AVAILABLE)


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return NOT_AVAILABLE
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def has_anonymization_markers(*texts: str | None) -> bool:
    return any(_ANONYMISATION_MARKER.search(text) for text in texts if text)


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


# --- Análisis de IA (T029) -------------------------------------------------------------------

ANALYSIS_STATUS_LABELS = {
    "running": "En curso",
    "completed": "Completado",
    "partially_completed": "Parcial",
    "limit_reached": "Límite alcanzado",
    "failed": "Fallido",
}
STAGE_STATUS_LABELS = {
    "pending": "Pendiente",
    "running": "En curso",
    "completed": "Completada",
    "limit_reached": "Límite alcanzado",
    "failed": "No completada",
    "skipped": "Omitida",
}
STAGE_NAMES = {"triage": "Triage", "investigator": "Investigador"}
REASON_LABELS = {
    "llm_unavailable": "El proveedor de IA no está disponible.",
    "llm_rejected": "El proveedor de IA rechazó la petición.",
    "llm_error": "El proveedor de IA devolvió un error.",
    "llm_not_configured": "No hay un modelo de lenguaje configurado.",
    "stage_timeout": "La etapa superó su tiempo máximo.",
    "analysis_timeout": "El análisis superó su tiempo máximo.",
    "limit_reached": "Se alcanzó un límite de uso de herramientas o de llamadas.",
    "invalid_output": "La respuesta del modelo no superó las validaciones.",
    "invalid_citations": "Las citas de la respuesta no eran válidas.",
    "incomplete_evidence": "La evidencia necesaria estaba incompleta.",
    "tools_not_used": "El modelo no consultó las fuentes necesarias.",
    "interrupted": "El análisis se interrumpió antes de terminar.",
    "database_error": "Falló el acceso a la base de datos.",
    "search_unavailable": "La búsqueda de antecedentes no estaba disponible.",
    "ticket_not_found": "El ticket ya no existe.",
    "internal_error": "Error interno durante el análisis.",
}
EVIDENCE_LABELS = {
    "relevant_with_resolutions": "Hay antecedentes relevantes con resoluciones.",
    "relevant_without_resolutions": "Hay antecedentes relevantes, pero sin resoluciones.",
    "insufficient_relevance": (
        "Evidencia insuficiente: los antecedentes recuperados no son suficientemente relevantes."
    ),
    "no_results": "Evidencia insuficiente: no se encontraron antecedentes similares.",
    "search_failed": "Evidencia insuficiente: falló la búsqueda de antecedentes.",
}
EVIDENCE_LEVEL_LABELS = {"sufficient": "suficiente", "insufficient": "insuficiente"}
RELEVANCE_LABELS = {"relevant": "Relevante", "not_relevant": "No relevante"}
ORIGIN_LABELS = {
    "technician_confirmed": "Confirmada por técnico",
    "imported": "Importada, no validada por un técnico",
    "synthetic_unreviewed": "Sintética sin revisar",
}
CHANGED_PART_LABELS = {"ticket": "los datos del ticket", "history": "el historial"}


def reason_label(reason: str | None) -> str:
    if reason is None:
        return "Sin motivo registrado."
    return REASON_LABELS.get(reason, f"Motivo no catalogado ({reason}).")


def format_duration(milliseconds: int | None) -> str:
    if milliseconds is None:
        return NOT_AVAILABLE
    return f"{milliseconds / 1000:.1f} s"


def format_cost(cost: float | None) -> str:
    return NOT_AVAILABLE if cost is None else f"{cost:g} USD"
