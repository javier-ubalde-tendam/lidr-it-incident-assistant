"""Lista blanca exacta de pares método + ruta de la API por incremento (R-21, D-11; FR-041).

Cada incremento añade solo sus pares en el mismo cambio que sus rutas (api-rest.md §9). Las rutas de
documentación de FastAPI se tratan aparte y la API solo se publica en `127.0.0.1`.
"""

from typing import Final

from fastapi import FastAPI
from fastapi.routing import APIRoute

RoutePair = tuple[str, str]

INCREMENT_1: Final[frozenset[RoutePair]] = frozenset(
    {
        ("GET", "/health"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/auth/logout"),
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/catalog"),
        ("GET", "/api/v1/tickets"),
        ("GET", "/api/v1/tickets/{ticket_id}"),
    }
)

INCREMENT_2: Final[frozenset[RoutePair]] = frozenset(
    {
        ("POST", "/api/v1/tickets/{ticket_id}/analyze"),
        ("GET", "/api/v1/tickets/{ticket_id}/analyses"),
        ("GET", "/api/v1/analyses/{analysis_id}"),
        ("GET", "/api/v1/analyses/{analysis_id}/trace"),
    }
)

INCREMENT_3: Final[frozenset[RoutePair]] = frozenset(
    {
        ("POST", "/api/v1/analyses/{analysis_id}/decision"),
    }
)

INCREMENT_4: Final[frozenset[RoutePair]] = frozenset(
    {
        ("GET", "/api/v1/tickets/{ticket_id}/resolution"),
        ("POST", "/api/v1/tickets/{ticket_id}/resolution"),
        ("PUT", "/api/v1/tickets/{ticket_id}/resolution"),
    }
)

# Lista blanca final de 15 pares (api-rest.md §9).
ROUTE_WHITELIST: Final[frozenset[RoutePair]] = INCREMENT_1 | INCREMENT_2 | INCREMENT_3 | INCREMENT_4

DOCUMENTATION_PATHS: Final[frozenset[str]] = frozenset(
    {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
)
FORBIDDEN_PATH_WORDS: Final[tuple[str, ...]] = ("search", "chat", "import", "ingest", "query")


def exposed_routes(application: FastAPI) -> set[RoutePair]:
    """Pares método + ruta de negocio de la aplicación, incluidos los de routers incluidos.

    FastAPI agrupa cada `include_router` en un nodo propio (`original_router` + prefijo de la
    inclusión), así que se recorre recursivamente; incluye rutas fuera del esquema OpenAPI.
    """
    pairs: set[RoutePair] = set()

    def walk(routes: list[object], prefix: str) -> None:
        for route in routes:
            nested = getattr(route, "original_router", None)
            if nested is not None:
                walk(nested.routes, prefix + route.include_context.prefix)  # type: ignore[attr-defined]
            elif isinstance(route, APIRoute):
                pairs.update((method, prefix + route.path) for method in route.methods)

    walk(list(application.routes), "")
    return pairs
