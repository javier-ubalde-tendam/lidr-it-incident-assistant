"""Normalizaciones reutilizables por los adaptadores (sin dependencias externas)."""

from __future__ import annotations

import re
from datetime import UTC, datetime

_INTEGER_LIKE = re.compile(r"^(\d+)(?:\.0+)?$")
_WHITESPACE = re.compile(r"\s+")
ELLIPSIS = "…"


def normalize_integer_id(raw: str | None) -> str | None:
    """Convierte `'11887.0'` en `'11887'` sin pasar por float; `None` si no es un entero."""
    match = _INTEGER_LIKE.match((raw or "").strip())
    return match.group(1) if match else None


def normalize_timestamp(raw: str | None) -> str | None:
    """Devuelve `YYYY-MM-DDTHH:MM:SSZ` (UTC); sin zona se asume UTC; `None` si vacío o inválido."""
    value = (raw or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def excerpt(text: str, max_length: int) -> str:
    """Extracto de `text` con los espacios colapsados y, si se recorta, terminado en `…`."""
    flat = _WHITESPACE.sub(" ", text).strip()
    if len(flat) <= max_length:
        return flat
    cut = flat[: max_length - len(ELLIPSIS)]
    boundary = cut.rfind(" ")
    if boundary >= max_length // 2:
        cut = cut[:boundary]
    return cut.rstrip() + ELLIPSIS
