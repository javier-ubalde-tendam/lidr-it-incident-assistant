"""CLI `sync_index`: argumentos, resumen y códigos de salida (cli-admin.md §2; T041).

Pruebas unitarias con un `EmbeddingService` simulado (solo en tests unitarios), sin base de datos.
"""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from incident_assistant.cli.sync_index import main
from incident_assistant.embeddings.models import EmbeddingSyncOutcome, IndexFailure

pytestmark = pytest.mark.req("002:FR-036", "KB-04", "IMP-05")


class FakeEmbeddings:
    def __init__(
        self,
        pending: list[int],
        *,
        enabled: bool = True,
        outcome: EmbeddingSyncOutcome | None = None,
        failure: Exception | None = None,
    ) -> None:
        self.pending = pending
        self.enabled = enabled
        self.outcome = outcome
        self.failure = failure
        self.calls: list[tuple[str, Any]] = []

    def count_pending(self) -> int:
        self.calls.append(("count_pending", None))
        if self.failure is not None:
            raise self.failure
        return len(self.pending)

    def sync_pending(self, *, job_id: Any, limit: int | None = None) -> EmbeddingSyncOutcome:
        self.calls.append(("sync_pending", (job_id, limit)))
        if not self.enabled:
            return EmbeddingSyncOutcome(enabled=False)
        assert self.outcome is not None
        indexed = self.outcome.tickets_indexed
        self.pending = self.pending[indexed:]
        return self.outcome


def run(argv: list[str], embeddings: FakeEmbeddings) -> int:
    deps = SimpleNamespace(embedding_service=embeddings)
    return main(argv, deps)  # type: ignore[arg-type]


def summary(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    return dict(json.loads(capsys.readouterr().out))


@pytest.mark.parametrize(
    "argv",
    [[], ["--limit", "5"], ["--pending", "--limit", "0"], ["--pending", "--limit", "x"], ["--all"]],
    ids=["no-mode", "limit-without-pending", "zero-limit", "non-numeric-limit", "unknown"],
)
def test_incorrect_usage_exits_with_2_without_touching_the_index(argv: list[str]) -> None:
    embeddings = FakeEmbeddings([1])

    assert run(argv, embeddings) == 2
    assert embeddings.calls == []


def test_without_pending_tickets_nothing_is_synchronised(
    capsys: pytest.CaptureFixture[str],
) -> None:
    embeddings = FakeEmbeddings([])

    assert run(["--pending"], embeddings) == 0
    assert embeddings.calls == [("count_pending", None)]
    assert summary(capsys) == {
        "tickets_indexed": 0,
        "units_indexed": 0,
        "failures": 0,
        "pending_remaining": 0,
    }


def test_pending_tickets_are_synchronised_with_the_limit_and_without_a_job(
    capsys: pytest.CaptureFixture[str],
) -> None:
    embeddings = FakeEmbeddings(
        [1, 2], outcome=EmbeddingSyncOutcome(tickets_indexed=2, units_indexed=3)
    )

    assert run(["--pending", "--limit", "10"], embeddings) == 0
    assert ("sync_pending", (None, 10)) in embeddings.calls
    assert summary(capsys) == {
        "tickets_indexed": 2,
        "units_indexed": 3,
        "failures": 0,
        "pending_remaining": 0,
    }


def test_remaining_pending_tickets_exit_with_3(capsys: pytest.CaptureFixture[str]) -> None:
    embeddings = FakeEmbeddings(
        [1, 2, 3], outcome=EmbeddingSyncOutcome(tickets_indexed=1, units_indexed=1)
    )

    assert run(["--pending", "--limit", "1"], embeddings) == 3
    assert summary(capsys)["pending_remaining"] == 2


def test_provider_failures_exit_with_3(capsys: pytest.CaptureFixture[str]) -> None:
    failure = IndexFailure("demo:INC1", "description", "embedding_provider_unavailable")
    embeddings = FakeEmbeddings(
        [1],
        outcome=EmbeddingSyncOutcome(
            failures=(failure,), halted_code="embedding_provider_unavailable"
        ),
    )

    assert run(["--pending"], embeddings) == 3
    assert summary(capsys) == {
        "tickets_indexed": 0,
        "units_indexed": 0,
        "failures": 1,
        "pending_remaining": 1,
    }


def test_a_disabled_provider_with_pending_tickets_exits_with_3(
    capsys: pytest.CaptureFixture[str],
) -> None:
    embeddings = FakeEmbeddings([1, 2], enabled=False)

    assert run(["--pending"], embeddings) == 3
    out = capsys.readouterr()
    assert json.loads(out.out)["pending_remaining"] == 2
    assert "EMBEDDING_PROVIDER" in out.err


def test_an_unavailable_database_exits_with_3(capsys: pytest.CaptureFixture[str]) -> None:
    embeddings = FakeEmbeddings([], failure=OperationalError("SELECT 1", {}, Exception("down")))

    assert run(["--pending"], embeddings) == 3
    assert "Base de datos no disponible" in capsys.readouterr().err
