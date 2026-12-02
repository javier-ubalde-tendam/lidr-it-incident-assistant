"""Esquemas del catálogo derivado (contracts/api-rest.md §3)."""

from incident_assistant.api.schemas.common import ApiModel


class CatalogEntryOut(ApiModel):
    value: str
    ticket_count: int


class CatalogOut(ApiModel):
    categories: list[CatalogEntryOut]
    priorities: list[CatalogEntryOut]
    teams: list[CatalogEntryOut]
    sha256: str
