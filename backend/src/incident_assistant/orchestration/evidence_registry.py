"""Registro de evidencia de un análisis (research R-07; FR-013, FR-015; AC-02).

Distingue tres estados de un antecedente por agente:

- **recuperado**: la búsqueda lo devolvió internamente;
- **entregado**: llegó al modelo tras protección y truncado (por elementos completos). Solo esto es
  evidencia citable y entra en el alcance de `get_ticket`/`get_ticket_history` de ese agente;
- **omitido**: recuperado pero no entregado (truncado): ni se cita ni se registra como fuente.

También guarda la **caché de búsquedas** del análisis (clave: parámetros normalizados). Es un
registro por análisis, en memoria: no hay estado compartido entre registros ni caché global de datos
de tickets. La caché almacena lo recuperado; cada solicitante recibe (y registra) su propia entrega.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from incident_assistant.tools.contracts import SimilarTicketData
from incident_assistant.tools.implementations import SearchKey


@dataclass(frozen=True)
class PrecedentSource:
    """Fila de `analysis_sources` (`source_kind = 'precedent'`) derivada de lo entregado."""

    ticket_id: int
    delivered_to: tuple[str, ...]
    delivered_truncated: bool
    similarity: float
    matched_unit_type: str
    excerpt: str
    historical_team: str | None
    historical_category: str | None
    historical_priority: str | None


@dataclass
class _Delivery:
    evidence: SimilarTicketData
    truncated: bool


class EvidenceRegistry:
    def __init__(self, analyzed_ticket_id: int) -> None:
        self._analyzed = analyzed_ticket_id
        self._retrieved: dict[str, set[int]] = {}
        self._delivered: dict[str, dict[int, _Delivery]] = {}
        self._searches: dict[SearchKey, list[SimilarTicketData]] = {}

    # --- Caché de búsquedas (protocolo `SearchCache` de las herramientas) -----------------------

    def get(self, key: SearchKey) -> list[SimilarTicketData] | None:
        return self._searches.get(key)

    def put(self, key: SearchKey, results: list[SimilarTicketData]) -> None:
        self._searches[key] = list(results)

    # --- Evidencia -----------------------------------------------------------------------------

    def record_retrieved(self, agent: str, precedents: Iterable[SimilarTicketData]) -> None:
        ids = {self._checked(precedent).ticket_id for precedent in precedents}
        self._retrieved.setdefault(agent, set()).update(ids)

    def record_delivered(
        self,
        agent: str,
        precedents: Iterable[SimilarTicketData],
        *,
        truncated: Collection[int] = (),
    ) -> None:
        """Registra lo efectivamente entregado a `agent` (texto ya protegido y truncado)."""
        deliveries = self._delivered.setdefault(agent, {})
        for precedent in precedents:
            self._checked(precedent)
            deliveries[precedent.ticket_id] = _Delivery(
                precedent, precedent.ticket_id in set(truncated)
            )

    def in_scope(self, agent: str, ticket_id: int) -> bool:
        """El ticket analizado o un antecedente entregado a este agente."""
        return ticket_id == self._analyzed or ticket_id in self._delivered.get(agent, {})

    def retrieved_ticket_ids(self, agent: str) -> frozenset[int]:
        return frozenset(self._retrieved.get(agent, ()))

    def delivered_ticket_ids(self, agent: str) -> frozenset[int]:
        return frozenset(self._delivered.get(agent, {}))

    def omitted_ticket_ids(self, agent: str) -> frozenset[int]:
        return self.retrieved_ticket_ids(agent) - self.delivered_ticket_ids(agent)

    def delivered_precedent(self, agent: str, ticket_id: int) -> SimilarTicketData | None:
        delivery = self._delivered.get(agent, {}).get(ticket_id)
        return delivery.evidence if delivery is not None else None

    def precedent_sources(self) -> list[PrecedentSource]:
        """Antecedentes entregados a algún agente, por `ticket_id` y con los agentes receptores."""
        agents_by_ticket: dict[int, list[str]] = {}
        for agent in sorted(self._delivered):
            for ticket_id in self._delivered[agent]:
                agents_by_ticket.setdefault(ticket_id, []).append(agent)
        sources: list[PrecedentSource] = []
        for ticket_id in sorted(agents_by_ticket):
            agents = agents_by_ticket[ticket_id]
            deliveries = [self._delivered[agent][ticket_id] for agent in agents]
            first = deliveries[0].evidence
            sources.append(
                PrecedentSource(
                    ticket_id=ticket_id,
                    delivered_to=tuple(agents),
                    delivered_truncated=any(d.truncated for d in deliveries),
                    similarity=first.similarity,
                    matched_unit_type=first.matched_unit_type,
                    excerpt=first.excerpt,
                    historical_team=first.historical_team,
                    historical_category=first.historical_category,
                    historical_priority=first.historical_priority,
                )
            )
        return sources

    def _checked(self, precedent: SimilarTicketData) -> SimilarTicketData:
        if precedent.ticket_id == self._analyzed:
            raise ValueError("El ticket analizado no puede registrarse como antecedente.")
        return precedent
