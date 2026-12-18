"""Guardas de alcance del frontend (T057; R-21; Constitution III y VIII).

Estáticas y offline: analizan el código fuente de `incident_ui` y su `pyproject.toml`.
"""

import ast
import sys
import tomllib
from pathlib import Path

import pytest

FRONTEND_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = FRONTEND_DIR / "src" / "incident_ui"
API_CLIENT = "api_client.py"

NETWORK_LIBRARIES = frozenset(
    {
        "requests",
        "urllib",
        "urllib3",
        "http",
        "socket",
        "aiohttp",
        "websockets",
        "smtplib",
        "ftplib",
        "xmlrpc",
        "grpc",
        "openai",
        "psycopg",
        "sqlalchemy",
    }
)
APPROVED_RUNTIME = frozenset({"streamlit", "httpx"})
APPROVED_DEV = frozenset({"pytest", "ruff", "mypy"})
CHAT_WIDGETS = frozenset({"chat_input", "chat_message"})
FREE_TEXT_VIEWS = frozenset({"decision.py", "login.py", "resolution.py", "tickets.py"})
FORBIDDEN_WORDS = ("chat", "pregunta libre", "pregunta al asistente", "pregúntale")


def _sources() -> list[Path]:
    return sorted(SOURCE_DIR.rglob("*.py"))


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _requirement_name(requirement: str) -> str:
    for separator in ("[", ">", "<", "=", "~", "!", ";", " "):
        requirement = requirement.split(separator)[0]
    return requirement.lower()


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "RA-02", "R-21")
def test_the_frontend_never_imports_the_backend_package() -> None:
    offenders = [
        path.name
        for path in _sources()
        if "incident_assistant" in _imported_roots(path)
        or "incident_assistant" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "RA-02", "R-21")
def test_only_the_api_client_uses_httpx_and_no_other_network_library_is_imported() -> None:
    httpx_users = sorted(path.name for path in _sources() if "httpx" in _imported_roots(path))
    other = sorted(
        f"{path.name}: {sorted(_imported_roots(path) & NETWORK_LIBRARIES)}"
        for path in _sources()
        if _imported_roots(path) & NETWORK_LIBRARIES
    )

    assert httpx_users == [API_CLIENT]
    assert other == []


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "RA-02", "R-21")
def test_the_frontend_only_calls_the_configured_api_base_url() -> None:
    clients = [
        node
        for node in ast.walk(_tree(SOURCE_DIR / API_CLIENT))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"Client", "AsyncClient"}
    ]
    base_urls = [
        ast.unparse(keyword.value)
        for call in clients
        for keyword in call.keywords
        if keyword.arg == "base_url"
    ]
    literal_urls = sorted(
        f"{path.name}: {node.value}"
        for path in _sources()
        for node in ast.walk(_tree(path))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith(("http://", "https://"))
    )

    assert base_urls == ["self._settings.api_base_url"]
    # La única URL literal es el valor por defecto de `API_BASE_URL` (servicio `api` de Compose).
    assert literal_urls == ["config.py: http://api:8000"]


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "RA-02", "R-21")
def test_the_frontend_has_no_servicenow_reference_nor_external_write_channel() -> None:
    offenders = [
        path.name for path in _sources() if "servicenow" in path.read_text(encoding="utf-8").lower()
    ]

    assert offenders == []


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "R-21")
def test_frontend_dependencies_are_limited_to_streamlit_and_httpx() -> None:
    project = tomllib.loads((FRONTEND_DIR / "pyproject.toml").read_text(encoding="utf-8"))

    runtime = {_requirement_name(item) for item in project["project"]["dependencies"]}
    dev = {_requirement_name(item) for item in project["dependency-groups"]["dev"]}

    assert runtime == APPROVED_RUNTIME
    assert dev == APPROVED_DEV
    assert set(project["dependency-groups"]) == {"dev"}


@pytest.mark.unit
@pytest.mark.req("002:FR-038", "R-21")
def test_frontend_source_imports_only_stdlib_or_approved_packages() -> None:
    allowed = APPROVED_RUNTIME | {"incident_ui"}

    offenders = sorted(
        f"{path.name}: {root}"
        for path in _sources()
        for root in _imported_roots(path)
        if root not in sys.stdlib_module_names and root not in allowed
    )

    assert offenders == []


@pytest.mark.unit
@pytest.mark.req("002:FR-015", "FR-038", "FR-039", "FR-041", "FR-049", "R-21")
def test_the_frontend_offers_no_chat_widget_or_free_question_field() -> None:
    chat_calls = sorted(
        f"{path.name}:{node.lineno}"
        for path in _sources()
        for node in ast.walk(_tree(path))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in CHAT_WIDGETS
    )
    text_widget_views = sorted(
        {
            path.name
            for path in _sources()
            for node in ast.walk(_tree(path))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"text_input", "text_area"}
        }
    )
    labelled = sorted(
        f"{path.name}: {word}"
        for path in _sources()
        for word in FORBIDDEN_WORDS
        if word in path.read_text(encoding="utf-8").lower()
    )

    assert chat_calls == []
    assert set(text_widget_views) <= FREE_TEXT_VIEWS
    assert labelled == []
