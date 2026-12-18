"""Guardas de alcance de la API (T134 de 001 adaptado por D-11; R-21; FR-041).

Rutas (T010, evoluciona con los incrementos) y, desde T057, capas, red, dependencias y ausencia de
chat o pregunta libre. Son guardas estáticas y offline: analizan el árbol sintáctico del código
fuente y el `pyproject.toml`, sin base de datos, sin red y sin proveedores.
"""

import ast
import sys
import tomllib
from pathlib import Path

import pytest

from incident_assistant.api.app import create_app
from tests.support.route_whitelist import (
    FORBIDDEN_PATH_WORDS,
    ROUTE_WHITELIST,
    exposed_routes,
)

pytestmark = pytest.mark.req("002:FR-041", "RA-02", "R-21")

BACKEND_DIR = Path(__file__).resolve().parents[2]
SOURCE_DIR = BACKEND_DIR / "src"
PACKAGE = "incident_assistant"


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


def test_the_final_whitelist_has_fifteen_pairs_and_the_documentation_routes() -> None:
    application = create_app()
    documentation = {route.path for route in application.routes if hasattr(route, "path")} & {
        "/openapi.json",
        "/docs",
    }

    assert len(ROUTE_WHITELIST) == 15
    assert documentation == {"/openapi.json", "/docs"}


# --------------------------------------------------------------------------------------------
# Capas (R-21): grafo estático de importaciones del paquete `incident_assistant`.
# --------------------------------------------------------------------------------------------


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(SOURCE_DIR).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _import_graph() -> dict[str, set[str]]:
    paths = {_module_name(path): path for path in (SOURCE_DIR / PACKAGE).rglob("*.py")}
    graph: dict[str, set[str]] = {}
    for module, path in paths.items():
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        targets: set[str] = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                targets.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package.split(".")
                    base = base[: len(base) - (node.level - 1)]
                    origin = ".".join([*base, *([node.module] if node.module else [])])
                else:
                    origin = node.module or ""
                targets.add(origin)
                targets.update(f"{origin}.{alias.name}" for alias in node.names)
        graph[module] = {target for target in targets if target in paths}
    return graph


def _area(module: str) -> str:
    """Primer componente bajo `incident_assistant` (`agents`, `tools`, `bootstrap`...)."""
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else ""


def _edges(sources: set[str], targets: set[str]) -> list[str]:
    return sorted(
        f"{source} -> {target}"
        for source, imported in _import_graph().items()
        if _area(source) in sources
        for target in imported
        if _area(target) in targets
    )


def _closure(area: str) -> set[str]:
    graph = _import_graph()
    pending = [module for module in graph if _area(module) == area]
    seen: set[str] = set()
    while pending:
        module = pending.pop()
        if module not in seen:
            seen.add(module)
            pending.extend(graph[module])
    return seen


IMPORT_PROCESS_MODULES = (
    "incident_assistant.ingestion.service",
    "incident_assistant.ingestion.applier",
    "incident_assistant.ingestion.jobs",
    "incident_assistant.ingestion.readers",
    "incident_assistant.cli.import_tickets",
)
AI_AREAS = {"agents", "llm", "tools", "orchestration"}
SERVICE_AREAS = {
    "approvals",
    "auth",
    "embeddings",
    "protection",
    "resolutions",
    "retrieval",
    "tickets",
}


@pytest.mark.parametrize("area", ["agents", "tools", "orchestration"])
def test_ai_layers_do_not_import_ingestion_or_cli_directly(area: str) -> None:
    assert _edges({area}, {"ingestion", "cli"}) == []


@pytest.mark.parametrize("area", ["agents", "tools", "orchestration"])
def test_the_transitive_closure_of_ai_layers_excludes_the_import_process(area: str) -> None:
    reached = _closure(area)

    offending = sorted(
        module
        for module in reached
        if any(module == bad or module.startswith(f"{bad}.") for bad in IMPORT_PROCESS_MODULES)
        or _area(module) in {"ingestion", "cli"}
    )
    assert offending == []


def test_ingestion_repositories_are_only_wired_by_the_composition_root() -> None:
    """Fuera de `ingestion` y `cli`, solo `bootstrap` (raíz de composición) las instancia.

    Los servicios (p. ej. `ResolutionService`) reciben los repositorios inyectados.
    """
    consumers = sorted(
        source
        for source, imported in _import_graph().items()
        if _area(source) not in {"ingestion", "cli"}
        and any(
            target.startswith("incident_assistant.ingestion.repositories") for target in imported
        )
    )

    assert consumers == ["incident_assistant.bootstrap"]


def test_services_do_not_import_api_agents_or_orchestration() -> None:
    assert _edges(SERVICE_AREAS, {"api", "agents", "orchestration"}) == []


def test_resolutions_does_not_import_ai_layers() -> None:
    assert _edges({"resolutions"}, AI_AREAS) == []


# --------------------------------------------------------------------------------------------
# Red: solo clientes de OpenAI (LLM y embeddings); sin escrituras externas ni ServiceNow.
# --------------------------------------------------------------------------------------------

NETWORK_LIBRARIES = frozenset(
    {
        "httpx",
        "requests",
        "urllib",
        "urllib3",
        "http",
        "socket",
        "aiohttp",
        "websockets",
        "smtplib",
        "ftplib",
        "imaplib",
        "poplib",
        "telnetlib",
        "xmlrpc",
        "grpc",
        "boto3",
        "paramiko",
    }
)
OPENAI_CLIENT_NAMES = frozenset({"OpenAI", "AsyncOpenAI", "AzureOpenAI", "AsyncAzureOpenAI"})
OPENAI_ALLOWED_MODULES = frozenset(
    {
        "incident_assistant/llm/openai_responses.py",
        "incident_assistant/embeddings/providers/openai_provider.py",
    }
)


def _source_files() -> list[Path]:
    return sorted((SOURCE_DIR / PACKAGE).rglob("*.py"))


def _relative(path: Path) -> str:
    return path.relative_to(SOURCE_DIR).as_posix()


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_the_backend_imports_no_network_library_besides_the_openai_sdk() -> None:
    offenders = sorted(
        f"{_relative(path)}: {sorted(_imported_roots(path) & NETWORK_LIBRARIES)}"
        for path in _source_files()
        if _imported_roots(path) & NETWORK_LIBRARIES
    )

    assert offenders == []


def test_openai_is_only_imported_and_instantiated_by_the_llm_and_embedding_providers() -> None:
    importers = {_relative(path) for path in _source_files() if "openai" in _imported_roots(path)}
    creators: set[str] = set()
    for path in _source_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                function = node.func
                name = (
                    function.id if isinstance(function, ast.Name) else getattr(function, "attr", "")
                )
                if name in OPENAI_CLIENT_NAMES:
                    creators.add(_relative(path))

    # `llm/base.py` y `embeddings/providers/base.py` solo importan tipos de error del SDK.
    assert creators == OPENAI_ALLOWED_MODULES
    assert importers >= OPENAI_ALLOWED_MODULES
    assert {
        path for path in importers if path.split("/")[1] not in {"llm", "embeddings", "config.py"}
    } == set()


def _code_strings(tree: ast.Module) -> list[str]:
    """Identificadores, importaciones y literales de código; excluye docstrings y comentarios."""
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.append(node.id)
        elif isinstance(node, ast.Attribute):
            found.append(node.attr)
        elif isinstance(node, ast.alias):
            found.append(node.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            found.append(node.value)
    return found


@pytest.mark.req("002:FR-049")
def test_the_backend_has_no_servicenow_integration_nor_external_urls() -> None:
    """Una mención en un docstring (conector futuro, Constitution V) no es una integración."""
    offenders: list[str] = []
    for path in _source_files():
        for value in _code_strings(ast.parse(path.read_text(encoding="utf-8"))):
            if "servicenow" in value.lower() or "service-now" in value.lower():
                offenders.append(f"{_relative(path)}: ServiceNow")
            if value.startswith(("http://", "https://")):
                offenders.append(f"{_relative(path)}: {value}")

    assert offenders == []


# --------------------------------------------------------------------------------------------
# Dependencias: lista aprobada (001/R-22 + streamlit y httpx).
# --------------------------------------------------------------------------------------------

APPROVED_RUNTIME = frozenset(
    {
        "sqlalchemy",
        "psycopg",
        "pgvector",
        "alembic",
        "pydantic",
        "pydantic-settings",
        "openai",
        "tzdata",
        "fastapi",
        "uvicorn",
    }
)
APPROVED_DEV = frozenset({"pytest", "httpx", "ruff", "mypy"})
APPROVED_IMPORT_ROOTS = frozenset(
    {
        "sqlalchemy",
        "psycopg",
        "pgvector",
        "alembic",
        "pydantic",
        "pydantic_core",  # parte de pydantic (errores de validación personalizados)
        "pydantic_settings",
        "openai",
        "tzdata",
        "fastapi",
        "starlette",  # dependencia directa de FastAPI (middleware)
        "uvicorn",
        "incident_assistant",
        "evals",
    }
)


def _requirement_name(requirement: str) -> str:
    for separator in ("[", ">", "<", "=", "~", "!", ";", " "):
        requirement = requirement.split(separator)[0]
    return requirement.lower()


def test_backend_dependencies_are_limited_to_the_approved_list() -> None:
    project = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text(encoding="utf-8"))

    runtime = {_requirement_name(item) for item in project["project"]["dependencies"]}
    dev = {_requirement_name(item) for item in project["dependency-groups"]["dev"]}

    assert runtime == APPROVED_RUNTIME
    assert dev == APPROVED_DEV
    assert set(project["dependency-groups"]) == {"dev"}


def test_backend_source_imports_only_stdlib_or_approved_packages() -> None:
    offenders = sorted(
        f"{_relative(path)}: {root}"
        for path in _source_files()
        for root in _imported_roots(path)
        if root not in sys.stdlib_module_names and root not in APPROVED_IMPORT_ROOTS
    )

    assert offenders == []


# --------------------------------------------------------------------------------------------
# Sin chat ni pregunta libre (FR-015, FR-038, FR-039, FR-041, FR-049; MVP-01, MVP-02, MVP-11).
# --------------------------------------------------------------------------------------------

FORBIDDEN_FIELD_WORDS = ("chat", "question", "pregunta", "prompt", "query", "ask", "instruction")


def _property_names(node: object, components: dict[str, object], seen: set[str]) -> set[str]:
    names: set[str] = set()
    if isinstance(node, dict):
        reference = node.get("$ref")
        if isinstance(reference, str):
            name = reference.rsplit("/", 1)[-1]
            if name not in seen:
                seen.add(name)
                names |= _property_names(components[name], components, seen)
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                names.update(value)
            names |= _property_names(value, components, seen)
    elif isinstance(node, list):
        for item in node:
            names |= _property_names(item, components, seen)
    return names


def test_no_request_body_or_parameter_carries_chat_or_free_question_fields() -> None:
    document = create_app().openapi()
    components = document.get("components", {}).get("schemas", {})
    offending: list[str] = []
    for path, item in document["paths"].items():
        for method, operation in item.items():
            request = operation.get("requestBody", {})
            fields = _property_names(request, components, set())
            fields |= {parameter["name"] for parameter in operation.get("parameters", [])}
            offending.extend(
                f"{method.upper()} {path}: {field}"
                for field in sorted(fields)
                if any(word in field.lower() for word in FORBIDDEN_FIELD_WORDS)
            )

    assert offending == []


def test_the_backend_defines_no_chat_or_free_question_symbols() -> None:
    offenders = sorted(
        f"{_relative(path)}: {node.name}"
        for path in _source_files()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and any(word in node.name.lower() for word in ("chat", "free_question", "ask_assistant"))
    )

    assert offenders == []
