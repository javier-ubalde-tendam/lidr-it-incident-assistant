"""Utilidades de los tests de búsqueda y recuperación (bloque F); todo el contenido es ficticio."""

import json
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.kb_query import main
from incident_assistant.retrieval.models import SearchRequest, SearchResponse
from tests.support.importing import scalar


def ticket_id_of(engine: Engine, external_id: str) -> int:
    return int(scalar(engine, "SELECT id FROM tickets WHERE external_id = :e", e=external_id))


def external_ids(response: SearchResponse) -> list[str]:
    """Identificadores de origen (sin sistema) de los resultados, en orden."""
    return [result.source_key.partition(":")[2] for result in response.results]


def search_text(deps: AppDependencies, text: str, **options: Any) -> SearchResponse:
    return deps.retrieval_service.search(SearchRequest(text=text, **options))


def search_ticket(deps: AppDependencies, ticket_id: int, **options: Any) -> SearchResponse:
    return deps.retrieval_service.search(SearchRequest(ticket_id=ticket_id, **options))


def run_json(
    deps: AppDependencies, capsys: pytest.CaptureFixture[str], *argv: str
) -> tuple[int, dict[str, Any]]:
    """Ejecuta `kb_query` con salida JSON y devuelve (código, documento)."""
    capsys.readouterr()
    code = main([*argv, "--output", "json"], deps)
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}
