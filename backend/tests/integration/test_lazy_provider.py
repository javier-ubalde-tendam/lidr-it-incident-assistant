"""El proveedor se construye de forma perezosa: no en dry-run ni con `--no-index` (FR-004)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main
from incident_assistant.embeddings.providers.lazy import LazyEmbeddingProvider
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import write_json_batch

pytestmark = pytest.mark.req("FR-004", "FR-032", "SC-003")

MODEL_ID = "fake:deterministic@1536"


@pytest.fixture
def lazy_deps(make_deps: Callable[..., AppDependencies]) -> AppDependencies:
    FakeEmbeddingProvider.reset_instantiations()
    provider = LazyEmbeddingProvider(
        model_id=MODEL_ID, dimensions=1536, factory=FakeEmbeddingProvider
    )
    return make_deps(provider)


def request_for(directory: Path, **options: Any) -> ImportRequest:
    path = write_json_batch(directory, [build_ticket("INC-1", status="Resolved")])
    return ImportRequest(tickets_file=path, **options)


def test_dry_run_never_instantiates_the_provider(
    lazy_deps: AppDependencies, tmp_path: Path
) -> None:
    report = lazy_deps.ingestion_service.run(request_for(tmp_path, dry_run=True))

    assert report.counts.indexing.would_index == 1
    assert report.embedding_model == MODEL_ID
    assert FakeEmbeddingProvider.instantiations == 0


def test_no_index_never_instantiates_the_provider(
    lazy_deps: AppDependencies, tmp_path: Path
) -> None:
    report = lazy_deps.ingestion_service.run(request_for(tmp_path, index=False))

    assert report.counts.tickets.created == 1
    assert report.counts.indexing.tickets_indexed == 0
    assert lazy_deps.embedding_service.count_pending() == 1
    assert FakeEmbeddingProvider.instantiations == 0


def test_import_with_nothing_to_index_never_instantiates_the_provider(
    lazy_deps: AppDependencies, tmp_path: Path
) -> None:
    path = write_json_batch(tmp_path, [build_ticket("INC-OPEN", status="In Progress")])

    report = lazy_deps.ingestion_service.run(ImportRequest(tickets_file=path))

    assert report.counts.tickets.created == 1
    assert report.counts.indexing.pending_remaining == 0
    assert FakeEmbeddingProvider.instantiations == 0


def test_real_import_instantiates_the_provider_once(
    lazy_deps: AppDependencies, tmp_path: Path
) -> None:
    first = lazy_deps.ingestion_service.run(request_for(tmp_path))
    second = lazy_deps.ingestion_service.run(request_for(tmp_path))

    assert first.counts.indexing.tickets_indexed == 1
    assert second.counts.indexing.tickets_indexed == 0
    assert FakeEmbeddingProvider.instantiations == 1


def test_unchanged_reimport_without_pending_work_does_not_need_the_provider(
    lazy_deps: AppDependencies, tmp_path: Path
) -> None:
    lazy_deps.ingestion_service.run(request_for(tmp_path))
    FakeEmbeddingProvider.reset_instantiations()

    report = lazy_deps.ingestion_service.run(request_for(tmp_path))

    assert report.counts.tickets.unchanged == 1
    assert FakeEmbeddingProvider.instantiations == 0


@pytest.mark.parametrize("option", ["--dry-run", "--no-index"])
def test_cli_options_never_instantiate_the_provider(
    lazy_deps: AppDependencies, tmp_path: Path, option: str, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_json_batch(tmp_path, [build_ticket("INC-1", status="Resolved")])

    code = main(["--file", str(path), option], lazy_deps)

    assert code == 0
    assert "Indexación" in capsys.readouterr().out
    assert FakeEmbeddingProvider.instantiations == 0
