"""El índice y el proveedor solo reciben texto protegido (FR-019a, FR-020; SC-008; US5-AS4).

Los datos personales permanecen en el texto original local; los secretos nunca se almacenan.
"""

import logging
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    FICTITIOUS_SECRETS,
    build_ticket,
    ticket_with_sensitive_data,
)
from tests.support.fake_embedding_provider import FakeEmbeddingProvider
from tests.support.importing import (
    found_in,
    import_json,
    log_dump,
    rows,
    tables_containing,
)
from tests.support.indexing import chunks

pytestmark = pytest.mark.req("FR-019a", "FR-020", "SC-008", "US5-AS4")

PII_VALUES = tuple(FICTITIOUS_PII.values())
PII_PIECES = (
    "ana.prueba@example.invalid",
    "600 000 000",
    "12345678Z",
    "2100 0418 4502",
    "4111 1111",
)
MIXED_PII = ("ana.prueba@example.invalid", "600 000 000")


def sensitive_batch() -> list[dict[str, Any]]:
    summary = f"Resumen con {FICTITIOUS_PII['email']} y {FICTITIOUS_SECRETS['api_key']}"
    return [
        ticket_with_sensitive_data("INC-SENS-1") | {"summary": summary},
        build_ticket(
            "INC-SENS-2", status="Closed", description=f"Llamar al {FICTITIOUS_PII['phone']}"
        ),
    ]


def test_provider_and_index_never_receive_personal_data_or_secrets(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    import_json(indexing_deps, tmp_path, sensitive_batch())

    sent = fake_provider.texts_received
    stored = [row["content"] for row in chunks(db_engine)]
    assert sent and stored
    for texts in (sent, stored):
        assert found_in(texts, FICTITIOUS_SECRET_VALUES) == []
        assert found_in(texts, PII_PIECES) == []
    assert sorted(sent) == sorted(stored)


def test_markers_replace_the_sensitive_values_in_the_indexed_text(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, sensitive_batch())

    description = next(
        row["content"]
        for row in chunks(db_engine)
        if row["external_id"] == "INC-SENS-1" and row["unit_type"] == "description"
    )
    for marker in ("[EMAIL]", "[PHONE]", "[NATIONAL_ID]", "[IBAN]", "[CARD]", "[SECRET:"):
        assert marker in description


def test_personal_data_stays_in_the_local_text_and_secrets_are_never_stored(
    indexing_deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(indexing_deps, tmp_path, sensitive_batch())

    local = [row["description"] for row in rows(db_engine, "SELECT description FROM tickets")]
    assert found_in(local, PII_PIECES[:2]) != []
    description = next(text for text in local if "nóminas" in text or "no accede" in text)
    assert all(value in description for value in ("ana.prueba@example.invalid", "12345678Z"))
    assert tables_containing(db_engine, FICTITIOUS_SECRET_VALUES) == []
    assert set(tables_containing(db_engine, PII_PIECES)) <= {"tickets"}


def test_reports_and_logs_do_not_expose_values(
    indexing_deps: AppDependencies, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    report = import_json(indexing_deps, tmp_path, sensitive_batch())

    exposed = report.model_dump_json() + log_dump(caplog)
    assert found_in([exposed], FICTITIOUS_SECRET_VALUES + PII_PIECES) == []


def test_mixed_sample_with_secrets_and_personal_data_is_indexed_protected(
    indexing_deps: AppDependencies,
    fake_provider: FakeEmbeddingProvider,
    db_engine: Engine,
    samples_dir: Path,
) -> None:
    report = indexing_deps.ingestion_service.run(
        ImportRequest(tickets_file=samples_dir / "tickets-mixed-invalid.csv", source_system="demo")
    )

    assert report.counts.indexing.tickets_indexed == 3
    stored = [row["content"] for row in chunks(db_engine)]
    for texts in (fake_provider.texts_received, stored):
        assert found_in(texts, FICTITIOUS_SECRET_VALUES) == []
        assert found_in(texts, MIXED_PII) == []
