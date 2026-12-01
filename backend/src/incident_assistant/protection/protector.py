"""Protección de datos para persistir y para enviar a proveedores externos.

Requisitos: FR-019, FR-019a, FR-020.

`mask_secrets` se aplica antes de persistir (conserva los datos personales en el texto original
local); `anonymize_for_external` además anonimiza los datos personales para el texto indexado y el
enviado al proveedor (Constitution V). Los hallazgos contienen categoría y recuentos, nunca los
valores.
"""

from dataclasses import dataclass
from typing import Literal

from incident_assistant.protection.pii import mask_pii
from incident_assistant.protection.secrets import mask_secrets


@dataclass(frozen=True)
class ProtectionFinding:
    kind: Literal["secret", "pii"]
    category: str
    occurrences: int


@dataclass(frozen=True)
class ProtectedText:
    text: str
    findings: tuple[ProtectionFinding, ...]


def _findings(
    kind: Literal["secret", "pii"], counts: dict[str, int]
) -> tuple[ProtectionFinding, ...]:
    return tuple(ProtectionFinding(kind, category, count) for category, count in counts.items())


class DataProtector:
    """Determinista e idempotente: los marcadores no se vuelven a detectar."""

    def mask_secrets(self, text: str) -> ProtectedText:
        masked, secret_counts = mask_secrets(text)
        return ProtectedText(masked, _findings("secret", secret_counts))

    def anonymize_for_external(self, text: str) -> ProtectedText:
        masked, secret_counts = mask_secrets(text)
        masked, pii_counts = mask_pii(masked)
        return ProtectedText(
            masked, (*_findings("secret", secret_counts), *_findings("pii", pii_counts))
        )
