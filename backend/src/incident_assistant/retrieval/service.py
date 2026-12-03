"""`RetrievalService`: búsqueda exacta de antecedentes similares (FR-033–FR-035, FR-037; R-15).

La consulta (texto libre o texto de un ticket) se protege (secretos + PII) antes de llegar al
proveedor de embeddings; el texto que se compara y se muestra es siempre el protegido que ya
contiene el índice. La búsqueda es un escaneo exacto por distancia coseno (`<=>`, sin índice ANN)
sobre los chunks del modelo activo de tickets elegibles, con el mejor chunk por ticket, orden por
similitud descendente y desempate por `ticket_id`. No se registran textos de consulta (FR-020).
"""

from decimal import Decimal
from typing import Literal, cast

from sqlalchemy import Numeric, func, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.base import EMBEDDING_VECTOR_DIMENSIONS
from incident_assistant.db.models.index import IndexChunk
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.db.session import StatementBudget, apply_statement_budget
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.base import (
    EmbeddingProvider,
    EmbeddingProviderRejected,
)
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.protection.protector import DataProtector
from incident_assistant.retrieval.models import (
    InvalidSearchRequest,
    SearchRequest,
    SearchResponse,
    SimilarTicket,
)

MAX_QUERY_CHARS = 8000
SIMILARITY_DECIMALS = 4


class RetrievalService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        provider: EmbeddingProvider | None,
        protector: DataProtector,
        default_top_k: int,
        max_top_k: int,
        min_similarity: float | None,
        excerpt_chars: int,
    ) -> None:
        self._session_factory = session_factory
        self._provider = provider
        self._protector = protector
        self._default_top_k = default_top_k
        self._max_top_k = max_top_k
        self._min_similarity = min_similarity
        self._excerpt_chars = excerpt_chars

    def search(
        self, request: SearchRequest, *, statement_budget: StatementBudget | None = None
    ) -> SearchResponse:
        """Raises `InvalidSearchRequest`, `TicketNotFound` o `EmbeddingProviderError`.

        `statement_budget` (opcional, solo agentes) acota cada consulta SQL con `SET LOCAL
        statement_timeout`; sin él el comportamiento de 001 no cambia.
        """
        top_k = self._effective_top_k(request)
        min_similarity = self._effective_min_similarity(request)
        query_text = self._query_text(request, statement_budget)
        provider = self._provider
        if provider is None:
            raise EmbeddingProviderNotConfigured("El proveedor de embeddings no está configurado.")
        vector = provider.embed_query(query_text)
        if len(vector) != EMBEDDING_VECTOR_DIMENSIONS:
            raise EmbeddingProviderRejected(
                "El proveedor devolvió un vector de dimensión inválida."
            )
        results = self._nearest(
            vector,
            model_id=provider.model_id,
            exclude_ticket_id=request.ticket_id,
            top_k=top_k,
            min_similarity=min_similarity,
            statement_budget=statement_budget,
        )
        return SearchResponse(
            status="results" if results else "no_results",
            results=results,
            embedding_model=provider.model_id,
            query_ticket_id=request.ticket_id,
            top_k=top_k,
            min_similarity=min_similarity,
        )

    # --- Validación y texto de la consulta ---------------------------------------------------

    def _effective_top_k(self, request: SearchRequest) -> int:
        top_k = self._default_top_k if request.top_k is None else request.top_k
        if not 1 <= top_k <= self._max_top_k:
            raise InvalidSearchRequest(f"top_k debe estar entre 1 y {self._max_top_k}.")
        return top_k

    def _effective_min_similarity(self, request: SearchRequest) -> float | None:
        threshold = (
            self._min_similarity if request.min_similarity is None else request.min_similarity
        )
        if threshold is not None and not 0 <= threshold <= 1:
            raise InvalidSearchRequest("min_similarity debe estar entre 0 y 1.")
        return threshold

    def _query_text(self, request: SearchRequest, statement_budget: StatementBudget | None) -> str:
        if (request.text is None) == (request.ticket_id is None):
            raise InvalidSearchRequest("Indica exactamente uno de text o ticket_id.")
        if request.ticket_id is not None:
            return self._ticket_query_text(request.ticket_id, statement_budget)
        assert request.text is not None
        text = self._protect(request.text)
        if not text:
            raise InvalidSearchRequest("El texto de la consulta está vacío.")
        return text

    def _ticket_query_text(self, ticket_id: int, statement_budget: StatementBudget | None) -> str:
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            row = session.execute(
                select(Ticket.summary, Ticket.description).where(Ticket.id == ticket_id)
            ).one_or_none()
        if row is None:
            raise TicketNotFound(ticket_id)
        parts = (self._protect(part) for part in (row.summary, row.description) if part)
        return "\n\n".join(part for part in parts if part)[:MAX_QUERY_CHARS]

    def _protect(self, text: str) -> str:
        return self._protector.anonymize_for_external(text).text.strip()[:MAX_QUERY_CHARS]

    # --- Búsqueda exacta ------------------------------------------------------------------------

    def _nearest(
        self,
        vector: list[float],
        *,
        model_id: str,
        exclude_ticket_id: int | None,
        top_k: int,
        min_similarity: float | None,
        statement_budget: StatementBudget | None,
    ) -> list[SimilarTicket]:
        distance = IndexChunk.embedding.cosine_distance(vector)
        candidates = (
            select(
                IndexChunk.ticket_id,
                IndexChunk.unit_type,
                IndexChunk.chunk_no,
                IndexChunk.content,
                distance.label("distance"),
                func.row_number()
                .over(
                    partition_by=IndexChunk.ticket_id,
                    order_by=(distance, IndexChunk.unit_type, IndexChunk.chunk_no),
                )
                .label("position"),
            )
            .join(Ticket, Ticket.id == IndexChunk.ticket_id)
            .where(Ticket.is_search_eligible, IndexChunk.embedding_model == model_id)
        )
        if exclude_ticket_id is not None:
            candidates = candidates.where(Ticket.id != exclude_ticket_id)
        best = candidates.subquery("best")
        similarity = func.round(sql_cast(1 - best.c.distance, Numeric), SIMILARITY_DECIMALS)
        statement = (
            select(
                best.c.ticket_id,
                Ticket.source_system,
                Ticket.external_id,
                best.c.unit_type,
                best.c.chunk_no,
                best.c.content,
                similarity.label("similarity"),
            )
            .join(Ticket, Ticket.id == best.c.ticket_id)
            .where(best.c.position == 1)
            .order_by(similarity.desc(), best.c.ticket_id)
            .limit(top_k)
        )
        if min_similarity is not None:
            statement = statement.where(similarity >= Decimal(str(min_similarity)))
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            rows = session.execute(statement).all()
        return [
            SimilarTicket(
                ticket_id=row.ticket_id,
                source_key=f"{row.source_system}:{row.external_id}",
                similarity=float(row.similarity),
                matched_unit_type=cast(Literal["description", "summary"], row.unit_type),
                chunk_no=row.chunk_no,
                excerpt=row.content[: self._excerpt_chars],
            )
            for row in rows
        ]
