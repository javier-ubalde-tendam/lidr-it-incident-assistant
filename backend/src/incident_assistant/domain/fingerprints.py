"""Canonicalización determinista y huellas SHA-256 (FR-008, FR-029; research R-10).

Usadas por `tickets.source_fingerprint`, `ticket_journal_entries.content_hash`,
`ticket_resolution_versions.content_hash` e `index_documents.source_text_hash` (data-model.md).
Reciben texto ya normalizado y enmascarado.
"""

import hashlib
import json
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime

type FingerprintValue = str | datetime | None


def canonical_text(value: str | None) -> str | None:
    """NFC, `\\r\\n` → `\\n`, recorte de bordes; el texto vacío es `None`."""
    if value is None:
        return None
    text = unicodedata.normalize("NFC", value).replace("\r\n", "\n").strip()
    return text or None


def canonical_datetime(value: datetime | None) -> str | None:
    """Fecha en UTC con formato ISO-8601; exige zona horaria para que la huella sea estable."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("la fecha debe incluir zona horaria")
    return value.astimezone(UTC).isoformat().removesuffix("+00:00") + "Z"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_hash(value: str | None) -> str | None:
    """SHA-256 del texto canónico; `None` si queda vacío."""
    text = canonical_text(value)
    return None if text is None else _sha256(text)


def _canonical_value(value: FingerprintValue) -> str | None:
    return canonical_datetime(value) if isinstance(value, datetime) else canonical_text(value)


def fingerprint(fields: Mapping[str, FingerprintValue]) -> str:
    """SHA-256 de los campos canónicos, independiente del orden y ligado al nombre de cada campo."""
    canonical = {name: _canonical_value(value) for name, value in fields.items()}
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return _sha256(payload)


def history_fingerprint(entries: Iterable[tuple[int, str]]) -> str:
    """Huella del historial: SHA-256 de la lista **ordenada** `(id, content_hash)` de sus entradas.

    Es la versión del historial consultado por un análisis (`analyses.history_fingerprint`); la de
    los campos de origen del ticket es `tickets.source_fingerprint` (no incluye el historial).
    """
    payload = json.dumps(
        [[entry_id, content_hash] for entry_id, content_hash in entries], separators=(",", ":")
    )
    return _sha256(payload)
