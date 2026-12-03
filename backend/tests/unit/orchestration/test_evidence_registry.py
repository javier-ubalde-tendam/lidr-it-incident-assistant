"""`EvidenceRegistry`: evidencia recuperada frente a entregada, alcance y caché (T019; R-07).

Solo el contenido que llegó al modelo (tras protección y truncado) puede citarse; lo recuperado y
omitido no es evidencia. El registro es de **un análisis**: no hay estado compartido entre
registros.
"""

import pytest

from incident_assistant.orchestration.evidence_registry import EvidenceRegistry
from incident_assistant.tools.contracts import SimilarTicketData

pytestmark = pytest.mark.req("002:FR-013", "002:FR-015", "002:R-07", "AC-02")

ANALYZED = 100


def precedent(ticket_id: int, **fields: object) -> SimilarTicketData:
    values: dict[str, object] = {
        "ticket_id": ticket_id,
        "source_key": f"demo:INC{ticket_id}",
        "similarity": 0.8,
        "matched_unit_type": "description",
        "excerpt": f"extracto {ticket_id}",
        "historical_category": "Red",
        "historical_priority": None,
        "historical_team": "Network Support",
        "status": "closed",
    }
    return SimilarTicketData.model_validate(values | fields)


def test_the_analyzed_ticket_is_always_in_scope_and_an_unknown_ticket_never() -> None:
    registry = EvidenceRegistry(ANALYZED)

    assert registry.in_scope("triage", ANALYZED)
    assert not registry.in_scope("triage", 11)


def test_a_precedent_is_in_scope_only_for_the_agent_it_was_delivered_to() -> None:
    registry = EvidenceRegistry(ANALYZED)
    registry.record_retrieved("triage", [precedent(11)])
    registry.record_delivered("triage", [precedent(11)])

    assert registry.in_scope("triage", 11)
    assert not registry.in_scope("investigator", 11)
    assert registry.delivered_ticket_ids("triage") == {11}
    assert registry.delivered_ticket_ids("investigator") == frozenset()


def test_retrieved_but_not_delivered_evidence_is_omitted_and_out_of_scope() -> None:
    registry = EvidenceRegistry(ANALYZED)
    registry.record_retrieved("triage", [precedent(11), precedent(12)])
    registry.record_delivered("triage", [precedent(11)])

    assert registry.retrieved_ticket_ids("triage") == {11, 12}
    assert registry.delivered_ticket_ids("triage") == {11}
    assert registry.omitted_ticket_ids("triage") == {12}
    assert not registry.in_scope("triage", 12)


def test_evidence_delivered_by_a_later_call_stops_being_omitted() -> None:
    registry = EvidenceRegistry(ANALYZED)
    registry.record_retrieved("triage", [precedent(11), precedent(12)])
    registry.record_delivered("triage", [precedent(11)])
    registry.record_delivered("triage", [precedent(12)])

    assert registry.omitted_ticket_ids("triage") == frozenset()


def test_the_analyzed_ticket_can_never_be_registered_as_a_precedent() -> None:
    registry = EvidenceRegistry(ANALYZED)

    with pytest.raises(ValueError, match="analizado"):
        registry.record_retrieved("triage", [precedent(ANALYZED)])
    with pytest.raises(ValueError, match="analizado"):
        registry.record_delivered("triage", [precedent(ANALYZED)])


def test_the_delivered_text_is_what_the_agent_received_and_truncation_is_recorded() -> None:
    registry = EvidenceRegistry(ANALYZED)
    delivered = precedent(11, excerpt="texto protegido [TRUNCADO]")
    registry.record_retrieved("triage", [precedent(11, excerpt="texto completo original")])
    registry.record_delivered("triage", [delivered], truncated=[11])

    stored = registry.delivered_precedent("triage", 11)
    assert stored is not None
    assert stored.excerpt == "texto protegido [TRUNCADO]"
    assert registry.delivered_precedent("investigator", 11) is None
    (source,) = registry.precedent_sources()
    assert source.delivered_truncated is True


def test_sources_list_only_delivered_precedents_merging_the_agents_that_received_them() -> None:
    registry = EvidenceRegistry(ANALYZED)
    registry.record_retrieved("triage", [precedent(11), precedent(12)])
    registry.record_delivered("triage", [precedent(11)])
    registry.record_retrieved("investigator", [precedent(11)])
    registry.record_delivered("investigator", [precedent(11)], truncated=[11])

    sources = registry.precedent_sources()

    assert [s.ticket_id for s in sources] == [11]
    assert sources[0].delivered_to == ("investigator", "triage")
    assert sources[0].delivered_truncated is True
    assert (sources[0].historical_team, sources[0].historical_category) == (
        "Network Support",
        "Red",
    )
    assert sources[0].similarity == 0.8


def test_the_search_cache_returns_what_was_stored_for_the_same_key_only() -> None:
    registry = EvidenceRegistry(ANALYZED)
    key = ("analyzed_ticket", ANALYZED, 5)
    stored = [precedent(11)]

    assert registry.get(key) is None
    registry.put(key, stored)

    assert registry.get(key) == stored
    assert registry.get(("analyzed_ticket", ANALYZED, 4)) is None
    assert registry.get(("text", "abc", 5)) is None


def test_the_cache_is_scoped_to_one_analysis_not_global() -> None:
    first, second = EvidenceRegistry(ANALYZED), EvidenceRegistry(ANALYZED)
    key = ("analyzed_ticket", ANALYZED, 5)
    first.put(key, [precedent(11)])

    assert second.get(key) is None


def test_a_cached_result_is_not_evidence_until_it_is_delivered() -> None:
    registry = EvidenceRegistry(ANALYZED)
    registry.put(("analyzed_ticket", ANALYZED, 5), [precedent(11)])

    assert not registry.in_scope("triage", 11)
    assert registry.precedent_sources() == []
