"""Vistas de solo lectura de las resoluciones (contracts/service-interfaces.md §7; FR-036, FR-037).

Una importada nunca figura como confirmada por técnico: la procedencia y el estado de validación
se leen tal cual de la base de datos, donde un `CHECK` los mantiene coherentes (FR-023).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from incident_assistant.tickets.views import UserRef

Provenance = Literal["imported", "technician_confirmed"]
ValidationStatus = Literal["not_validated_by_technician", "technician_confirmed"]
# Origen de una resolución para quien la lee: la procedencia (`imported` / `technician_confirmed`)
# no distingue una resolución importada auténtica de una generada con IA y sin revisar, que las
# CLIs de datos etiquetan con `source_validation_status = synthetic_unreviewed`.
ResolutionOrigin = Literal["technician_confirmed", "imported", "synthetic_unreviewed"]
SYNTHETIC_UNREVIEWED = "synthetic_unreviewed"


def resolution_origin(provenance: str, source_validation_status: str | None) -> ResolutionOrigin:
    """Origen de una resolución; solo `technician_confirmed` es una solución confirmada."""
    if provenance == "technician_confirmed":
        return "technician_confirmed"
    if source_validation_status == SYNTHETIC_UNREVIEWED:
        return "synthetic_unreviewed"
    return "imported"


@dataclass(frozen=True)
class ResolutionView:
    resolution_id: int
    provenance: Provenance
    validation_status: ValidationStatus
    solution_text: str
    diagnosis: str | None
    notes: str | None
    version_no: int
    source_system: str | None
    external_id: str | None
    source_ordinal: int | None
    source_validation_status: str | None
    resolved_at_source: datetime | None
    resolved_by_source: str | None
    ingestion_job_id: uuid.UUID | None  # lote de origen de la versión vigente
    confirmed_by_user_id: int | None
    confirmed_at: datetime | None
    # Campos finales con defecto (compatibles con los consumidores de 001): `version_id` identifica
    # la versión citada por el Investigador; el resto los rellena la migración 0005 (nulos en las
    # importadas).
    version_id: int | None = None
    steps_text: str | None = None
    references_text: str | None = None
    created_by_user_id: int | None = None
    change_reason: str | None = None


@dataclass(frozen=True)
class ResolutionVersionView:
    resolution_id: int
    version_no: int
    is_current: bool
    solution_text: str
    diagnosis: str | None
    notes: str | None
    source_validation_status: str | None
    resolved_at_source: datetime | None
    resolved_by_source: str | None
    created_at: datetime
    created_by_job_id: uuid.UUID | None
    superseded_at: datetime | None
    superseded_by_job_id: uuid.UUID | None
    version_id: int | None = None
    steps_text: str | None = None
    references_text: str | None = None
    created_by_user_id: int | None = None
    change_reason: str | None = None


@dataclass(frozen=True)
class ResolutionLookup:
    status: Literal["found", "no_resolutions", "ticket_not_found"]
    ticket_id: int | None
    source_key: str | None
    resolutions: list[ResolutionView]


# --- Resoluciones confirmadas por técnico (incremento 4; api-rest.md §7) --------------------------

IndexingStatus = Literal["indexed", "unchanged", "pending", "disabled"]


@dataclass(frozen=True)
class ConfirmedVersionView:
    version_no: int
    is_current: bool
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    change_reason: str | None
    created_by: UserRef | None
    created_at: datetime
    superseded_at: datetime | None


@dataclass(frozen=True)
class ConfirmedResolutionView:
    resolution_id: int
    ticket_id: int
    provenance: Literal["technician_confirmed"]
    validation_status: Literal["technician_confirmed"]
    current_version_no: int
    confirmed_by: UserRef
    confirmed_at: datetime
    versions: list[ConfirmedVersionView]  # vigente primero


@dataclass(frozen=True)
class IndexingResult:
    """Resultado de la indexación selectiva posterior al commit (FR-036); sin textos."""

    status: IndexingStatus
    eligible: bool
    code: str | None = None


@dataclass(frozen=True)
class ConfirmedResolutionWrite:
    resolution: ConfirmedResolutionView
    indexing: IndexingResult
