"""Modelos de la indexación: estado almacenado, plan por ticket y resultado de la sincronización."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class UnitAction(StrEnum):
    SKIP = "skip"  # nada que hacer (sin unidad almacenada ni texto que indexar)
    KEEP = "keep"  # ticket no elegible con texto sin cambios: se conservan los chunks
    REUSE = "reuse"  # elegible con embeddings vigentes: 0 llamadas
    EMBED = "embed"  # elegible y falta, cambió el texto, el modelo o el segmentador
    INVALIDATE = "invalidate"  # no elegible con texto cambiado: borra chunks, `pending`, sin llamar
    MARK_EMPTY = "mark_empty"  # sin texto indexable: borra chunks y deja la unidad `empty`


@dataclass(frozen=True)
class StoredUnit:
    """Fila de `index_documents` relevante para planificar."""

    source_text_hash: str | None
    status: str
    embedding_model: str | None
    chunker_version: str | None


@dataclass(frozen=True)
class IndexableTicket:
    """Estado resultante de un ticket (tras aplicar el lote) y sus unidades almacenadas."""

    ticket_id: int | None
    source_key: str | None
    description: str
    summary: str | None
    eligible: bool
    stored: Mapping[str, StoredUnit] = field(default_factory=dict)


@dataclass(frozen=True)
class UnitPlan:
    unit_type: str
    action: UnitAction
    text: str | None
    source_text_hash: str | None
    previous: StoredUnit | None
    empty_after_protection: bool = False


@dataclass(frozen=True)
class IndexPlan:
    ticket_id: int | None
    source_key: str | None
    eligible: bool
    units: tuple[UnitPlan, ...]

    @property
    def would_embed(self) -> bool:
        return any(unit.action is UnitAction.EMBED for unit in self.units)


@dataclass(frozen=True)
class IndexFailure:
    source_key: str
    unit_type: str
    code: str


@dataclass(frozen=True)
class IndexWarning:
    code: str
    source_key: str
    unit_type: str


@dataclass(frozen=True)
class EmbeddingSyncOutcome:
    """Resultado de una sincronización; solo recuentos, códigos e identificadores (FR-020)."""

    enabled: bool = True
    tickets_indexed: int = 0
    units_indexed: int = 0
    chunks_written: int = 0
    units_reused: int = 0
    units_invalidated: int = 0
    requests: int = 0
    input_tokens: int = 0
    failures: tuple[IndexFailure, ...] = ()
    warnings: tuple[IndexWarning, ...] = ()
    halted_code: str | None = None  # el proveedor no se vuelve a intentar en esta ejecución

    def merge(self, other: EmbeddingSyncOutcome) -> EmbeddingSyncOutcome:
        return EmbeddingSyncOutcome(
            enabled=self.enabled and other.enabled,
            tickets_indexed=self.tickets_indexed + other.tickets_indexed,
            units_indexed=self.units_indexed + other.units_indexed,
            chunks_written=self.chunks_written + other.chunks_written,
            units_reused=self.units_reused + other.units_reused,
            units_invalidated=self.units_invalidated + other.units_invalidated,
            requests=self.requests + other.requests,
            input_tokens=self.input_tokens + other.input_tokens,
            failures=self.failures + other.failures,
            warnings=self.warnings + other.warnings,
            halted_code=self.halted_code or other.halted_code,
        )


@dataclass(frozen=True)
class IndexStats:
    """Inspección del índice (SC-005, SC-006): recuentos, nunca texto."""

    chunks_by_unit_type: dict[str, int]
    chunks_by_eligibility: dict[str, int]
    units_by_status: dict[str, int]
    chunks_by_embedding_model: dict[str, int]
    never_eligible_tickets_with_chunks: int
