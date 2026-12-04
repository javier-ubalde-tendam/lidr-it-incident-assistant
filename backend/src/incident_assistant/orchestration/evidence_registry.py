"""Registro de evidencia de un análisis (research R-07; FR-013, FR-015; AC-02).

Distingue tres estados de un antecedente por agente:

- **recuperado**: la búsqueda lo devolvió internamente;
- **entregado**: llegó al modelo tras protección y truncado (por elementos completos). Solo esto es
  evidencia citable y entra en el alcance de `get_ticket`/`get_ticket_history` de ese agente;
- **omitido**: recuperado pero no entregado (truncado): ni se cita ni se registra como fuente.

También guarda la **caché de búsquedas** del análisis (clave: parámetros normalizados). Es un
registro por análisis, en memoria: no hay estado compartido entre registros ni caché global de datos
de tickets. La caché almacena lo recuperado; cada solicitante recibe (y registra) su propia entrega.

Las resoluciones de un antecedente (`get_ticket_resolutions`, solo Investigador) siguen el mismo
criterio: se distingue la versión **recuperada** de la **entregada** (tras protección y truncado), y
solo lo entregado es citable. La entrega conserva procedencia, estado de validación y
`source_validation_status` tal como llegaron al modelo, y el texto protegido sobre el que se
validan las citas literales.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from incident_assistant.tools.contracts import ResolutionData, SimilarTicketData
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


@dataclass(frozen=True)
class ResolutionSource:
    """Fila de `analysis_sources` (`source_kind = 'resolution'`): versión exacta entregada.

    `source_validation_status` no tiene columna propia: se conserva en la versión
    (`ticket_resolution_versions`, inmutable y con `RESTRICT`) a la que apunta
    `resolution_version_id`.
    """

    ticket_id: int
    resolution_id: int
    resolution_version_id: int
    version_no: int
    provenance: str
    validation_status: str
    source_validation_status: str | None
    delivered_to: tuple[str, ...]
    delivered_truncated: bool


@dataclass(frozen=True)
class DeliveredResolution:
    """Resolución tal como se entregó a un agente (protegida y, en su caso, recortada)."""

    ticket_id: int
    version_id: int
    data: ResolutionData
    truncated: bool

    @property
    def delivered_texts(self) -> tuple[str, ...]:
        """Textos entregados, sobre los que debe ser literal una referencia citada."""
        fields = (
            self.data.solution_text,
            self.data.diagnosis,
            self.data.steps_text,
            self.data.notes,
        )
        return tuple(text for text in fields if text)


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
        self._retrieved_resolutions: dict[str, set[int]] = {}
        self._delivered_resolutions: dict[str, dict[int, DeliveredResolution]] = {}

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

    def in_precedent_scope(self, agent: str, ticket_id: int) -> bool:
        """Solo un antecedente entregado a este agente (nunca el ticket analizado)."""
        return ticket_id != self._analyzed and ticket_id in self._delivered.get(agent, {})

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

    # --- Resoluciones de antecedentes -----------------------------------------------------------

    def record_resolutions_retrieved(self, agent: str, version_ids: Iterable[int]) -> None:
        self._retrieved_resolutions.setdefault(agent, set()).update(version_ids)

    def record_resolutions_delivered(
        self,
        agent: str,
        ticket_id: int,
        deliveries: Iterable[tuple[int, ResolutionData]],
        *,
        truncated: Collection[int] = (),
    ) -> None:
        """Registra las versiones entregadas a `agent` (`version_id`, datos protegidos).

        `truncated` son los `resolution_id` cuyo texto se recortó. Un antecedente que el agente no
        recibió no admite resoluciones: lo comprueba el alcance de la herramienta, y aquí se
        reitera como invariante.
        """
        if not self.in_precedent_scope(agent, ticket_id):
            raise ValueError("Las resoluciones solo se registran de antecedentes entregados.")
        stored = self._delivered_resolutions.setdefault(agent, {})
        for version_id, data in deliveries:
            stored[version_id] = DeliveredResolution(
                ticket_id, version_id, data, data.resolution_id in set(truncated)
            )

    def delivered_resolutions(self, agent: str) -> list[DeliveredResolution]:
        return list(self._delivered_resolutions.get(agent, {}).values())

    def delivered_resolution(
        self, agent: str, resolution_id: int, version_no: int
    ) -> DeliveredResolution | None:
        for delivery in self._delivered_resolutions.get(agent, {}).values():
            if (delivery.data.resolution_id, delivery.data.version_no) == (
                resolution_id,
                version_no,
            ):
                return delivery
        return None

    def omitted_resolution_version_ids(self, agent: str) -> frozenset[int]:
        """Versiones recuperadas pero no entregadas (truncado): no son evidencia."""
        delivered = set(self._delivered_resolutions.get(agent, {}))
        return frozenset(self._retrieved_resolutions.get(agent, set()) - delivered)

    def resolution_sources(self) -> list[ResolutionSource]:
        """Versiones entregadas a algún agente, una por `resolution_version_id`."""
        agents_by_version: dict[int, list[str]] = {}
        for agent in sorted(self._delivered_resolutions):
            for version_id in self._delivered_resolutions[agent]:
                agents_by_version.setdefault(version_id, []).append(agent)
        sources: list[ResolutionSource] = []
        for version_id in sorted(agents_by_version):
            agents = agents_by_version[version_id]
            deliveries = [self._delivered_resolutions[agent][version_id] for agent in agents]
            first = deliveries[0]
            sources.append(
                ResolutionSource(
                    ticket_id=first.ticket_id,
                    resolution_id=first.data.resolution_id,
                    resolution_version_id=version_id,
                    version_no=first.data.version_no,
                    provenance=first.data.provenance,
                    validation_status=first.data.validation_status,
                    source_validation_status=first.data.source_validation_status,
                    delivered_to=tuple(agents),
                    delivered_truncated=any(d.truncated for d in deliveries),
                )
            )
        return sources
