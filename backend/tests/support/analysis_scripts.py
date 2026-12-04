"""Guiones y salidas de modelo reutilizables en las pruebas unitarias de orquestación (T026, T027).

Reúne salidas válidas del Triage y del Investigador y los guiones de `FakeLLMProvider` de los
recorridos más habituales (feliz y variantes). Solo para pruebas unitarias.
"""

from typing import Any

from tests.support.fake_llm_provider import Step, final_output, tool_call

SEARCH = {"query_source": "analyzed_ticket", "query_text": None, "top_k": 5}


def triage_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "summary": "La VPN corporativa no conecta.",
        "category": {"value": "Red", "justification": "Afecta a la conectividad."},
        "priority": {"value": "2 - High", "justification": "Varios usuarios afectados."},
        "team": {
            "value": "Network Support",
            "justification": "Antecedentes asignados a este equipo.",
        },
        "precedent_ticket_ids": [11],
        "uncertainties": [],
        "missing_information": [],
    }
    return output | overrides


def investigator_output(**overrides: Any) -> dict[str, Any]:
    output: dict[str, Any] = {
        "precedents": [
            {"ticket_id": 11, "relevance": "relevant", "relevance_reason": "Mismo síntoma."},
            {"ticket_id": 12, "relevance": "not_relevant", "relevance_reason": "Otro sistema."},
        ],
        "possible_causes": [
            {
                "description": "Caché del cliente VPN dañada.",
                "citations": [{"kind": "ticket", "ticket_id": 11}],
            }
        ],
        "steps": [
            {
                "description": "Reinstalar el cliente VPN.",
                "citations": [
                    {"kind": "resolution", "ticket_id": 11, "resolution_id": 5, "version_no": 1}
                ],
                "quoted_reference": None,
            }
        ],
        "insufficient_evidence_explanation": None,
    }
    return output | overrides


def triage_steps(output: dict[str, Any] | None = None) -> list[Step]:
    return [
        tool_call("search_similar_tickets", SEARCH, call_id="t-search"),
        tool_call("get_catalog", call_id="t-catalog"),
        final_output(output if output is not None else triage_output()),
    ]


def investigator_steps(output: dict[str, Any] | None = None) -> list[Step]:
    return [
        tool_call("search_similar_tickets", SEARCH, call_id="i-search"),
        tool_call("get_ticket_resolutions", {"ticket_id": 11}, call_id="i-res"),
        final_output(output if output is not None else investigator_output()),
    ]


def happy_script() -> list[Step]:
    return [*triage_steps(), *investigator_steps()]
