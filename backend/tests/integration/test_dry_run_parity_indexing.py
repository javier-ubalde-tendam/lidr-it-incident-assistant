"""La predicción `would_index` del dry-run coincide con lo que indexa la importación real (SC-003).

El dry-run predice la indexación sin construir ni llamar al proveedor y sin modificar nada.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json, snapshot, write_json_batch
from tests.support.indexing import UNAVAILABLE

pytestmark = pytest.mark.req("FR-004", "SC-003", "IMP-01")


def dry_then_real(
    deps: AppDependencies, request: ImportRequest
) -> tuple[ImportReport, ImportReport]:
    dry = deps.ingestion_service.run(replace(request, dry_run=True))
    real = deps.ingestion_service.run(replace(request, dry_run=False))
    return dry, real


def incremental(samples_dir: Path) -> ImportRequest:
    directory = samples_dir / "incremental"
    return ImportRequest(
        tickets_file=directory / "tickets.csv",
        history_file=directory / "history.csv",
        resolutions_file=directory / "resolutions.csv",
    )


def test_dry_run_of_the_initial_dataset_predicts_the_eligible_tickets(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    samples_dir: Path,
) -> None:
    request = ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    before = snapshot(db_engine)

    dry = indexing_deps.ingestion_service.run(replace(request, dry_run=True))

    assert dry.counts.indexing.would_index == 7
    assert dry.counts.indexing.tickets_indexed == 0
    assert fake_provider.calls == []
    assert snapshot(db_engine).diff(before) == []

    real = indexing_deps.ingestion_service.run(request)

    assert real.counts.indexing.tickets_indexed == dry.counts.indexing.would_index
    assert real.counts.indexing.would_index == 0


def test_incremental_batch_predicts_new_eligibles_and_changed_descriptions(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider, samples_dir: Path
) -> None:
    indexing_deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    )
    calls = len(fake_provider.calls)

    dry, real = dry_then_real(indexing_deps, incremental(samples_dir))

    assert dry.counts.indexing.would_index == 4
    assert real.counts.indexing.tickets_indexed == 4
    assert len(fake_provider.calls) > calls
    assert dry.counts.eligibility == real.counts.eligibility


def test_unchanged_batch_predicts_no_indexing(
    indexing_deps: AppDependencies, fake_provider: FakeEmbeddingProvider, samples_dir: Path
) -> None:
    request = ImportRequest(tickets_file=samples_dir / "tickets-initial.json")
    indexing_deps.ingestion_service.run(request)
    calls = len(fake_provider.calls)

    dry, real = dry_then_real(indexing_deps, request)

    assert dry.counts.indexing.would_index == real.counts.indexing.tickets_indexed == 0
    assert len(fake_provider.calls) == calls


def test_prediction_includes_pending_units_of_previous_runs(
    make_deps: Any, fake_provider: FakeEmbeddingProvider, tmp_path: Path
) -> None:
    deps = make_deps(fake_provider, embedding_batch_size=2)
    tickets = [build_ticket(f"INC-{n}", status="Resolved", summary=None) for n in range(1, 6)]
    fake_provider.fail_with(UNAVAILABLE, after_calls=1)
    deps.ingestion_service.run(ImportRequest(tickets_file=write_json_batch(tmp_path, tickets)))
    fake_provider.clear_failure()
    new = [build_ticket("INC-NEW", status="Resolved", summary=None)]
    request = ImportRequest(tickets_file=write_json_batch(tmp_path, new))

    dry, real = dry_then_real(deps, request)

    assert dry.counts.indexing.would_index == 4
    assert real.counts.indexing.tickets_indexed == 4
    assert real.counts.indexing.pending_remaining == 0


def test_dry_run_without_a_configured_provider_predicts_nothing(
    deps: AppDependencies, samples_dir: Path
) -> None:
    dry = deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-initial.json", dry_run=True)
    )

    assert dry.counts.indexing.would_index == 0
    assert dry.embedding_model is None


def test_no_index_dry_run_predicts_nothing(indexing_deps: AppDependencies, tmp_path: Path) -> None:
    path = write_json_batch(tmp_path, [build_ticket("INC-1", status="Resolved")])

    dry = indexing_deps.ingestion_service.run(
        ImportRequest(tickets_file=path, dry_run=True, index=False)
    )

    assert dry.counts.indexing.would_index == 0


def test_dry_run_report_counts_match_for_a_changed_description(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, [build_ticket("INC-1", status="Resolved")])
    changed = write_json_batch(
        tmp_path, [build_ticket("INC-1", status="Resolved", description="Texto distinto.")]
    )

    dry, real = dry_then_real(indexing_deps, ImportRequest(tickets_file=changed))

    assert dry.counts.indexing.would_index == real.counts.indexing.tickets_indexed == 1
