"""Un cambio de texto regenera solo sus unidades, sin obsoletas ni duplicados (FR-028, FR-030)."""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.bootstrap import (
    AppDependencies,
    build_embedding_service,
    build_ingestion_service,
)
from incident_assistant.embeddings.repository import IndexRepository
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import build_ticket
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import import_json, scalar, write_json_batch
from tests.support.indexing import chunk_ids, chunks, document_status, documents, long_text
from tests.support.write_guard import ALLOWED_WRITE_TABLES, write_set_guard

pytestmark = pytest.mark.req("FR-028", "FR-030", "SC-006", "US3-AS4", "US3-AS5")

DESCRIPTION = "El usuario no puede abrir Outlook tras actualizar Office."
SUMMARY = "Outlook no abre tras la actualizacion."


def resolved(**fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {"description": DESCRIPTION, "summary": SUMMARY}
    return build_ticket("INC-TXT", status="Resolved", **(values | fields))


def test_changed_description_regenerates_only_its_unit(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [resolved()])
    summary_ids = chunk_ids(db_engine, "INC-TXT", "summary")
    description_ids = chunk_ids(db_engine, "INC-TXT", "description")
    calls = len(fake_provider.calls)

    report = import_json(
        indexing_deps, tmp_path, [resolved(description="Descripcion nueva del mismo fallo.")]
    )

    assert report.counts.indexing.units_indexed == 1
    assert report.counts.indexing.tickets_indexed == 1
    assert len(fake_provider.calls) == calls + 1
    assert fake_provider.calls[-1].texts == ("Descripcion nueva del mismo fallo.",)
    assert chunk_ids(db_engine, "INC-TXT", "summary") == summary_ids
    assert not set(chunk_ids(db_engine, "INC-TXT", "description")) & set(description_ids)
    assert document_status(db_engine, "INC-TXT", "description") == "indexed"


def test_changed_summary_regenerates_only_its_unit(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [resolved()])
    description_ids = chunk_ids(db_engine, "INC-TXT", "description")

    import_json(indexing_deps, tmp_path, [resolved(summary="Resumen nuevo.")])

    assert fake_provider.calls[-1].texts == ("Resumen nuevo.",)
    assert chunk_ids(db_engine, "INC-TXT", "description") == description_ids
    contents = {row["content"] for row in chunks(db_engine) if row["unit_type"] == "summary"}
    assert contents == {"Resumen nuevo."}


def test_long_text_is_split_and_its_replacement_leaves_no_obsolete_chunks(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, [resolved(description=long_text(label="A"))])
    first = [row for row in chunks(db_engine) if row["unit_type"] == "description"]
    assert len(first) > 1
    assert [row["chunk_no"] for row in first] == list(range(len(first)))

    import_json(indexing_deps, tmp_path, [resolved(description=long_text(10, label="B"))])

    second = [row for row in chunks(db_engine) if row["unit_type"] == "description"]
    assert second
    assert "B00." in second[0]["content"]
    assert not any("A00." in row["content"] for row in second)
    assert [row["chunk_no"] for row in second] == list(range(len(second)))
    document = next(row for row in documents(db_engine) if row["unit_type"] == "description")
    assert document["chunk_count"] == len(second)
    assert scalar(db_engine, "SELECT count(*) FROM index_chunks") == len(second) + 1


def test_missing_summary_indexes_only_the_description(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, [resolved(summary=None)])

    assert [row["unit_type"] for row in documents(db_engine)] == ["description"]


def test_adding_a_summary_generates_only_the_new_unit(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [resolved(summary=None)])
    description_ids = chunk_ids(db_engine, "INC-TXT", "description")

    import_json(indexing_deps, tmp_path, [resolved(summary=SUMMARY)])

    assert fake_provider.calls[-1].texts == (SUMMARY,)
    assert chunk_ids(db_engine, "INC-TXT", "description") == description_ids
    assert document_status(db_engine, "INC-TXT", "summary") == "indexed"


def test_removing_the_summary_drops_its_chunks_without_calling_the_provider(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [resolved()])
    calls = len(fake_provider.calls)

    import_json(indexing_deps, tmp_path, [resolved(summary=None)])

    assert len(fake_provider.calls) == calls
    assert chunk_ids(db_engine, "INC-TXT", "summary") == []
    assert document_status(db_engine, "INC-TXT", "summary") == "empty"
    assert chunk_ids(db_engine, "INC-TXT", "description")


class ReplaceThenFail(IndexRepository):
    """Escribe los chunks nuevos y falla antes de confirmar: la sustitución debe ser atómica."""

    def replace_unit(self, *args: Any, **kwargs: Any) -> int:
        super().replace_unit(*args, **kwargs)
        raise SQLAlchemyError("fallo tras insertar")


def test_unit_replacement_is_atomic(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, [resolved(description=long_text(label="A"))])
    summary_ids = chunk_ids(db_engine, "INC-TXT", "summary")
    failing = build_ingestion_service(
        indexing_deps.settings,
        indexing_deps.session_factory,
        embeddings=build_embedding_service(
            indexing_deps.settings,
            indexing_deps.session_factory,
            provider=fake_provider,  # type: ignore[arg-type]
            repository=ReplaceThenFail(),
        ),
    )
    path = write_json_batch(tmp_path, [resolved(description=long_text(10, label="B"))])

    report = failing.run(ImportRequest(tickets_file=path))

    assert report.status == "failed"
    assert scalar(db_engine, "SELECT description FROM tickets").startswith("B00.")
    assert chunk_ids(db_engine, "INC-TXT", "description") == []
    assert document_status(db_engine, "INC-TXT", "description") == "pending"
    assert chunk_ids(db_engine, "INC-TXT", "summary") == summary_ids

    recovered = import_json(
        indexing_deps, tmp_path, [resolved(description=long_text(10, label="B"))]
    )

    assert recovered.counts.indexing.tickets_indexed == 1
    assert document_status(db_engine, "INC-TXT", "description") == "indexed"


def test_indexing_only_writes_to_the_authorized_tables(
    indexing_deps: AppDependencies, tmp_path: Path
) -> None:
    with write_set_guard(indexing_deps.engine) as guard:
        import_json(indexing_deps, tmp_path, [resolved()])
        import_json(indexing_deps, tmp_path, [resolved(description="Descripcion nueva.")])
        import_json(
            indexing_deps, tmp_path, [build_ticket("INC-TXT", status="In Progress", summary=None)]
        )

    assert {"index_documents", "index_chunks"} <= guard.written_tables
    assert guard.written_tables <= ALLOWED_WRITE_TABLES
    assert guard.violations == []
