"""Textos indexables de un ticket: solo `description` y `summary` de origen (FR-025–FR-027; MVP-04).

El texto de cada unidad es el original con secretos y datos personales sustituidos por marcadores
(FR-019a): es el único texto que se huellea, se fragmenta, se envía al proveedor y se almacena en el
índice. La resolución, los diagnósticos, las notas, el historial y `short_description` no se
vectorizan nunca.
"""

import hashlib
from dataclasses import dataclass

from incident_assistant.protection.protector import DataProtector

UNIT_DESCRIPTION = "description"
UNIT_SUMMARY = "summary"
UNIT_TYPES = (UNIT_DESCRIPTION, UNIT_SUMMARY)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class UnitText:
    unit_type: str
    text: str | None  # texto protegido; `None` si no hay nada que indexar
    source_text_hash: str | None
    empty_after_protection: bool = False


def build_unit_texts(
    protector: DataProtector, *, description: str | None, summary: str | None
) -> tuple[UnitText, ...]:
    return (
        _unit_text(protector, UNIT_DESCRIPTION, description),
        _unit_text(protector, UNIT_SUMMARY, summary),
    )


def _unit_text(protector: DataProtector, unit_type: str, raw: str | None) -> UnitText:
    if raw is None or not raw.strip():
        return UnitText(unit_type, None, None)
    protected = protector.anonymize_for_external(raw).text
    if not protected.strip():
        return UnitText(unit_type, None, None, empty_after_protection=True)
    return UnitText(unit_type, protected, text_hash(protected))
