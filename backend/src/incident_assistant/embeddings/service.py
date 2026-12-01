"""`EmbeddingService`: planificación y sincronización selectiva del índice (FR-024–FR-032; IMP-05).

Solo se vectorizan `description` y `summary` de origen de tickets elegibles. El texto que llega al
proveedor y se almacena en `index_chunks` es siempre el protegido (`anonymize_for_external`).
Solo se llama al proveedor si la unidad falta o cambió su texto, el modelo o el segmentador; en
otro caso, 0 llamadas. Un fallo del proveedor deja la unidad `failed`/`pending` y nunca afecta a
los datos del ticket. Ante `EmbeddingProviderUnavailable` se deja de intentar en el resto de la
ejecución. No se registran textos, claves ni respuestas del proveedor (FR-020).
"""

import logging
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.embeddings.chunker import Chunker
from incident_assistant.embeddings.models import (
    EmbeddingSyncOutcome,
    IndexableTicket,
    IndexFailure,
    IndexPlan,
    IndexWarning,
    StoredUnit,
    UnitAction,
    UnitPlan,
)
from incident_assistant.embeddings.planning import plan_units
from incident_assistant.embeddings.providers.base import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingProviderUnavailable,
)
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.embeddings.repository import IndexRepository, TicketText
from incident_assistant.embeddings.units import build_unit_texts
from incident_assistant.protection.protector import DataProtector

logger = logging.getLogger(__name__)

PAGE_SIZE = 200
CODE_UNAVAILABLE = "embedding_provider_unavailable"
CODE_PROVIDER_ERROR = "embedding_provider_error"
CODE_NOT_CONFIGURED = "embedding_provider_not_configured"
WARNING_EMPTY_AFTER_PROTECTION = "indexable_text_empty_after_protection"


@dataclass(frozen=True)
class _Work:
    ticket: TicketText
    unit: UnitPlan
    chunks: list[str]


@dataclass
class _Run:
    job_id: uuid.UUID | None
    indexed_tickets: set[int] = field(default_factory=set)
    units_indexed: int = 0
    chunks_written: int = 0
    units_reused: int = 0
    units_invalidated: int = 0
    requests: int = 0
    input_tokens: int = 0
    failures: list[IndexFailure] = field(default_factory=list)
    warnings: list[IndexWarning] = field(default_factory=list)
    halted_code: str | None = None

    def outcome(self) -> EmbeddingSyncOutcome:
        return EmbeddingSyncOutcome(
            tickets_indexed=len(self.indexed_tickets),
            units_indexed=self.units_indexed,
            chunks_written=self.chunks_written,
            units_reused=self.units_reused,
            units_invalidated=self.units_invalidated,
            requests=self.requests,
            input_tokens=self.input_tokens,
            failures=tuple(self.failures),
            warnings=tuple(self.warnings),
            halted_code=self.halted_code,
        )


class EmbeddingService:
    def __init__(
        self,
        *,
        repository: IndexRepository,
        session_factory: sessionmaker[Session],
        protector: DataProtector,
        chunker: Chunker,
        provider: EmbeddingProvider | None,
        batch_size: int,
    ) -> None:
        self._repository = repository
        self._session_factory = session_factory
        self._protector = protector
        self._chunker = chunker
        self._provider = provider
        self._batch_size = batch_size

    @property
    def enabled(self) -> bool:
        return self._provider is not None

    @property
    def model_id(self) -> str | None:
        return self._provider.model_id if self._provider is not None else None

    # --- Planificación (pura) ----------------------------------------------------------------

    def plan_ticket(self, ticket: IndexableTicket) -> IndexPlan:
        return self._plan(ticket, model_id=self.model_id, chunker_version=self._chunker.version)

    def count_would_index(self, candidates: Sequence[IndexableTicket]) -> int:
        """Tickets que una importación real indexaría (dry-run): los del lote más los pendientes.

        Solo lectura; no construye ni llama al proveedor.
        """
        if not self.enabled:
            return 0
        known_ids = [c.ticket_id for c in candidates if c.ticket_id is not None]
        with self._session_factory() as session:
            stored = self._repository.load_units(session, known_ids)
            pending = set(self._all_pending_ids(session))
        would: set[int] = set()
        new_tickets = 0
        for candidate in candidates:
            current = candidate.ticket_id
            units = stored.get(current, {}) if current is not None else {}
            if not self.plan_ticket(_with_units(candidate, units)).would_embed:
                continue
            if current is None:
                new_tickets += 1
            else:
                would.add(current)
        return len(would) + new_tickets + len(pending - set(known_ids))

    def _plan(
        self, ticket: IndexableTicket, *, model_id: str | None, chunker_version: str | None
    ) -> IndexPlan:
        units = plan_units(
            build_unit_texts(
                self._protector, description=ticket.description, summary=ticket.summary
            ),
            eligible=ticket.eligible,
            stored=ticket.stored,
            model_id=model_id,
            chunker_version=chunker_version,
        )
        return IndexPlan(ticket.ticket_id, ticket.source_key, ticket.eligible, units)

    # --- Preparación de la aplicación del lote (sin proveedor) ----------------------------------

    def stage_ticket(
        self,
        session: Session,
        *,
        ticket_id: int,
        description: str,
        summary: str | None,
        eligible: bool,
    ) -> None:
        """Invalida los chunks cuyo texto cambia y deja `pending` las unidades ya indexadas.

        Se ejecuta en la transacción de actualización del ticket (FR-029, FR-030); nunca genera
        embeddings ni exige proveedor, y solo toca unidades existentes: las de un ticket que pasa
        a ser elegible se crean al indexar (o las descubre `sync_pending` si no se indexa).
        """
        stored = self._repository.load_units(session, [ticket_id]).get(ticket_id, {})
        plan = self._plan(
            IndexableTicket(ticket_id, None, description, summary, eligible, stored),
            model_id=None,
            chunker_version=None,
        )
        for unit in plan.units:
            self._repository.stage_unit(session, ticket_id, unit, create_missing=False)

    # --- Sincronización ----------------------------------------------------------------------

    def sync_tickets(
        self, ticket_ids: Iterable[int], *, job_id: uuid.UUID | None
    ) -> EmbeddingSyncOutcome:
        if self._provider is None:
            return EmbeddingSyncOutcome(enabled=False)
        run = _Run(job_id)
        ids = list(dict.fromkeys(ticket_ids))
        for start in range(0, len(ids), PAGE_SIZE):
            if run.halted_code is not None:
                break
            self._sync_page(ids[start : start + PAGE_SIZE], run)
        return run.outcome()

    def sync_pending(
        self, *, job_id: uuid.UUID | None, limit: int | None = None
    ) -> EmbeddingSyncOutcome:
        """Completa las indexaciones pendientes o fallidas de ejecuciones anteriores (P-05)."""
        if self._provider is None:
            return EmbeddingSyncOutcome(enabled=False)
        run = _Run(job_id)
        after_id = 0
        remaining = limit
        while run.halted_code is None and (remaining is None or remaining > 0):
            size = PAGE_SIZE if remaining is None else min(PAGE_SIZE, remaining)
            with self._session_factory() as session:
                ids = self._repository.pending_ticket_ids(
                    session,
                    model_id=self.model_id,
                    chunker_version=self._chunker.version,
                    after_id=after_id,
                    limit=size,
                    exclude_failed_in_job=job_id,
                )
            if not ids:
                break
            self._sync_page(ids, run)
            after_id = ids[-1]
            if remaining is not None:
                remaining -= len(ids)
        return run.outcome()

    def count_pending(self) -> int:
        """Tickets elegibles que aún tienen unidades por generar (pendientes o fallidas)."""
        with self._session_factory() as session:
            return self._repository.count_pending_tickets(
                session, model_id=self.model_id, chunker_version=self._chunker.version
            )

    def _all_pending_ids(self, session: Session) -> Iterator[int]:
        after_id = 0
        while True:
            ids = self._repository.pending_ticket_ids(
                session,
                model_id=self.model_id,
                chunker_version=self._chunker.version,
                after_id=after_id,
                limit=PAGE_SIZE,
            )
            if not ids:
                return
            yield from ids
            after_id = ids[-1]

    def _sync_page(self, ticket_ids: Sequence[int], run: _Run) -> None:
        with self._session_factory() as session:
            tickets = self._repository.load_tickets(session, ticket_ids)
            stored = self._repository.load_units(session, [t.id for t in tickets])
        work: list[_Work] = []
        with self._session_factory.begin() as session:
            for ticket in tickets:
                plan = self.plan_ticket(
                    IndexableTicket(
                        ticket.id,
                        ticket.source_key,
                        ticket.description,
                        ticket.summary,
                        ticket.eligible,
                        stored.get(ticket.id, {}),
                    )
                )
                for unit in plan.units:
                    self._stage(session, ticket, unit, run)
                    if unit.action is UnitAction.EMBED:
                        assert unit.text is not None
                        work.append(_Work(ticket, unit, self._chunker.split(unit.text)))
        self._embed(work, run)

    def _stage(self, session: Session, ticket: TicketText, unit: UnitPlan, run: _Run) -> None:
        if unit.empty_after_protection and ticket.eligible:
            run.warnings.append(
                IndexWarning(WARNING_EMPTY_AFTER_PROTECTION, ticket.source_key, unit.unit_type)
            )
        if unit.action is UnitAction.REUSE:
            run.units_reused += 1
            return
        changed = self._repository.stage_unit(session, ticket.id, unit)
        if changed and unit.action in (UnitAction.INVALIDATE, UnitAction.MARK_EMPTY):
            run.units_invalidated += 1

    def _embed(self, work: Sequence[_Work], run: _Run) -> None:
        for group in self._groups(work):
            if run.halted_code is not None:
                return
            self._embed_group(group, run)

    def _groups(self, work: Sequence[_Work]) -> Iterator[list[_Work]]:
        """Agrupa unidades completas hasta `batch_size` fragmentos por petición."""
        group: list[_Work] = []
        size = 0
        for item in work:
            if group and size + len(item.chunks) > self._batch_size:
                yield group
                group, size = [], 0
            group.append(item)
            size += len(item.chunks)
        if group:
            yield group

    def _embed_group(self, group: Sequence[_Work], run: _Run) -> None:
        assert self._provider is not None
        texts = [chunk for item in group for chunk in item.chunks]
        try:
            batch = self._provider.embed_documents(texts)
            if len(batch.vectors) != len(texts):
                raise EmbeddingProviderError("Respuesta de embeddings incompleta.")
        except EmbeddingProviderUnavailable:
            self._fail(group, CODE_UNAVAILABLE, run)
            run.halted_code = CODE_UNAVAILABLE
            return
        except EmbeddingProviderNotConfigured:
            run.halted_code = CODE_NOT_CONFIGURED
            logger.error("embedding_provider_not_configured", extra={"code": CODE_NOT_CONFIGURED})
            return
        except EmbeddingProviderError:
            self._fail(group, CODE_PROVIDER_ERROR, run)
            return
        run.requests += batch.requests
        run.input_tokens += batch.input_tokens or 0
        model_id = self._provider.model_id
        position = 0
        with self._session_factory.begin() as session:
            for item in group:
                vectors = batch.vectors[position : position + len(item.chunks)]
                position += len(item.chunks)
                assert item.unit.source_text_hash is not None
                written = self._repository.replace_unit(
                    session,
                    ticket_id=item.ticket.id,
                    unit_type=item.unit.unit_type,
                    source_text_hash=item.unit.source_text_hash,
                    chunks=item.chunks,
                    vectors=vectors,
                    model_id=model_id,
                    chunker_version=self._chunker.version,
                    job_id=run.job_id,
                )
                run.units_indexed += 1
                run.chunks_written += written
                run.indexed_tickets.add(item.ticket.id)

    def _fail(self, group: Sequence[_Work], code: str, run: _Run) -> None:
        with self._session_factory.begin() as session:
            for item in group:
                self._repository.mark_failed(
                    session,
                    ticket_id=item.ticket.id,
                    unit_type=item.unit.unit_type,
                    source_text_hash=item.unit.source_text_hash,
                    code=code,
                    job_id=run.job_id,
                )
                run.failures.append(IndexFailure(item.ticket.source_key, item.unit.unit_type, code))
        logger.warning(
            code,
            extra={
                "code": code,
                "count": len(group),
                "embedding_model": self.model_id,
                "job_id": str(run.job_id) if run.job_id else None,
            },
        )


def _with_units(candidate: IndexableTicket, units: Mapping[str, StoredUnit]) -> IndexableTicket:
    return replace(candidate, stored=units)
