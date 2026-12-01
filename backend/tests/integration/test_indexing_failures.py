"""Un fallo del proveedor nunca pierde tickets y se recupera después (FR-031, FR-020; US3-AS10)."""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import (
    AppDependencies,
    build_embedding_service,
    build_ingestion_service,
)
from incident_assistant.config import ConfigurationError
from incident_assistant.embeddings.providers.lazy import LazyEmbeddingProvider
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.protection.protector import DataProtector, ProtectedText
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json, log_dump, write_json_batch
from tests.support.indexing import REJECTED, UNAVAILABLE, documents, ticket_count

pytestmark = pytest.mark.req("FR-031", "FR-020", "US3-AS10")

DESCRIPTION_MARKER = "DESCRIPCION-PRIVADA-DEL-TICKET"


def batch(*numbers: int) -> list[dict[str, Any]]:
    return [
        build_ticket(
            f"INC-{number}",
            status="Resolved",
            description=f"{DESCRIPTION_MARKER} {number}",
            summary=None,
        )
        for number in numbers
    ]


def statuses(engine: Engine) -> dict[str, str]:
    return {row["external_id"]: row["status"] for row in documents(engine)}


@pytest.fixture
def small_batches(
    make_deps: Callable[..., AppDependencies], fake_provider: FakeEmbeddingProvider
) -> AppDependencies:
    """Dependencias con grupos de 2 unidades por petición: permite fallar a mitad del lote."""
    return make_deps(fake_provider, embedding_batch_size=2)


def test_unavailable_provider_midway_keeps_every_ticket_and_leaves_units_pending(
    small_batches: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake_provider.fail_with(UNAVAILABLE, after_calls=1)

    report = import_json(small_batches, tmp_path, batch(1, 2, 3, 4, 5))

    assert ticket_count(db_engine) == 5
    assert (report.status, report.exit_code) == ("completed_with_errors", 3)
    assert statuses(db_engine) == {
        "INC-1": "indexed",
        "INC-2": "indexed",
        "INC-3": "failed",
        "INC-4": "failed",
        "INC-5": "pending",
    }
    assert len(fake_provider.calls) == 2
    indexing = report.counts.indexing
    assert (indexing.tickets_indexed, indexing.failures, indexing.pending_remaining) == (2, 2, 3)
    failures = [issue for issue in report.issues if issue.entity.value == "indexing"]
    assert [(issue.code, issue.source_key) for issue in failures] == [
        ("embedding_provider_unavailable", "demo:INC-3"),
        ("embedding_provider_unavailable", "demo:INC-4"),
    ]
    assert DESCRIPTION_MARKER not in log_dump(caplog)
    assert DESCRIPTION_MARKER not in report.model_dump_json()


def test_next_import_completes_the_pending_indexing_of_the_same_batch(
    small_batches: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    fake_provider.fail_with(UNAVAILABLE, after_calls=1)
    import_json(small_batches, tmp_path, batch(1, 2, 3, 4, 5))
    fake_provider.clear_failure()

    report = import_json(small_batches, tmp_path, batch(1, 2, 3, 4, 5))

    assert report.counts.tickets.unchanged == 5
    assert report.counts.indexing.tickets_indexed == 3
    assert report.counts.indexing.pending_remaining == 0
    assert (report.status, report.exit_code) == ("completed", 0)
    assert set(statuses(db_engine).values()) == {"indexed"}


def test_import_completes_pending_units_of_tickets_outside_the_batch(
    small_batches: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    fake_provider.fail_with(UNAVAILABLE, after_calls=1)
    import_json(small_batches, tmp_path, batch(1, 2, 3, 4, 5))
    fake_provider.clear_failure()

    report = import_json(small_batches, tmp_path, batch(6))

    assert report.counts.tickets.created == 1
    assert report.counts.indexing.tickets_indexed == 4
    assert report.counts.indexing.pending_remaining == 0
    assert set(statuses(db_engine).values()) == {"indexed"}
    assert set(statuses(db_engine)) == {f"INC-{number}" for number in range(1, 7)}


def test_rejected_requests_are_not_retried_in_the_same_run(
    small_batches: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    fake_provider.fail_with(REJECTED, times=1)

    report = import_json(small_batches, tmp_path, batch(1, 2, 3, 4, 5))

    assert [call.failed for call in fake_provider.calls] == [True, False, False]
    assert statuses(db_engine) == {
        "INC-1": "failed",
        "INC-2": "failed",
        "INC-3": "indexed",
        "INC-4": "indexed",
        "INC-5": "indexed",
    }
    assert (report.status, report.exit_code) == ("completed_with_errors", 3)
    assert {issue.code for issue in report.issues if issue.entity.value == "indexing"} == {
        "embedding_provider_error"
    }
    assert (report.counts.indexing.failures, report.counts.indexing.pending_remaining) == (2, 2)
    assert ticket_count(db_engine) == 5


def test_failed_units_are_retried_by_a_later_run(
    small_batches: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    fake_provider.fail_with(REJECTED, times=1)
    import_json(small_batches, tmp_path, batch(1, 2, 3))

    report = import_json(small_batches, tmp_path, batch(1, 2, 3))

    assert report.counts.indexing.tickets_indexed == 2
    assert set(statuses(db_engine).values()) == {"indexed"}


def test_missing_credentials_keep_the_tickets_and_report_the_configuration_error(
    make_deps: Callable[..., AppDependencies], db_engine: Engine, tmp_path: Path
) -> None:
    def unconfigured() -> None:
        raise ConfigurationError("sin clave")

    provider = LazyEmbeddingProvider(
        model_id="openai:text-embedding-3-small@1536", dimensions=1536, factory=unconfigured
    )
    deps = make_deps(provider)

    report = import_json(deps, tmp_path, batch(1, 2))

    assert ticket_count(db_engine) == 2
    assert statuses(db_engine) == {"INC-1": "pending", "INC-2": "pending"}
    assert (report.status, report.exit_code) == ("completed_with_errors", 3)
    assert [issue.code for issue in report.issues] == ["embedding_provider_not_configured"]
    assert report.counts.indexing.pending_remaining == 2

    skipped = deps.ingestion_service.run(
        ImportRequest(tickets_file=write_json_batch(tmp_path, batch(1, 2)), index=False)
    )

    assert (skipped.status, skipped.exit_code) == ("completed", 0)
    assert deps.embedding_service.count_pending() == 2


class EmptyingProtector(DataProtector):
    def anonymize_for_external(self, text: str) -> ProtectedText:
        return ProtectedText("", ())


def test_text_that_is_empty_after_protection_is_marked_empty_with_a_warning(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    protector = EmptyingProtector()
    service = build_ingestion_service(
        indexing_deps.settings,
        indexing_deps.session_factory,
        protector=protector,
        embeddings=build_embedding_service(
            indexing_deps.settings,
            indexing_deps.session_factory,
            protector=protector,
            provider=fake_provider,  # type: ignore[arg-type]
        ),
    )
    path = write_json_batch(tmp_path, batch(1))

    report = service.run(ImportRequest(tickets_file=path))

    assert statuses(db_engine) == {"INC-1": "empty"}
    assert fake_provider.calls == []
    assert (report.status, report.exit_code) == ("completed", 0)
    warnings = [issue for issue in report.issues if issue.entity.value == "indexing"]
    assert [(w.severity.value, w.code, w.field) for w in warnings] == [
        ("warning", "indexable_text_empty_after_protection", "description")
    ]
    assert report.counts.indexing.pending_remaining == 0
