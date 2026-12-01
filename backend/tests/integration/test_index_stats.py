"""`kb_query index-stats`: inspección del índice sin texto (SC-005, SC-006; FR-020)."""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.kb_query import main
from incident_assistant.ingestion.service import ImportRequest
from tests.support.importing import rows
from tests.support.indexing import stats_json

pytestmark = pytest.mark.req("SC-005", "SC-006", "FR-020")

ELIGIBLE = {
    "INC0000917",
    "INC0000920",
    "INC0000931",
    "INC0001042",
    "INC0001043",
    "INC0001044",
    "INC0001055",
}


@pytest.fixture
def reference_dataset(indexing_deps: AppDependencies, samples_dir: Path) -> AppDependencies:
    report = indexing_deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    )
    assert report.counts.indexing.tickets_indexed == len(ELIGIBLE)
    return indexing_deps


def expected_units(engine: Engine) -> dict[str, int]:
    """Unidades esperadas: una por ticket elegible con descripción y otra si tiene resumen."""
    eligible = rows(
        engine,
        "SELECT external_id, summary IS NOT NULL AND btrim(summary) <> '' AS has_summary "
        "FROM tickets WHERE is_search_eligible",
    )
    assert {row["external_id"] for row in eligible} == ELIGIBLE
    return {
        "description": len(eligible),
        "summary": sum(1 for row in eligible if row["has_summary"]),
    }


def test_counts_after_the_reference_dataset(
    reference_dataset: AppDependencies, db_engine: Engine, capsys: Any
) -> None:
    stats = stats_json(reference_dataset, capsys)

    units = expected_units(db_engine)
    assert stats["units_by_status"] == {
        "pending": 0,
        "indexed": sum(units.values()),
        "failed": 0,
        "empty": 0,
    }
    assert stats["chunks_by_unit_type"] == {
        "description": units["description"],
        "summary": units["summary"],
    }
    assert stats["chunks_by_eligibility"] == {"eligible": sum(units.values()), "not_eligible": 0}
    assert stats["chunks_by_embedding_model"] == {"fake:deterministic@1536": sum(units.values())}
    assert stats["never_eligible_tickets_with_chunks"] == 0


def test_reopened_ticket_chunks_count_as_not_eligible(
    reference_dataset: AppDependencies, samples_dir: Path, capsys: Any
) -> None:
    incremental = samples_dir / "incremental"
    reference_dataset.ingestion_service.run(
        ImportRequest(
            tickets_file=incremental / "tickets.csv",
            history_file=incremental / "history.csv",
            resolutions_file=incremental / "resolutions.csv",
        )
    )

    stats = stats_json(reference_dataset, capsys)

    assert stats["chunks_by_eligibility"]["not_eligible"] > 0
    assert stats["never_eligible_tickets_with_chunks"] == 0
    assert set(stats["chunks_by_unit_type"]) == {"description", "summary"}


def test_empty_index_reports_zeros(indexing_deps: AppDependencies, capsys: Any) -> None:
    stats = stats_json(indexing_deps, capsys)

    assert stats["chunks_by_unit_type"] == {"description": 0, "summary": 0}
    assert stats["chunks_by_embedding_model"] == {}
    assert stats["never_eligible_tickets_with_chunks"] == 0


def test_output_never_contains_ticket_text(reference_dataset: AppDependencies, capsys: Any) -> None:
    texts = [
        row["description"]
        for row in rows(reference_dataset.engine, "SELECT description FROM tickets")
    ]
    capsys.readouterr()

    for output in ("text", "json"):
        assert main(["index-stats", "--output", output], reference_dataset) == 0
        printed = capsys.readouterr().out
        assert printed
        assert not any(text[:30] in printed for text in texts)
    json.loads(printed)


def test_usage_error_has_exit_code_2(indexing_deps: AppDependencies) -> None:
    assert main(["index-stats", "--output", "xml"], indexing_deps) == 2
    assert main([], indexing_deps) == 2
