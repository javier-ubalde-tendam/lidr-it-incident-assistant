"""Planificación pura de las unidades indexables de un ticket (FR-024, FR-029, FR-030).

No accede a la base de datos ni al proveedor: decide, a partir del texto protegido actual, la
elegibilidad resultante y las unidades ya almacenadas, qué hay que generar, reutilizar, conservar o
invalidar. Con `model_id`/`chunker_version` a `None` se ignoran sus cambios (preparación de la
aplicación del lote, que nunca genera embeddings).
"""

from collections.abc import Mapping, Sequence

from incident_assistant.embeddings.models import StoredUnit, UnitAction, UnitPlan
from incident_assistant.embeddings.units import UnitText

STATUS_INDEXED = "indexed"
STATUS_EMPTY = "empty"


def plan_units(
    unit_texts: Sequence[UnitText],
    *,
    eligible: bool,
    stored: Mapping[str, StoredUnit],
    model_id: str | None,
    chunker_version: str | None,
) -> tuple[UnitPlan, ...]:
    plans = []
    for unit in unit_texts:
        previous = stored.get(unit.unit_type)
        action = _action(unit, previous, eligible, model_id, chunker_version)
        plans.append(
            UnitPlan(
                unit_type=unit.unit_type,
                action=action,
                text=unit.text,
                source_text_hash=unit.source_text_hash,
                previous=previous,
                empty_after_protection=unit.empty_after_protection,
            )
        )
    return tuple(plans)


def _action(
    unit: UnitText,
    previous: StoredUnit | None,
    eligible: bool,
    model_id: str | None,
    chunker_version: str | None,
) -> UnitAction:
    if unit.text is None:
        if previous is None:
            return (
                UnitAction.MARK_EMPTY
                if eligible and unit.empty_after_protection
                else UnitAction.SKIP
            )
        already_empty = previous.status == STATUS_EMPTY and previous.source_text_hash is None
        return UnitAction.SKIP if already_empty else UnitAction.MARK_EMPTY
    if not eligible:
        if previous is None:
            return UnitAction.SKIP
        same_text = previous.source_text_hash == unit.source_text_hash
        return UnitAction.KEEP if same_text else UnitAction.INVALIDATE
    up_to_date = (
        previous is not None
        and previous.status == STATUS_INDEXED
        and previous.source_text_hash == unit.source_text_hash
        and (model_id is None or previous.embedding_model == model_id)
        and (chunker_version is None or previous.chunker_version == chunker_version)
    )
    return UnitAction.REUSE if up_to_date else UnitAction.EMBED
