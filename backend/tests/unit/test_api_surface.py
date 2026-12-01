"""La búsqueda y la recuperación de soluciones solo se ofrecen por servicios y CLI (FR-038).

Los servicios se registran en `build_dependencies` y ninguna ruta de FastAPI los expone todavía
(Constitution III).
"""

import pytest

from incident_assistant.api.app import app
from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.resolutions.service import ResolutionService
from incident_assistant.retrieval.service import RetrievalService

pytestmark = pytest.mark.req("FR-038")


def test_api_only_exposes_the_health_endpoint() -> None:
    paths = {getattr(route, "path", "") for route in app.routes}

    assert "/health" in paths
    assert not [path for path in paths if "search" in path or "resolution" in path]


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
