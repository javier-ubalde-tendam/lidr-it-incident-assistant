import json
from pathlib import Path

import pytest

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.readers.base import resolve_format
from incident_assistant.ingestion.readers.json_reader import JsonBatchReader
from tests.support.builders import build_history_entry, build_resolution, build_ticket, json_batch
from tests.unit.ingestion.helpers import json_request, read_json_tickets, write_json


@pytest.mark.req("FR-002", "FR-014a", "IMP-01")
def test_nested_batch_yields_tickets_with_children_in_order(tmp_path: Path) -> None:
    ticket = build_ticket(
        "INC1",
        history=[build_history_entry("J-1"), build_history_entry("J-2", content="Otro")],
        resolutions=[build_resolution(None, solution="A"), build_resolution("RES-9")],
    )
    batch = read_json_tickets(tmp_path, [ticket, build_ticket("INC2")], source_system="demo")

    assert batch.batch_source_system == "demo"
    assert [record.position for record in batch.tickets] == [1, 2]
    assert all(record.file_role is FileRole.BATCH for record in batch.tickets)
    assert batch.tickets[0].fields["external_id"] == "INC1"
    assert "history" not in batch.tickets[0].fields
    assert [(r.parent_position, r.position) for r in batch.history] == [(1, 1), (1, 2)]
    assert [(r.parent_position, r.position) for r in batch.resolutions] == [(1, 1), (1, 2)]
    assert [r.fields["solution"] for r in batch.resolutions] == ["A", "Reiniciar el servicio."]


@pytest.mark.req("FR-002", "IMP-01")
def test_bom_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "batch.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(json_batch([build_ticket()])).encode("utf-8"))

    batch = JsonBatchReader().read(json_request(path))

    assert len(batch.tickets) == 1


@pytest.mark.req("FR-017b")
@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ("{ no es json", "malformed_json"),
        ([1, 2, 3], "malformed_json"),
        ({"tickets": [{}]}, "unsupported_schema_version"),
        ({"schema_version": "2.0", "tickets": [{}]}, "unsupported_schema_version"),
        ({"schema_version": "1.0"}, "malformed_json"),
        ({"schema_version": "1.0", "tickets": {}}, "malformed_json"),
        ({"schema_version": "1.0", "tickets": []}, "empty_file"),
        ({"schema_version": "1.0", "source_system": 7, "tickets": [{}]}, "malformed_json"),
    ],
)
def test_structural_errors_are_fatal(tmp_path: Path, payload: object, code: str) -> None:
    if isinstance(payload, str):
        path = tmp_path / "batch.json"
        path.write_text(payload, encoding="utf-8")
    else:
        path = write_json(tmp_path, payload)

    with pytest.raises(StructuralError) as error:
        JsonBatchReader().read(json_request(path))

    assert error.value.code == code
    assert error.value.file_role in (FileRole.BATCH, None)


@pytest.mark.req("FR-017b")
def test_empty_and_unreadable_files_are_fatal(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    empty.write_bytes(b"")
    invalid_encoding = tmp_path / "latin1.json"
    invalid_encoding.write_bytes('{"schema_version": "1.0", "x": "ñ"}'.encode("latin-1"))

    with pytest.raises(StructuralError) as empty_error:
        JsonBatchReader().read(json_request(empty))
    with pytest.raises(StructuralError) as encoding_error:
        JsonBatchReader().read(json_request(invalid_encoding))
    with pytest.raises(StructuralError) as missing_error:
        JsonBatchReader().read(json_request(tmp_path / "no-existe.json"))
    with pytest.raises(StructuralError) as directory_error:
        JsonBatchReader().read(json_request(tmp_path))

    assert empty_error.value.code == "empty_file"
    assert encoding_error.value.code == "invalid_encoding"
    assert missing_error.value.code == "file_not_found"
    assert directory_error.value.code == "file_unreadable"


@pytest.mark.req("FR-042")
def test_oversized_file_is_rejected_before_parsing(tmp_path: Path) -> None:
    path = tmp_path / "batch.json"
    path.write_text("{ esto no se parsea " + "x" * 100, encoding="utf-8")

    with pytest.raises(StructuralError) as error:
        JsonBatchReader().read(json_request(path, max_file_bytes=10))

    assert error.value.code == "file_too_large"


@pytest.mark.req("FR-017", "IMP-04")
def test_malformed_elements_become_record_problems_not_fatal_errors(tmp_path: Path) -> None:
    payload = json_batch(
        [
            "no soy un objeto",
            build_ticket("INC2") | {"history": "no soy una lista", "resolutions": [3]},
            build_ticket("INC3", history=[["no soy un objeto"]]),
        ]
    )
    batch = JsonBatchReader().read(json_request(write_json(tmp_path, payload)))

    assert [problem.code for problem in batch.tickets[0].problems] == ["invalid_type"]
    assert [(p.code, p.field) for p in batch.tickets[1].problems] == [("invalid_type", "history")]
    assert [problem.code for problem in batch.resolutions[0].problems] == ["invalid_type"]
    assert [problem.code for problem in batch.history[0].problems] == ["invalid_type"]
    assert batch.resolutions[0].parent_position == 2


@pytest.mark.req("FR-002")
def test_json_with_history_file_is_unsupported(tmp_path: Path) -> None:
    path = write_json(tmp_path, json_batch([build_ticket()]))

    with pytest.raises(StructuralError) as error:
        resolve_format(json_request(path, history_file=tmp_path / "history.csv"))

    assert error.value.code == "unsupported_format"
