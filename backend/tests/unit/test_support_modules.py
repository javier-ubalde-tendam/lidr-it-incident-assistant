import csv
import io
import json
import math

import pytest

from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRETS,
    SOURCE_STATUSES,
    build_history_entry,
    build_resolution,
    build_ticket,
    csv_batch,
    eligibility_cases,
    json_batch,
    tickets_in_every_status,
)
from tests.support.fake_embedding_provider import FakeEmbeddingProvider


class InjectedFailure(Exception):
    pass


@pytest.mark.req("FR-004", "FR-029", "SC-001")
def test_fake_provider_is_deterministic_and_records_calls_and_texts() -> None:
    FakeEmbeddingProvider.reset_instantiations()
    provider = FakeEmbeddingProvider(batch_size=2)

    first = provider.embed_documents(["fallo de Outlook", "impresora sin tóner", "VPN lenta"])
    second = provider.embed_documents(["fallo de Outlook"])
    query = provider.embed_query("fallo de Outlook")

    assert FakeEmbeddingProvider.instantiations == 1
    assert provider.dimensions == 1536
    assert all(len(vector) == 1536 for vector in first.vectors)
    assert first.vectors[0] == second.vectors[0] == query
    assert math.isclose(sum(v * v for v in query), 1.0)
    assert first.vectors[0] != first.vectors[1]
    assert first.requests == 2
    assert provider.batch_sizes == [3, 1]
    assert provider.texts_received == [
        "fallo de Outlook",
        "impresora sin tóner",
        "VPN lenta",
        "fallo de Outlook",
        "fallo de Outlook",
    ]
    assert provider.model_id == "fake:deterministic@1536"


@pytest.mark.req("FR-029")
def test_fake_provider_injects_failures_and_still_records_the_attempt() -> None:
    provider = FakeEmbeddingProvider()
    provider.fail_with(InjectedFailure("proveedor no disponible"), after_calls=1, times=1)

    provider.embed_documents(["uno"])
    with pytest.raises(InjectedFailure):
        provider.embed_documents(["dos"])
    provider.embed_documents(["tres"])

    assert [call.failed for call in provider.calls] == [False, True, False]
    assert provider.texts_received == ["uno", "dos", "tres"]


@pytest.mark.req("FR-024")
def test_builders_cover_every_status_and_confirmed_resolution_case() -> None:
    assert [t["status"] for t in tickets_in_every_status()] == list(SOURCE_STATUSES)

    cases = eligibility_cases()

    assert len(cases) == 2 * len(SOURCE_STATUSES)
    assert {c.normalized_status for c in cases} == set(SOURCE_STATUSES.values())
    assert {c.has_confirmed_resolution for c in cases} == {True, False}
    assert len({c.ticket["external_id"] for c in cases}) == len(cases)


@pytest.mark.req("IMP-01", "FR-002")
def test_csv_and_json_batches_describe_the_same_records() -> None:
    tickets = [
        build_ticket(
            "INC1",
            history=[build_history_entry("J-1", content='Línea 1\nLínea 2, con "comillas"')],
            resolutions=[build_resolution("RES-1"), build_resolution(None, solution="Otra")],
        ),
        build_ticket("INC2", status="New"),
    ]

    batch = json_batch(tickets)
    csv_files = csv_batch(tickets)
    ticket_rows = list(csv.DictReader(io.StringIO(csv_files.tickets)))
    history_rows = list(csv.DictReader(io.StringIO(csv_files.history)))
    resolution_rows = list(csv.DictReader(io.StringIO(csv_files.resolutions)))

    assert json.loads(json.dumps(batch))["schema_version"] == "1.0"
    assert [row["external_id"] for row in ticket_rows] == ["INC1", "INC2"]
    assert {row["source_system"] for row in ticket_rows} == {batch["source_system"]}
    assert [row["content"] for row in history_rows] == ['Línea 1\nLínea 2, con "comillas"']
    assert [row["ticket_external_id"] for row in resolution_rows] == ["INC1", "INC1"]
    assert [row["external_id"] for row in resolution_rows] == ["RES-1", ""]
    assert ticket_rows[1]["summary"] == ""


@pytest.mark.req("FR-019", "FR-019a")
def test_fictitious_sensitive_data_catalogs_are_clearly_fake() -> None:
    assert set(FICTITIOUS_SECRETS) >= {"password", "api_key", "bearer", "jwt", "private_key"}
    assert set(FICTITIOUS_PII) == {"email", "phone", "national_id", "iban", "card"}
    assert FICTITIOUS_PII["email"].endswith(".invalid")
