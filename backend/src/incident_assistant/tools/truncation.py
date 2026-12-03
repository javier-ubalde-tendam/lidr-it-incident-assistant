"""Truncado de los resultados de herramientas por elementos completos (R-04, R-07; FR-014).

Un resultado que supera `TOOL_RESULT_MAX_CHARS` se reduce así:

1. se eliminan **elementos completos** del final de las listas (sin dejar vacía una lista cuyos
   elementos tienen texto recortable);
2. si aún no cabe, se recorta el texto más largo con un marcador (`[TRUNCADO]`): un elemento
   parcialmente recortado se entrega —y se registra como evidencia— con el texto recortado.

El resultado queda marcado con `truncated: true`. Todo el cálculo es sobre el JSON que recibe el
modelo, de modo que lo medido es lo entregado.
"""

import copy
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

MARKER = "[TRUNCADO]"
MAX_TRIM_STEPS = 100


class ResultTooLarge(Exception):
    """Ni eliminando elementos ni recortando textos cabe el resultado en el límite."""


@dataclass
class FitResult:
    payload: dict[str, Any]
    truncated: bool = False
    dropped: dict[str, int] = field(default_factory=dict)  # elementos completos eliminados
    trimmed: dict[str, set[int]] = field(default_factory=dict)  # índices con texto recortado


def _default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError("Valor no serializable en el resultado de la herramienta.")


def to_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=_default)


def fit_payload(
    payload: dict[str, Any], max_chars: int, *, lists: tuple[str, ...], text_fields: tuple[str, ...]
) -> FitResult:
    """Reduce `payload` a `max_chars` caracteres de JSON; `ResultTooLarge` si no es posible."""
    if len(to_json(payload)) <= max_chars:
        return FitResult(payload)
    work = copy.deepcopy(payload)
    work["truncated"] = True
    result = FitResult(work, truncated=True)
    keep = 1 if text_fields else 0
    while len(to_json(work)) > max_chars:
        key = max(
            (name for name in lists if len(work[name]) > keep),
            key=lambda name: len(work[name]),
            default=None,
        )
        if key is None:
            break
        work[key].pop()
        result.dropped[key] = result.dropped.get(key, 0) + 1
    _trim_texts(result, max_chars, lists, text_fields)
    if len(to_json(work)) > max_chars:
        raise ResultTooLarge
    return result


def _holders(work: dict[str, Any], lists: tuple[str, ...]) -> list[tuple[dict[str, Any], str, int]]:
    """Diccionarios con texto recortable: el ticket o los elementos de las listas."""
    holders: list[tuple[dict[str, Any], str, int]] = []
    if isinstance(work.get("ticket"), dict):
        holders.append((work["ticket"], "", 0))
    for name in lists:
        holders.extend((item, name, index) for index, item in enumerate(work[name]))
    return holders


def _trim_texts(
    result: FitResult, max_chars: int, lists: tuple[str, ...], text_fields: tuple[str, ...]
) -> None:
    work = result.payload
    for _ in range(MAX_TRIM_STEPS):
        overflow = len(to_json(work)) - max_chars
        if overflow <= 0:
            return
        candidates = [
            (holder, name, index, field_name)
            for holder, name, index in _holders(work, lists)
            for field_name in text_fields
            if isinstance(holder.get(field_name), str) and len(holder[field_name]) > len(MARKER)
        ]
        if not candidates:
            return
        holder, name, index, field_name = max(candidates, key=lambda c: len(c[0][c[3]]))
        text: str = holder[field_name]
        base = text.removesuffix(MARKER)
        keep = max(0, len(text) - overflow - len(MARKER))
        holder[field_name] = base[:keep] + MARKER
        if name:
            result.trimmed.setdefault(name, set()).add(index)
