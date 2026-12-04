"""Contratos Pydantic estrictos de las herramientas de lectura (T018; agents-and-tools.md §3, D-12).

Argumentos y resultados rechazan campos adicionales; el resultado del **ticket analizado** no tiene
campos de etiquetas (no se rellenan con `null`: no existen) y el historial no incluye autores.
"""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from incident_assistant.tools.contracts import (
    LABEL_FIELDS,
    TOOL_MATRIX,
    AnalyzedTicketData,
    GetAnalyzedTicketResult,
    GetCatalogArgs,
    GetCatalogResult,
    GetPrecedentTicketResult,
    GetTicketHistoryResult,
    PrecedentTicketData,
    SearchSimilarTicketsResult,
    SimilarTicketData,
    build_tool_specs,
    tool_definitions,
)

pytestmark = pytest.mark.req("002:FR-013", "002:FR-014", "002:FR-020", "002:R-04", "002:D-12")

MAX_TOP_K = 10


@pytest.fixture
def specs() -> dict[str, Any]:
    return build_tool_specs(agent_search_max_top_k=MAX_TOP_K)


def validate(specs: dict[str, Any], name: str, arguments: dict[str, Any]) -> Any:
    return specs[name].arguments.model_validate_json(json.dumps(arguments))


def test_the_agent_matrix_follows_the_approved_authorizations() -> None:
    assert TOOL_MATRIX["triage"] == {
        "get_ticket",
        "get_ticket_history",
        "get_catalog",
        "search_similar_tickets",
    }
    assert TOOL_MATRIX["investigator"] == {
        "get_ticket",
        "get_ticket_history",
        "search_similar_tickets",
        "get_ticket_resolutions",
    }


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("get_ticket", {"ticket_id": 0}),
        ("get_ticket", {"ticket_id": "5"}),
        ("get_ticket", {"ticket_id": 5, "extra": 1}),
        ("get_ticket_history", {"ticket_id": 5, "limit": 0}),
        ("get_ticket_history", {"ticket_id": 5, "limit": 21}),
        ("get_ticket_history", {"ticket_id": 5}),
        ("get_catalog", {"anything": 1}),
        ("search_similar_tickets", {"query_source": "other", "query_text": None, "top_k": 3}),
        ("search_similar_tickets", {"query_source": "text", "query_text": None, "top_k": 3}),
        ("search_similar_tickets", {"query_source": "text", "query_text": "   ", "top_k": 3}),
        ("search_similar_tickets", {"query_source": "text", "query_text": "x" * 1001, "top_k": 3}),
        (
            "search_similar_tickets",
            {"query_source": "analyzed_ticket", "query_text": "texto", "top_k": 3},
        ),
        (
            "search_similar_tickets",
            {"query_source": "analyzed_ticket", "query_text": None, "top_k": 0},
        ),
        (
            "search_similar_tickets",
            {"query_source": "analyzed_ticket", "query_text": None, "top_k": MAX_TOP_K + 1},
        ),
    ],
)
def test_invalid_arguments_are_rejected(
    specs: dict[str, Any], name: str, arguments: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        validate(specs, name, arguments)


def test_valid_arguments_are_accepted_at_the_boundaries(specs: dict[str, Any]) -> None:
    assert validate(specs, "get_ticket", {"ticket_id": 1}).ticket_id == 1
    assert validate(specs, "get_ticket_history", {"ticket_id": 2, "limit": 20}).limit == 20
    assert validate(specs, "get_catalog", {}) == GetCatalogArgs()
    text = validate(
        specs,
        "search_similar_tickets",
        {"query_source": "text", "query_text": "x" * 1000, "top_k": MAX_TOP_K},
    )
    assert text.top_k == MAX_TOP_K
    default_top_k = validate(
        specs,
        "search_similar_tickets",
        {"query_source": "analyzed_ticket", "query_text": None, "top_k": None},
    )
    assert default_top_k.top_k is None


def test_the_top_k_limit_follows_the_configured_agent_maximum() -> None:
    narrow = build_tool_specs(agent_search_max_top_k=2)

    with pytest.raises(ValidationError):
        validate(
            narrow,
            "search_similar_tickets",
            {"query_source": "text", "query_text": "vpn", "top_k": 3},
        )


def test_tool_definitions_expose_a_strict_schema_for_the_allowed_tools_only(
    specs: dict[str, Any],
) -> None:
    definitions = tool_definitions(specs, TOOL_MATRIX["triage"])

    assert [d.name for d in definitions] == [
        "get_catalog",
        "get_ticket",
        "get_ticket_history",
        "search_similar_tickets",
    ]
    for definition in definitions:
        assert definition.description
        assert definition.parameters["additionalProperties"] is False
        assert sorted(definition.parameters["required"]) == sorted(
            definition.parameters["properties"]
        )


def test_the_resolutions_tool_has_a_strict_definition_for_the_investigator(
    specs: dict[str, Any],
) -> None:
    assert "get_ticket_resolutions" in specs
    assert specs["get_ticket_resolutions"].resolution_scoped is True
    names = {d.name: d for d in tool_definitions(specs, TOOL_MATRIX["investigator"])}
    definition = names["get_ticket_resolutions"]
    assert definition.parameters["additionalProperties"] is False
    assert definition.parameters["required"] == ["ticket_id"]
    assert "get_catalog" not in names


def ticket_fields() -> dict[str, Any]:
    return {
        "ticket_id": 7,
        "source_key": "demo:INC7",
        "short_description": "VPN",
        "description": "No conecta",
        "summary": None,
        "status": "closed",
        "opened_at": None,
    }


def test_the_analyzed_ticket_result_has_no_label_fields_at_all() -> None:
    result = GetAnalyzedTicketResult(status="found", ticket=AnalyzedTicketData(**ticket_fields()))

    dumped = result.model_dump(mode="json")
    schema_properties = GetAnalyzedTicketResult.model_json_schema()["$defs"]["AnalyzedTicketData"][
        "properties"
    ]
    assert not LABEL_FIELDS & set(dumped["ticket"])
    assert not LABEL_FIELDS & set(schema_properties)
    with pytest.raises(ValidationError):
        AnalyzedTicketData(**ticket_fields(), category="Red")


def test_a_historical_precedent_keeps_its_labels() -> None:
    precedent = PrecedentTicketData(
        **ticket_fields(),
        category="Red",
        priority="2 - High",
        assignment_group="Network Support",
        resolved_at=None,
    )

    dumped = GetPrecedentTicketResult(status="found", ticket=precedent).model_dump(mode="json")

    assert dumped["ticket"]["category"] == "Red"
    assert dumped["ticket"]["assignment_group"] == "Network Support"


def test_history_entries_omit_the_author() -> None:
    schema = GetTicketHistoryResult.model_json_schema()
    entry_properties = schema["$defs"]["HistoryEntryData"]["properties"]

    assert set(entry_properties) == {"entry_type", "entry_at", "content"}
    with pytest.raises(ValidationError):
        GetTicketHistoryResult.model_validate(
            {
                "status": "found",
                "total": 1,
                "truncated": False,
                "entries": [
                    {"entry_type": "comment", "entry_at": "2026-01-01T00:00:00Z", "content": "x"}
                    | {"author": "persona"}
                ],
            }
        )


def test_search_results_expose_the_historical_assignment_and_forbid_extras() -> None:
    similar = SimilarTicketData(
        ticket_id=3,
        source_key="demo:INC3",
        similarity=0.8123,
        matched_unit_type="description",
        excerpt="texto",
        historical_category="Red",
        historical_priority=None,
        historical_team="Network Support",
        status="closed",
    )

    result = SearchSimilarTicketsResult(status="results", results=[similar])

    assert result.truncated is False
    assert set(result.model_dump()["results"][0]) == {
        "ticket_id",
        "source_key",
        "similarity",
        "matched_unit_type",
        "excerpt",
        "historical_category",
        "historical_priority",
        "historical_team",
        "status",
    }
    with pytest.raises(ValidationError):
        SearchSimilarTicketsResult(status="unavailable", results=[])


def test_the_catalog_result_lists_values_with_their_counts() -> None:
    result = GetCatalogResult.model_validate(
        {
            "categories": [{"value": "Red", "ticket_count": 2}],
            "priorities": [],
            "teams": [],
        }
    )

    assert result.categories[0].ticket_count == 2
