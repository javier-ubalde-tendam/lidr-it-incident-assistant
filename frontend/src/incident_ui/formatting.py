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
