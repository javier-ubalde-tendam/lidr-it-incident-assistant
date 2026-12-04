"""Vistas de solo lectura de las resoluciones (contracts/service-interfaces.md §7; FR-036, FR-037).

Una importada nunca figura como confirmada por técnico: la procedencia y el estado de validación
se leen tal cual de la base de datos, donde un `CHECK` los mantiene coherentes (FR-023).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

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
    # Campos finales con defecto: la migración 0005 (incremento 4) los rellenará; hasta entonces
    # solo `version_id` tiene valor (identifica la versión citada por el Investigador).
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
