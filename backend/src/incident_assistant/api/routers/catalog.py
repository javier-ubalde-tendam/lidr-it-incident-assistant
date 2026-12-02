"""Ruta del catálogo derivado (contracts/api-rest.md §3; FR-018)."""

from fastapi import APIRouter

from incident_assistant.api.deps import CurrentUser, Dependencies
from incident_assistant.api.schemas.catalog import CatalogOut
from incident_assistant.api.schemas.common import UNAUTHENTICATED

router = APIRouter(prefix="/api/v1/catalog", tags=["catalog"])


@router.get("", responses=UNAUTHENTICATED)
def get_catalog(_user: CurrentUser, dependencies: Dependencies) -> CatalogOut:
    return CatalogOut.model_validate(dependencies.catalog_service.current())
