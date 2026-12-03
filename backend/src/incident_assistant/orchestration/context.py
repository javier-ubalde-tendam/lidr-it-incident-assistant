"""`ContextService`: contexto inicial (CAG) de una etapa por prioridades y presupuesto (R-06; T020).

Secciones por prioridad (las dos primeras, que forman las instrucciones del mensaje `developer`,
nunca se recortan):

1. instrucciones, restricciones y formato (prompt versionado);
2. herramientas autorizadas y límites aplicables;
3. datos protegidos del ticket analizado (la descripción y el resumen se recortan con marcador);
4. valores válidos del catálogo (solo Triage; nunca se recorta: si no cabe ⇒ `limit_reached` con
   `context_budget`);
5. resultado validado del Triage (solo Investigador; el resumen se recorta).

El historial, los antecedentes y las resoluciones **no** forman parte del contexto inicial: solo
llegan por herramientas. El ticket, el catálogo y el triage se serializan como JSON dentro de la
clave `DATOS_NO_CONFIABLES`, de modo que su contenido no puede cerrar el bloque ni hacerse pasar por
instrucciones (FR-028); todo texto se protege con `DataProtector.anonymize_for_external` (FR-027).
El ticket procede de `TicketSnapshot`, que no tiene categoría, prioridad ni equipo (D-12); los
valores legítimos del catálogo no son las etiquetas del ticket analizado.

Se registran la composición y los tamaños de cada sección (`context_composition`), nunca su texto.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from incident_assistant.agents.spec import AgentName, AgentSpec
from incident_assistant.llm.base import LLMItem, message_item
from incident_assistant.protection.protector import DataProtector
from incident_assistant.protection.recursive import protect_texts
from incident_assistant.tickets.catalog import Catalog, CatalogEntry, without_sensitive_values
from incident_assistant.tickets.views import TicketSnapshot
from incident_assistant.tools.truncation import MARKER

logger = logging.getLogger(__name__)

CONTEXT_BUILT_EVENT = "context_built"
CONTEXT_BUDGET_REASON = "context_budget"
UNTRUSTED_KEY = "DATOS_NO_CONFIABLES"


@dataclass(frozen=True)
class ContextSection:
    section: str
    chars: int
    items: int
    truncated: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "section": self.section,
            "chars": self.chars,
            "items": self.items,
            "truncated": self.truncated,
        }


@dataclass(frozen=True)
class AgentContext:
    instructions: str  # mensaje `developer`: prompt + herramientas y límites
    initial_items: Sequence[LLMItem]  # DATOS_NO_CONFIABLES (JSON protegido)
    composition: list[ContextSection]  # se traza; nunca el texto
    limit_reason: str | None = None  # `context_budget` si no cabe en CONTEXT_MAX_CHARS


@dataclass(frozen=True)
class TriageContext:
    """Resultado validado del Triage que recibe el Investigador (resumen y categoría)."""

    summary: str
    category: str | None


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _catalog_data(catalog: Catalog) -> dict[str, list[dict[str, object]]]:
    def values(entries: list[CatalogEntry]) -> list[dict[str, object]]:
        return [{"value": e.value, "ticket_count": e.ticket_count} for e in entries]

    return {
        "categories": values(catalog.categories),
        "priorities": values(catalog.priorities),
        "teams": values(catalog.teams),
    }


class ContextService:
    def __init__(self, protector: DataProtector) -> None:
        self._protector = protector

    def build(
        self,
        agent: AgentName,
        ticket: TicketSnapshot,
        catalog: Catalog | None,
        triage: TriageContext | None,
        spec: AgentSpec,
    ) -> AgentContext:
        if agent == "triage" and catalog is None:
            raise ValueError("El Triage requiere el catálogo vigente.")
        budget = spec.limits.context_max_chars
        tools_section = _tools_section(spec)
        instructions = f"{spec.prompt.text}\n\n{tools_section}"
        data: dict[str, Any] = {"ticket": self._ticket_data(ticket)}
        if agent == "triage" and catalog is not None:
            catalog = without_sensitive_values(catalog, self._protector)
            data["catalog"] = protect_texts(self._protector, _catalog_data(catalog))
        if agent == "investigator" and triage is not None:
            data["triage"] = protect_texts(
                self._protector, {"summary": triage.summary, "category": triage.category}
            )
        original = {name: _json(section) for name, section in data.items()}
        fits = len(instructions) <= budget and self._fit(instructions, data, budget)
        composition = _composition(spec, tools_section, data, original)
        self._log(agent, composition, fits, catalog.withheld_values if catalog is not None else 0)
        if not fits:
            return AgentContext(instructions, [], composition, CONTEXT_BUDGET_REASON)
        item = message_item("user", _json({UNTRUSTED_KEY: data}))
        return AgentContext(instructions, [item], composition)

    def _ticket_data(self, ticket: TicketSnapshot) -> dict[str, Any]:
        opened_at = ticket.opened_at.isoformat() if ticket.opened_at is not None else None
        return protect_texts(  # type: ignore[no-any-return]
            self._protector,
            {
                "ticket_id": ticket.id,
                "source_key": ticket.source_key,
                "short_description": ticket.short_description,
                "description": ticket.description,
                "summary": ticket.summary,
                "status": ticket.status,
                "opened_at": opened_at,
            },
        )

    @staticmethod
    def _fit(instructions: str, data: dict[str, Any], budget: int) -> bool:
        """Recorta con marcador lo recortable (de menor a mayor prioridad) hasta que quepa."""
        trimmable = [
            ("triage", "summary"),
            ("ticket", "description"),
            ("ticket", "summary"),
        ]
        for section, name in trimmable:
            overflow = len(instructions) + len(_json({UNTRUSTED_KEY: data})) - budget
            if overflow <= 0:
                return True
            holder: dict[str, Any] | None = data.get(section)
            text = holder.get(name) if holder is not None else None
            if holder is not None and isinstance(text, str) and len(text) > len(MARKER):
                keep = max(0, len(text) - overflow - len(MARKER))
                holder[name] = text[:keep] + MARKER
        return len(instructions) + len(_json({UNTRUSTED_KEY: data})) <= budget

    @staticmethod
    def _log(agent: str, composition: list[ContextSection], fits: bool, withheld: int) -> None:
        counts = {section.section: section.chars for section in composition}
        if withheld:
            counts["catalogo_omitidos"] = withheld  # valores retirados por contener datos sensibles
        logger.info(
            CONTEXT_BUILT_EVENT,
            extra={
                "agent": agent,
                "status": "ok" if fits else "limit_reached",
                "counts": counts,
            },
        )


def _tools_section(spec: AgentSpec) -> str:
    limits = spec.limits
    return (
        "## Herramientas autorizadas y límites\n"
        f"Herramientas autorizadas: {', '.join(sorted(spec.allowed_tools))}.\n"
        f"Límites de la etapa: {limits.max_iterations} iteraciones del modelo como máximo, "
        f"{limits.max_tool_calls} llamadas a herramientas y {limits.timeout_seconds:g} segundos."
    )


def _composition(
    spec: AgentSpec, tools_section: str, data: dict[str, Any], original: dict[str, str]
) -> list[ContextSection]:
    sections = [
        ContextSection("instrucciones", len(spec.prompt.text), 1, False),
        ContextSection(
            "herramientas_y_limites", len(tools_section), len(spec.allowed_tools), False
        ),
    ]
    names = {"ticket": "ticket", "catalog": "catalogo", "triage": "triage"}
    for key, section in data.items():
        rendered = _json(section)
        items = sum(len(section[dimension]) for dimension in section) if key == "catalog" else 1
        sections.append(ContextSection(names[key], len(rendered), items, rendered != original[key]))
    return sections
