"""Búsqueda con embeddings **reales** (opt-in, `pytest -m provider`; requiere `OPENAI_API_KEY`).

Es la evidencia de RAG real de SC-009a (RA-03 parcial; Constitution IV): los tests con proveedor
falso validan la lógica, no la calidad semántica. Se ejecuta en T141 con autorización explícita;
cada ejecución realiza llamadas reales de pago al proveedor.
"""

import os
from pathlib import Path

import pytest
from openai import OpenAI
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.embeddings.providers.base import (
    EmbeddingProviderRejected,
    EmbeddingProviderUnavailable,
)
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from tests.support.builders import build_ticket
from tests.support.importing import import_json
from tests.support.retrieval import external_ids, search_text, search_ticket, ticket_id_of

pytestmark = [pytest.mark.req("SC-009a", "RA-03", "FR-032", "FR-033")]

DATASET = {
    "INC-OUTLOOK": "Outlook se cierra al abrirse tras la actualización de Office y muestra un "
    "error de complemento incompatible.",
    "INC-PRINTER": "La impresora multifunción de la planta 2 solo imprime en blanco y negro "
    "desde el lunes; el color no funciona.",
    "INC-VPN": "La conexión VPN corporativa se corta a los cinco minutos cuando el usuario "
    "trabaja desde casa.",
    "INC-CAMERA": "Microsoft Teams indica que no hay cámara disponible aunque la cámara web "
    "funciona en otras aplicaciones.",
    "INC-DISK": "El portátil tarda más de diez minutos en arrancar y el disco aparece al 100 % "
    "de uso desde el inicio.",
    "INC-SHARE": "Al acceder a la carpeta compartida de Contabilidad aparece acceso denegado "
    "aunque el usuario pertenece al grupo.",
    "INC-LOCKED": "La cuenta del usuario queda bloqueada en todos los sistemas tras cambiar la "
    "contraseña corporativa.",
    "INC-WIFI": "El Wi-Fi corporativo de la sala de reuniones se cae varias veces durante las "
    "videollamadas.",
}


@pytest.fixture
def indexed(real_deps: AppDependencies, tmp_path: Path) -> AppDependencies:
    report = import_json(
        real_deps,
        tmp_path,
        [build_ticket(key, description=text) for key, text in DATASET.items()],
    )
    assert report.counts.indexing.tickets_indexed == len(DATASET)
    assert report.counts.indexing.failures == 0
    return real_deps


def test_searching_with_the_indexed_text_returns_the_ticket_by_default_every_time(
    indexed: AppDependencies,
) -> None:
    misses = [
        key for key, text in DATASET.items() if key not in external_ids(search_text(indexed, text))
    ]

    assert len(DATASET) > indexed.settings.search_default_top_k
    assert misses == []


def test_searching_by_ticket_excludes_it_and_returns_the_rest_ranked(
    indexed: AppDependencies, db_engine: Engine
) -> None:
    ticket_id = ticket_id_of(db_engine, "INC-OUTLOOK")

    response = search_ticket(indexed, ticket_id, top_k=50)

    assert "INC-OUTLOOK" not in external_ids(response)
    assert len(response.results) == len(DATASET) - 1
    assert response.embedding_model.startswith("openai:")


def test_a_paraphrase_finds_the_matching_ticket_first(indexed: AppDependencies) -> None:
    response = search_text(indexed, "Outlook no abre después de actualizar el paquete Office")

    assert external_ids(response)[0] == "INC-OUTLOOK"


def test_provider_contract_dimensions_batches_and_model_id() -> None:
    provider = OpenAIEmbeddingProvider(
        api_key=os.environ["OPENAI_API_KEY"], batch_size=2, max_retries=1
    )
    texts = list(DATASET.values())[:5]

    batch = provider.embed_documents(texts)
    query = provider.embed_query(texts[0])

    assert (provider.dimensions, provider.model_id) == (
        1536,
        "openai:text-embedding-3-small@1536",
    )
    assert len(batch.vectors) == len(texts) and batch.requests == 3
    assert all(len(vector) == 1536 for vector in (*batch.vectors, query))
    assert (batch.input_tokens or 0) > 0


def test_provider_contract_maps_authentication_errors_to_rejected() -> None:
    provider = OpenAIEmbeddingProvider(api_key="sk-no-valida-0000", max_retries=0)

    with pytest.raises(EmbeddingProviderRejected):
        provider.embed_query("texto")


def test_provider_contract_maps_connection_errors_to_unavailable() -> None:
    client = OpenAI(api_key="sk-no-valida-0000", base_url="http://127.0.0.1:9", max_retries=0)
    provider = OpenAIEmbeddingProvider(api_key="sk-no-valida-0000", client=client)

    with pytest.raises(EmbeddingProviderUnavailable):
        provider.embed_query("texto")
