"""`RetrievalService.search` sobre PostgreSQL + pgvector reales y proveedor determinista.

Ranking, límites, deduplicación por ticket, exclusión del ticket de consulta y elegibilidad
(FR-033, FR-034, FR-035, FR-037, FR-024; SC-005, SC-009b). El proveedor falso valida la lógica,
no es evidencia de RAG real (Constitution IV).
"""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from tests.support.builders import build_ticket
from tests.support.importing import import_json
from tests.support.indexing import chunks, confirm_resolution, long_text
from tests.support.retrieval import external_ids, search_text, search_ticket, ticket_id_of

pytestmark = pytest.mark.req("FR-033", "FR-034", "FR-035", "FR-037", "FR-024")

OUTLOOK = "Outlook se cierra al abrir tras actualizar Office"
PRINTER = "La impresora de planta no imprime en color desde el lunes"


def ticket(external_id: str, description: str, status: str = "Resolved", **fields: Any) -> Any:
    return build_ticket(external_id, status=status, description=description, **fields)


def import_all(deps: AppDependencies, directory: Path, tickets: list[dict[str, Any]]) -> None:
    report = import_json(deps, directory, tickets)
    assert report.counts.indexing.failures == 0


def test_at_most_top_k_results_with_default_five(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [ticket(f"INC{n:03d}", f"{OUTLOOK} variante {n}") for n in range(1, 9)],
    )

    default = search_text(indexing_deps, OUTLOOK)
    three = search_text(indexing_deps, OUTLOOK, top_k=3)
    everything = search_text(indexing_deps, OUTLOOK, top_k=50)

    assert (len(default.results), len(three.results), len(everything.results)) == (5, 3, 8)
    assert default.status == "results"
    assert default.top_k == 5 and three.top_k == 3


def test_results_ordered_by_similarity_descending_with_ticket_id_tiebreak(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [
            ticket("INC-B", OUTLOOK),
            ticket("INC-A", OUTLOOK),
            ticket("INC-FAR", PRINTER),
            ticket("INC-NEAR", f"{OUTLOOK} con error de compatibilidad"),
        ],
    )

    response = search_text(indexing_deps, OUTLOOK)

    similarities = [result.similarity for result in response.results]
    assert similarities == sorted(similarities, reverse=True)
    assert external_ids(response)[:3] == ["INC-B", "INC-A", "INC-NEAR"]
    assert response.results[0].similarity == response.results[1].similarity == 1.0
    assert ticket_id_of(db_engine, "INC-B") < ticket_id_of(db_engine, "INC-A")
    assert response.results[-1].similarity < response.results[2].similarity


def test_similarity_is_one_minus_cosine_distance_rounded_to_four_decimals(
    indexing_deps: AppDependencies, fake_provider: Any, tmp_path: Path
) -> None:
    description = f"{OUTLOOK} con error de compatibilidad"
    import_all(indexing_deps, tmp_path, [ticket("INC-1", description)])
    query, document = (fake_provider.embed_query(text) for text in (OUTLOOK, description))
    expected = sum(a * b for a, b in zip(query, document, strict=True))

    result = search_text(indexing_deps, OUTLOOK).results[0]

    assert result.similarity == round(result.similarity, 4)
    assert result.similarity == pytest.approx(expected, abs=1e-4)
    assert 0 < result.similarity < 1


def test_one_result_per_ticket_using_its_best_chunk(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [
            ticket("INC-MULTI", long_text(30), summary=OUTLOOK),
            ticket("INC-OTHER", long_text(30, label="Z")),
        ],
    )

    response = search_text(indexing_deps, OUTLOOK, top_k=50)

    assert external_ids(response).count("INC-MULTI") == 1
    assert sorted(external_ids(response)) == ["INC-MULTI", "INC-OTHER"]
    best = response.results[0]
    assert (best.source_key, best.matched_unit_type, best.similarity) == (
        "demo:INC-MULTI",
        "summary",
        1.0,
    )


def test_excerpt_comes_from_the_matched_chunk_and_is_bounded(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_all(indexing_deps, tmp_path, [ticket("INC-LONG", long_text(30))])

    result = search_text(indexing_deps, "cliente de correo se cierra adjuntos").results[0]

    stored = next(
        row["content"]
        for row in chunks(db_engine)
        if (row["unit_type"], row["chunk_no"]) == (result.matched_unit_type, result.chunk_no)
    )
    limit = indexing_deps.settings.search_excerpt_chars
    assert result.excerpt == stored[:limit]
    assert 0 < len(result.excerpt) <= limit < len(stored)


def test_search_by_ticket_never_returns_the_query_ticket(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [ticket("INC-Q", OUTLOOK), ticket("INC-TWIN", OUTLOOK), ticket("INC-FAR", PRINTER)],
    )

    response = search_ticket(indexing_deps, ticket_id_of(db_engine, "INC-Q"), top_k=50)

    assert external_ids(response) == ["INC-TWIN", "INC-FAR"]
    assert response.query_ticket_id == ticket_id_of(db_engine, "INC-Q")


def test_ineligible_tickets_are_not_returned_and_empty_index_reports_no_results(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    assert search_text(indexing_deps, OUTLOOK).status == "no_results"
    import_all(
        indexing_deps,
        tmp_path,
        [
            ticket("INC-OK", OUTLOOK),
            ticket("INC-OPEN", OUTLOOK, status="In Progress"),
            ticket("INC-NEW", OUTLOOK, status="New"),
            ticket("INC-CANCELED", OUTLOOK, status="Canceled"),
            ticket("INC-REOPENED", OUTLOOK),
        ],
    )
    import_all(indexing_deps, tmp_path, [ticket("INC-REOPENED", OUTLOOK, status="In Progress")])

    response = search_text(indexing_deps, OUTLOOK, top_k=50)

    assert external_ids(response) == ["INC-OK"]


def test_open_reopened_and_canceled_tickets_with_confirmed_resolution_are_retrievable(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [
            ticket("INC-OK", OUTLOOK),
            ticket("INC-OPEN", OUTLOOK, status="In Progress"),
            ticket("INC-CANCELED", OUTLOOK, status="Canceled"),
            ticket("INC-REOPENED", OUTLOOK),
            ticket("INC-PLAIN", OUTLOOK, status="In Progress"),
        ],
    )
    import_all(indexing_deps, tmp_path, [ticket("INC-REOPENED", OUTLOOK, status="In Progress")])
    for key in ("INC-OPEN", "INC-CANCELED", "INC-REOPENED"):
        indexing_deps.ingestion_service.refresh_ticket(confirm_resolution(indexing_deps, key))

    response = search_text(indexing_deps, OUTLOOK, top_k=50)

    assert sorted(external_ids(response)) == [
        "INC-CANCELED",
        "INC-OK",
        "INC-OPEN",
        "INC-REOPENED",
    ]


def test_no_results_when_nothing_reaches_the_threshold(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_all(indexing_deps, tmp_path, [ticket("INC-FAR", PRINTER)])

    response = search_text(indexing_deps, OUTLOOK, min_similarity=0.9)

    assert (response.status, response.results) == ("no_results", [])
    assert response.min_similarity == 0.9


def test_search_is_deterministic(indexing_deps: AppDependencies, tmp_path: Path) -> None:
    import_all(
        indexing_deps,
        tmp_path,
        [ticket(f"INC{n:02d}", f"{OUTLOOK} {n % 3}") for n in range(12)],
    )

    first = search_text(indexing_deps, OUTLOOK, top_k=10)

    assert [search_text(indexing_deps, OUTLOOK, top_k=10) for _ in range(3)] == [first] * 3
