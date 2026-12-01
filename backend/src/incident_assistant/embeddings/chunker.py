"""Segmentador determinista v1 (FR-028; research R-13).

Texto ≤ `max_chars` ⇒ una unidad. Si no, se corta preferentemente en párrafo, línea, frase y
espacio (en ese orden, dentro de la segunda mitad de la ventana) y, como último recurso, de forma
dura; cada fragmento solapa `overlap_chars` con el anterior. Nunca devuelve fragmentos vacíos.
"""

import re

_SENTENCE_END = re.compile(r"(?<=[.!?])\s")
_WHITESPACE = re.compile(r"\s")


class Chunker:
    version = "v1"

    def __init__(self, max_chars: int = 2000, overlap_chars: int = 200) -> None:
        if max_chars <= 0 or overlap_chars < 0:
            raise ValueError("Los tamaños del segmentador deben ser positivos")
        if overlap_chars >= max_chars:
            raise ValueError("El solapamiento debe ser menor que el tamaño máximo")
        self._max_chars = max_chars
        self._overlap_chars = overlap_chars

    def split(self, text: str) -> list[str]:
        if not text.strip():
            return []
        if len(text) <= self._max_chars:
            return [text]
        chunks: list[str] = []
        start = 0
        while True:
            end = start + self._max_chars
            if end >= len(text):
                self._append(chunks, text[start:])
                return chunks
            cut = self._cut_position(text, start, end)
            self._append(chunks, text[start:cut])
            start = cut - self._overlap_chars

    @staticmethod
    def _append(chunks: list[str], piece: str) -> None:
        stripped = piece.strip()
        if stripped:
            chunks.append(stripped)

    def _cut_position(self, text: str, start: int, end: int) -> int:
        """Último límite natural en `[min_cut, end)`; garantiza que el siguiente inicio avanza."""
        min_cut = start + max(self._overlap_chars + 1, self._max_chars // 2)
        for separator in ("\n\n", "\n"):
            index = text.rfind(separator, min_cut, end)
            if index != -1:
                return index + len(separator)
        for pattern in (_SENTENCE_END, _WHITESPACE):
            matches = list(pattern.finditer(text, min_cut, end))
            if matches:
                return matches[-1].end()
        return end
