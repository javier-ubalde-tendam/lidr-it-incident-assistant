"""La búsqueda y la recuperación de soluciones solo se ofrecen por servicios y CLI (FR-038).

Los servicios se registran en `build_dependencies` y ninguna ruta de FastAPI los expone todavía
(Constitution III). Desde 002 (D-11, T010) la aserción de rutas es la lista blanca exacta de
método + ruta del incremento vigente (`tests/support/route_whitelist.py`), que sustituye a la
restricción original de que solo existiera `/health`.
"""

import pytest

from incident_assistant.api.app import app
from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.resolutions.service import ResolutionService
from incident_assistant.retrieval.service import RetrievalService
from tests.support.route_whitelist import ROUTE_WHITELIST, exposed_routes

pytestmark = pytest.mark.req("FR-038")


def test_api_only_exposes_the_whitelisted_routes() -> None:
    exposed = exposed_routes(app)

    assert exposed == ROUTE_WHITELIST
    assert ("GET", "/health") in exposed


def test_dependencies_register_separate_retrieval_and_resolution_services() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@localhost/db", embedding_provider="none"
    )
    deps = build_dependencies(settings)
    try:
        assert isinstance(deps.retrieval_service, RetrievalService)
        assert isinstance(deps.resolution_service, ResolutionService)
    finally:
        deps.close()
