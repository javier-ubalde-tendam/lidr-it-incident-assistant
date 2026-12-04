"""Contratos Pydantic de las herramientas de lectura de los agentes (agents-and-tools.md §3).

Argumentos y resultados rechazan campos adicionales (`extra="forbid"`); el esquema JSON estricto se
genera a partir de ellos. Decisiones de diseño:

- **D-12**: el resultado del ticket analizado (`AnalyzedTicketData`) **no tiene** campos de
  etiquetas (`category`, `priority`, `assignment_group`): no se rellenan con `null`, no existen. Los
  antecedentes (`PrecedentTicketData`) las conservan.
- El historial omite el autor.
- `top_k` de `search_similar_tickets` es opcional (`null` ⇒ `SEARCH_DEFAULT_TOP_K`, la herramienta
  tiene un valor por defecto en configuration.md) y su máximo es `AGENT_SEARCH_MAX_TOP_K`.
- `get_ticket_resolutions` (I2-C) solo lee resoluciones de antecedentes entregados al Investigador
  (alcance por `EvidenceRegistry`, nunca el ticket analizado). Cada resolución conserva su
  procedencia, su estado de validación y `source_validation_status` (p. ej. `synthetic_unreviewed`
  para las generadas con IA y sin revisar): el modelo los recibe tal cual y nunca se presentan como
  confirmados por un técnico. `version_id` (identificador interno de la versión) no forma parte del
  resultado del modelo.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from incident_assistant.llm.base import ToolDefinition
from incident_assistant.llm.schema import strict_json_schema

ToolName = Literal[
    "get_ticket",
    "get_ticket_history",
    "get_catalog",
    "search_similar_tickets",
    "get_ticket_resolutions",
]
UNKNOWN_TOOL = "unknown"
KNOWN_TOOLS: frozenset[str] = frozenset(
    {
        "get_ticket",
        "get_ticket_history",
        "get_catalog",
        "search_similar_tickets",
        "get_ticket_resolutions",
    }
)
# Matriz de autorización por agente (research R-04).
TOOL_MATRIX: Mapping[str, frozenset[str]] = {
    "triage": frozenset(
        {"get_ticket", "get_ticket_history", "get_catalog", "search_similar_tickets"}
    ),
    "investigator": frozenset(
        {"get_ticket", "get_ticket_history", "search_similar_tickets", "get_ticket_resolutions"}
    ),
}
LABEL_FIELDS = frozenset({"category", "priority", "assignment_group", "team"})
HISTORY_MAX_LIMIT = 20
# Antecedentes distintos entregados a cada agente en toda la etapa (el Investigador devuelve un
# veredicto por antecedente y su esquema admite ≤ 10).
MAX_DELIVERED_PRECEDENTS: Mapping[str, int] = {"investigator": 10}
QUERY_TEXT_MAX_CHARS = 1000


# --- Argumentos -------------------------------------------------------------------------------


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class GetTicketArgs(ToolArguments):
    ticket_id: int = Field(ge=1, description="Identificador interno del ticket (≥ 1).")


class GetTicketHistoryArgs(ToolArguments):
    ticket_id: int = Field(ge=1, description="Identificador interno del ticket (≥ 1).")
    limit: int = Field(
        ge=1, le=HISTORY_MAX_LIMIT, description="Número de entradas más recientes (1–20)."
    )


class GetTicketResolutionsArgs(ToolArguments):
    ticket_id: int = Field(
        ge=1,
        description="Identificador de un antecedente que ya te ha devuelto la búsqueda de tickets "
        "similares (≥ 1).",
    )


class GetCatalogArgs(ToolArguments):
    pass


class SearchSimilarTicketsArgs(ToolArguments):
    query_source: Literal["analyzed_ticket", "text"] = Field(
        description="`analyzed_ticket` busca con el ticket analizado; `text` con `query_text`."
    )
    query_text: str | None = Field(
        default=None,
        max_length=QUERY_TEXT_MAX_CHARS,
        description="Texto de la consulta (≤ 1000). Obligatorio con `text`; `null` en otro caso.",
    )
    top_k: int | None = Field(
        default=None, ge=1, description="Número de antecedentes; `null` usa el valor por defecto."
    )

    @model_validator(mode="after")
    def _coherent_query(self) -> SearchSimilarTicketsArgs:
        if self.query_source == "text":
            if self.query_text is None or not self.query_text.strip():
                raise ValueError("query_text_required")
        elif self.query_text is not None:
            raise ValueError("query_text_not_allowed")
        return self


# --- Resultados ---------------------------------------------------------------------------------


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnalyzedTicketData(ToolResult):
    """Ticket analizado: sin campos de etiquetas (D-12)."""

    ticket_id: int
    source_key: str
    short_description: str
    description: str
    summary: str | None
    status: str
    opened_at: datetime | None


class PrecedentTicketData(AnalyzedTicketData):
    """Antecedente entregado: conserva su asignación histórica."""

    category: str | None
    priority: str | None
    assignment_group: str | None
    resolved_at: datetime | None


class GetAnalyzedTicketResult(ToolResult):
    status: Literal["found"]
    ticket: AnalyzedTicketData
    truncated: bool = False


class GetPrecedentTicketResult(ToolResult):
    status: Literal["found"]
    ticket: PrecedentTicketData
    truncated: bool = False


class HistoryEntryData(ToolResult):
    entry_type: str | None
    entry_at: datetime
    content: str


class GetTicketHistoryResult(ToolResult):
    status: Literal["found"]
    entries: list[HistoryEntryData]
    total: int
    truncated: bool = False


class CatalogValueData(ToolResult):
    value: str
    ticket_count: int


class GetCatalogResult(ToolResult):
    categories: list[CatalogValueData]
    priorities: list[CatalogValueData]
    teams: list[CatalogValueData]
    truncated: bool = False


class SimilarTicketData(ToolResult):
    """Antecedente devuelto por la búsqueda (frozen: también es evidencia del registro)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ticket_id: int
    source_key: str
    similarity: float
    matched_unit_type: Literal["description", "summary"]
    excerpt: str
    historical_category: str | None
    historical_priority: str | None
    historical_team: str | None
    status: str


class SearchSimilarTicketsResult(ToolResult):
    status: Literal["results", "no_results"]
    results: list[SimilarTicketData]
    truncated: bool = False


class ResolutionData(ToolResult):
    """Versión vigente de una resolución entregada al modelo (frozen: también es evidencia)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    resolution_id: int
    version_no: int
    provenance: Literal["imported", "technician_confirmed"]
    validation_status: Literal["not_validated_by_technician", "technician_confirmed"]
    source_validation_status: str | None
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    notes: str | None


class GetTicketResolutionsResult(ToolResult):
    status: Literal["found", "no_resolutions"]
    resolutions: list[ResolutionData]
    truncated: bool = False


# --- Especificaciones ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    name: ToolName
    description: str
    arguments: type[ToolArguments]
    ticket_scoped: bool = False  # `ticket_id` debe estar dentro del alcance del EvidenceRegistry
    resolution_scoped: bool = False  # `ticket_id` debe ser un antecedente entregado al agente
    uses_embeddings: bool = False


def _search_arguments(max_top_k: int) -> type[SearchSimilarTicketsArgs]:
    return create_model(
        "SearchSimilarTicketsArgs",
        __base__=SearchSimilarTicketsArgs,
        top_k=(
            int | None,
            Field(
                default=None,
                ge=1,
                le=max_top_k,
                description=f"Número de antecedentes (1–{max_top_k}); `null` usa el valor por "
                "defecto.",
            ),
        ),
    )


def build_tool_specs(*, agent_search_max_top_k: int) -> dict[str, ToolSpec]:
    """Herramientas de lectura de los agentes (el alcance por agente lo fija `TOOL_MATRIX`)."""
    specs = (
        ToolSpec(
            "get_ticket",
            "Devuelve el contenido de un ticket: el analizado o un antecedente ya recibido.",
            GetTicketArgs,
            ticket_scoped=True,
        ),
        ToolSpec(
            "get_ticket_history",
            "Devuelve las entradas más recientes del historial (comentarios y notas) de un "
            "ticket: el analizado o un antecedente ya recibido.",
            GetTicketHistoryArgs,
            ticket_scoped=True,
        ),
        ToolSpec(
            "get_catalog",
            "Devuelve los valores vigentes de categoría, prioridad y equipo con su número de "
            "tickets.",
            GetCatalogArgs,
        ),
        ToolSpec(
            "search_similar_tickets",
            "Busca tickets históricos similares al ticket analizado o a un texto. Devuelve "
            "extractos y la asignación histórica (categoría, prioridad, equipo) de cada uno.",
            _search_arguments(agent_search_max_top_k),
            uses_embeddings=True,
        ),
        ToolSpec(
            "get_ticket_resolutions",
            "Devuelve las resoluciones vigentes de un antecedente que ya has recibido de la "
            "búsqueda de tickets similares, con su procedencia y estado de validación. Distingue "
            "`no_resolutions` (el antecedente no tiene resoluciones) de un error de la consulta.",
            GetTicketResolutionsArgs,
            resolution_scoped=True,
        ),
    )
    return {spec.name: spec for spec in specs}


def tool_definitions(specs: Mapping[str, ToolSpec], names: Iterable[str]) -> list[ToolDefinition]:
    """Definiciones con esquema estricto para el proveedor, en orden alfabético."""
    definitions: list[ToolDefinition] = []
    for name in sorted(names):
        spec = specs.get(name)
        if spec is None:
            raise ValueError(f"La herramienta {name} no está implementada.")
        parameters: dict[str, Any] = strict_json_schema(spec.arguments)
        definitions.append(ToolDefinition(spec.name, spec.description, parameters))
    return definitions
