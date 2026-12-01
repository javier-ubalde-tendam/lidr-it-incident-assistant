"""`RetrievalService`: validación de la petición, consulta protegida y modelo activo.

Cubre `TicketNotFound`, `InvalidSearchRequest`, umbral opcional, solo chunks del modelo activo y la
protección (secretos + PII) del texto antes de llegar al proveedor (FR-033, FR-019a, FR-035; R-15).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.lazy import EmbeddingProviderNotConfigured
from incident_assistant.retrieval.models import InvalidSearchRequest, SearchRequest
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    FICTITIOUS_SECRETS,
    build_ticket,
)
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json
from tests.support.indexing import UNAVAILABLE
from tests.support.retrieval import external_ids, search_text, search_ticket, ticket_id_of

pytestmark = pytest.mark.req("FR-033", "FR-019a", "FR-035")

OUTLOOK = "Outlook se cierra al abrir tras actualizar Office"
PRINTER = "La impresora de planta no imprime en color desde el lunes"
PII_VALUES = tuple(FICTITIOUS_PII.values())
MAX_QUERY_CHARS = 8000


def import_all(deps: AppDependencies, directory: Path, tickets: list[dict[str, Any]]) -> None:
    import_json(deps, directory, tickets)


def queries_received(provider: FakeEmbeddingProvider) -> list[str]:
    return [text for call in provider.calls if call.kind == "query" for text in call.texts]


# --- Peticiones inválidas y tickets inexistentes ---------------------------------------------


@pytest.mark.parametrize(
    "request_",
    [
        SearchRequest(),
        SearchRequest(text=OUTLOOK, ticket_id=1),
        SearchRequest(text="   \n"),
        SearchRequest(text=""),
        SearchRequest(text=OUTLOOK, top_k=0),
        SearchRequest(text=OUTLOOK, top_k=51),
        SearchRequest(text=OUTLOOK, top_k=-3),
        SearchRequest(text=OUTLOOK, min_similarity=-0.01),
        SearchRequest(text=OUTLOOK, min_similarity=1.01),
    ],
    ids=[
        "no_query",
        "both_queries",
        "blank_text",
        "empty_text",
        "top_k_zero",
        "top_k_over_max",
        "top_k_negative",
        "similarity_below_zero",
        "similarity_above_one",
    ],
)
def test_invalid_requests_are_rejected_without_calling_the_provider(
    request_: SearchRequest, indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider
) -> None:
    with pytest.raises(InvalidSearchRequest):
        indexing_deps.retrieval_service.search(request_)

    assert fake_provider.calls == []


def test_unknown_query_ticket_raises_ticket_not_found_without_calling_the_provider(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider
) -> None:
    with pytest.raises(TicketNotFound):
        search_ticket(indexing_deps, 999_999)

    assert fake_provider.calls == []


def test_search_without_a_configured_provider_fails_explicitly(deps: AppDependencies) -> None:
    with pytest.raises(EmbeddingProviderNotConfigured):
        search_text(deps, OUTLOOK)


def test_provider_failures_propagate(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider
) -> None:
    fake_provider.fail_with(UNAVAILABLE)

    with pytest.raises(type(UNAVAILABLE)):
        search_text(indexing_deps, OUTLOOK)


# --- Umbral opcional --------------------------------------------------------------------------


def test_request_threshold_filters_results_and_is_reported(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [
            build_ticket("INC-NEAR", description=OUTLOOK),
            build_ticket("INC-FAR", description=PRINTER),
        ],
    )

    unrestricted = search_text(indexing_deps, OUTLOOK)
    restricted = search_text(indexing_deps, OUTLOOK, min_similarity=0.5)

    assert external_ids(unrestricted) == ["INC-NEAR", "INC-FAR"]
    assert external_ids(restricted) == ["INC-NEAR"]
    assert unrestricted.min_similarity is None and restricted.min_similarity == 0.5


def test_configured_threshold_applies_when_the_request_gives_none(
    make_deps: Callable[..., Any], fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    deps = make_deps(fake_provider, search_min_similarity=0.5)
    import_all(
        deps,
        tmp_path,
        [
            build_ticket("INC-NEAR", description=OUTLOOK),
            build_ticket("INC-FAR", description=PRINTER),
        ],
    )

    response = search_text(deps, OUTLOOK)

    assert external_ids(response) == ["INC-NEAR"]
    assert response.min_similarity == 0.5


def test_configured_top_k_limits_apply(
    make_deps: Callable[..., Any], fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    deps = make_deps(fake_provider, search_default_top_k=2, search_max_top_k=3)
    import_all(
        deps, tmp_path, [build_ticket(f"INC{n}", description=f"{OUTLOOK} {n}") for n in range(6)]
    )

    assert len(search_text(deps, OUTLOOK).results) == 2
    assert len(search_text(deps, OUTLOOK, top_k=3).results) == 3
    with pytest.raises(InvalidSearchRequest):
        search_text(deps, OUTLOOK, top_k=4)


# --- Solo el modelo activo ----------------------------------------------------------------------


def test_only_chunks_of_the_active_embedding_model_are_searched(
    make_deps: Callable[..., Any], tmp_path: Path
) -> None:
    deps_a = make_deps(FakeEmbeddingProvider(name="a"))
    deps_b = make_deps(FakeEmbeddingProvider(name="b"))
    import_all(deps_a, tmp_path, [build_ticket("INC-A", description=OUTLOOK)])

    with_a = search_text(deps_a, OUTLOOK)
    with_b = search_text(deps_b, OUTLOOK)

    assert external_ids(with_a) == ["INC-A"] and with_a.embedding_model == "fake:a@1536"
    assert (with_b.status, with_b.results) == ("no_results", [])
    assert with_b.embedding_model == "fake:b@1536"


# --- Protección del texto de consulta -----------------------------------------------------------


def test_text_query_is_protected_before_reaching_the_provider(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider
) -> None:
    secrets = "\n".join(FICTITIOUS_SECRETS.values())
    text = f"{OUTLOOK}. Contacto {' '.join(PII_VALUES)}\n{secrets}"

    search_text(indexing_deps, text)

    (received,) = queries_received(fake_provider)
    assert OUTLOOK in received
    assert not [v for v in (*PII_VALUES, *FICTITIOUS_SECRET_VALUES) if v in received]
    assert "[EMAIL]" in received and "[SECRET:" in received


def test_ticket_query_uses_protected_summary_and_description_truncated_to_8000(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Any,
    tmp_path: Path,
) -> None:
    padding = "Se reinicia el cliente sin éxito. " * 400
    import_all(
        indexing_deps,
        tmp_path,
        [
            build_ticket(
                "INC-Q",
                status="In Progress",
                summary=f"Resumen {PRINTER} {FICTITIOUS_PII['email']}",
                description=f"{OUTLOOK} {' '.join(PII_VALUES)} {padding}",
                short_description="Titular que no debe enviarse al proveedor",
            )
        ],
    )

    search_ticket(indexing_deps, ticket_id_of(db_engine, "INC-Q"))

    (received,) = queries_received(fake_provider)
    assert len(received) == MAX_QUERY_CHARS
    assert received.startswith(f"Resumen {PRINTER} [EMAIL]")
    assert OUTLOOK in received
    assert "Titular" not in received
    assert not [v for v in PII_VALUES if v in received]


def test_ticket_query_without_summary_uses_only_the_description(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Any,
    tmp_path: Path,
) -> None:
    import_all(indexing_deps, tmp_path, [build_ticket("INC-Q", description=OUTLOOK)])

    search_ticket(indexing_deps, ticket_id_of(db_engine, "INC-Q"))

    assert queries_received(fake_provider) == [OUTLOOK]


def test_query_ticket_need_not_be_eligible(
    indexing_deps: AppDependencies, db_engine: Any, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [
            build_ticket("INC-OPEN", status="In Progress", description=OUTLOOK),
            build_ticket("INC-DONE", description=OUTLOOK),
        ],
    )

    response = search_ticket(indexing_deps, ticket_id_of(db_engine, "INC-OPEN"))

    assert external_ids(response) == ["INC-DONE"]
