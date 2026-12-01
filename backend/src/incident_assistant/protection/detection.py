"""Mecánica común de los detectores: sustitución determinista por marcadores de categoría.

Un `Detector` combina una expresión regular con un resolvedor que valida el hallazgo y devuelve el
tramo exacto a sustituir (o `None` para descartarlo). Solo se devuelven categorías y recuentos:
nunca los valores detectados (FR-020).
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

type Span = tuple[int, int]
type Resolver = Callable[[re.Match[str]], Span | None]


def whole_match(match: re.Match[str]) -> Span:
    return match.span()


def group_span(name: str) -> Resolver:
    def resolve(match: re.Match[str]) -> Span:
        return match.span(name)

    return resolve


@dataclass(frozen=True)
class Detector:
    category: str
    pattern: re.Pattern[str]
    marker: str
    resolve: Resolver = whole_match


def mask_text(text: str, detectors: Sequence[Detector]) -> tuple[str, dict[str, int]]:
    """Aplica los detectores en orden; devuelve el texto enmascarado y recuentos por categoría."""
    counts: dict[str, int] = {}
    for detector in detectors:
        parts: list[str] = []
        cursor = 0
        found = 0
        for match in detector.pattern.finditer(text):
            span = detector.resolve(match)
            if span is None:
                continue
            start, end = span
            parts.append(text[cursor:start])
            parts.append(detector.marker)
            cursor = end
            found += 1
        if found:
            parts.append(text[cursor:])
            text = "".join(parts)
            counts[detector.category] = counts.get(detector.category, 0) + found
    return text, counts
