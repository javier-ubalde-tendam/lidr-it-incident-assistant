"""Guardas de alcance de la API (T134 de 001 adaptado por D-11; R-21; FR-041).

En el incremento 1 solo se comprueba la parte de rutas: la lista blanca exacta de pares
método + ruta. Las guardas de capas, red y dependencias llegan con T057.
"""

import pytest

from incident_assistant.api.app import create_app
from tests.support.route_whitelist import (
    FORBIDDEN_PATH_WORDS,
    ROUTE_WHITELIST,
    exposed_routes,
)

pytestmark = pytest.mark.req("002:FR-041", "RA-02", "R-21")


def test_the_api_exposes_exactly_the_whitelisted_method_and_route_pairs() -> None:
    assert exposed_routes(create_app()) == ROUTE_WHITELIST


def test_the_openapi_document_describes_exactly_the_whitelisted_pairs() -> None:
    paths = create_app().openapi()["paths"]

    documented = {(method.upper(), path) for path, item in paths.items() for method in item}
    assert documented == ROUTE_WHITELIST


def test_no_route_offers_search_chat_import_or_free_text_queries() -> None:
    offending = [
        path
        for _, path in exposed_routes(create_app())
        if any(word in path.lower() for word in FORBIDDEN_PATH_WORDS)
    ]

    assert offending == []


def test_business_routes_live_under_the_versioned_prefix_except_health() -> None:
    outside = [path for _, path in exposed_routes(create_app()) if path != "/health"]

    assert outside and all(path.startswith("/api/v1/") for path in outside)
