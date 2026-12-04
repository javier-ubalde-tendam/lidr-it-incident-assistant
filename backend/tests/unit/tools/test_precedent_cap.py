"""Límite acumulado de antecedentes distintos entregados al Investigador (R-08; contrato §5).

El tope (10) es **por etapa**, no por llamada: búsquedas sucesivas con resultados distintos,
repetidos o recuperados de la caché del análisis. Los antecedentes ya entregados no gastan cupo; los
omitidos quedan recuperados pero no entregados (no citables, fuera de alcance) y el resultado sigue
siendo `results` con `truncated`, nunca `no_results`. El Triage no tiene este límite y el
aislamiento por agente se mantiene.
"""

import json

import pytest

from incident_assistant.tools.executor import ToolResultEnvelope
from tests.support.fake_tool_services import similar
from tests.support.tool_harness import Harness

pytestmark = pytest.mark.req("002:FR-013", "002:FR-024", "002:R-07", "002:R-08", "AC-02")


@pytest.fixture
def harness() -> Harness:
    return Harness()


def search(
    harness: Harness, query: str, ids: list[int], *, agent: str = "investigator"
) -> ToolResultEnvelope:
    harness.retrieval.results = [similar(n) for n in ids]
    return harness.call(
        "search_similar_tickets",
        {"query_source": "text", "query_text": query, "top_k": 10},
        agent=agent,
    )


def ids_of(envelope: ToolResultEnvelope) -> list[int]:
    return [r["ticket_id"] for r in json.loads(envelope.payload_json)["results"]]


def delivered(harness: Harness, agent: str = "investigator") -> set[int]:
    return set(harness.registry.delivered_ticket_ids(agent))


def fill(harness: Harness) -> None:
    """Deja entregados 10 antecedentes (1–6 y 7–10) y recuperados sin entregar el 11 y el 12."""
    search(harness, "a", [1, 2, 3, 4, 5, 6])
    search(harness, "b", [7, 8, 9, 10, 11, 12])


def test_successive_searches_with_distinct_results_stop_at_ten_for_the_whole_stage(
    harness: Harness,
) -> None:
    first = search(harness, "a", [1, 2, 3, 4, 5, 6])
    second = search(harness, "b", [7, 8, 9, 10, 11, 12])

    assert ids_of(first) == [1, 2, 3, 4, 5, 6]
    assert json.loads(first.payload_json)["truncated"] is False
    assert ids_of(second) == [7, 8, 9, 10]
    assert json.loads(second.payload_json)["truncated"] is True
    assert delivered(harness) == set(range(1, 11))
    assert harness.registry.omitted_ticket_ids("investigator") == {11, 12}


def test_the_omitted_precedents_are_not_citable_nor_in_scope_nor_sources(harness: Harness) -> None:
    fill(harness)

    assert harness.call("get_ticket", {"ticket_id": 11}, agent="investigator").outcome == (
        "rejected_out_of_scope"
    )
    assert harness.call("get_ticket", {"ticket_id": 10}, agent="investigator").outcome == "executed"
    assert not harness.registry.in_precedent_scope("investigator", 12)
    assert {s.ticket_id for s in harness.registry.precedent_sources()} == set(range(1, 11))


def test_a_repeated_search_recovered_from_the_cache_spends_no_quota(harness: Harness) -> None:
    fill(harness)

    again = search(harness, "b", [7, 8, 9, 10, 11, 12])

    assert harness.audit.traces[-1].cache_hit is True
    assert ids_of(again) == [7, 8, 9, 10]
    assert delivered(harness) == set(range(1, 11))


def test_already_delivered_precedents_in_a_new_search_pass_and_new_ones_are_omitted(
    harness: Harness,
) -> None:
    fill(harness)

    mixed = search(harness, "c", [1, 2, 3, 20, 21])

    assert ids_of(mixed) == [1, 2, 3]
    assert delivered(harness) == set(range(1, 11))
    assert {20, 21} <= harness.registry.omitted_ticket_ids("investigator")


def test_a_search_whose_results_are_all_omitted_is_results_not_no_results(
    harness: Harness,
) -> None:
    fill(harness)

    none_new = search(harness, "d", [30, 31])

    body = json.loads(none_new.payload_json)
    assert (body["status"], body["results"], body["truncated"]) == ("results", [], True)
    trace = harness.audit.traces[-1]
    assert (trace.outcome, trace.result_status, trace.result_count) == ("executed", "results", 0)
    assert delivered(harness) == set(range(1, 11))


def test_the_quota_is_filled_progressively_by_distinct_ids_only(harness: Harness) -> None:
    search(harness, "a", [1, 2, 3])
    search(harness, "b", [1, 2, 3, 4])
    search(harness, "c", [4, 5, 6, 7, 8, 9, 10, 11])

    assert delivered(harness) == set(range(1, 11))
    assert harness.registry.omitted_ticket_ids("investigator") == {11}


def test_the_triage_has_no_cap_and_does_not_consume_the_investigators_quota(
    harness: Harness,
) -> None:
    search(harness, "a", list(range(1, 11)), agent="triage")
    search(harness, "b", list(range(11, 21)), agent="triage")

    first = search(harness, "c", list(range(21, 31)), agent="investigator")

    assert len(delivered(harness, "triage")) == 20
    assert ids_of(first) == list(range(21, 31))
    assert delivered(harness, "investigator") == set(range(21, 31))
