from pathlib import Path

import pytest

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.readers.base import ReadRequest
from incident_assistant.ingestion.readers.csv_reader import CsvBatchReader
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.unit.ingestion.helpers import MAX_FILE_BYTES, read_csv_tickets

TICKET_HEADER = "external_id,short_description,description,status\n"


def request(tickets: Path | None, **overrides: object) -> ReadRequest:
    values: dict[str, object] = {
        "tickets_file": tickets,
        "history_file": None,
        "resolutions_file": None,
        "max_file_bytes": MAX_FILE_BYTES,
    }
    return ReadRequest(**(values | overrides))  # type: ignore[arg-type]


def write(path: Path, content: str | bytes, encoding: str = "utf-8") -> Path:
    if isinstance(content, str):
        path.write_text(content, encoding=encoding, newline="")
    else:
        path.write_bytes(content)
    return path


@pytest.mark.req("FR-002", "FR-002a", "IMP-01")
def test_three_linked_files_are_read_with_row_positions(tmp_path: Path) -> None:
    tickets = [
        build_ticket(
            "INC1",
            history=[build_history_entry("J-1")],
            resolutions=[build_resolution("RES-1"), build_resolution(None, solution="B")],
        ),
        build_ticket(
            "INC2", history=[build_history_entry(None, content="Línea 1\nLínea 2, con coma")]
        ),
    ]

    batch = read_csv_tickets(tmp_path, tickets, source_system="demo")

    assert [(r.file_role, r.position) for r in batch.tickets] == [
        (FileRole.TICKETS, 1),
        (FileRole.TICKETS, 2),
    ]
    assert batch.tickets[0].fields["source_system"] == "demo"
    assert batch.tickets[0].fields["external_id"] == "INC1"
    assert [(r.file_role, r.position) for r in batch.history] == [
        (FileRole.HISTORY, 1),
        (FileRole.HISTORY, 2),
    ]
    assert batch.history[0].fields["ticket_external_id"] == "INC1"
    assert batch.history[1].fields["content"] == "Línea 1\nLínea 2, con coma"
    assert [r.fields["solution"] for r in batch.resolutions] == ["Reiniciar el servicio.", "B"]
    assert batch.batch_source_system is None
    assert all(record.parent_position is None for record in batch.tickets + batch.history)


@pytest.mark.req("FR-002", "IMP-01")
def test_bom_delimiter_and_encoding_options(tmp_path: Path) -> None:
    content = (
        "external_id;short_description;description;status\nINC1;Título;Descripción ñ;Resuelto\n"
    )
    default_bom = write(tmp_path / "bom.csv", b"\xef\xbb\xbf" + content.encode("utf-8"))
    cp1252 = write(tmp_path / "cp1252.csv", content.encode("cp1252"))

    with_bom = CsvBatchReader().read(request(default_bom, delimiter=";"))
    excel = CsvBatchReader().read(request(cp1252, delimiter=";", encoding="cp1252"))

    assert with_bom.tickets[0].fields["external_id"] == "INC1"
    assert excel.tickets[0].fields["description"] == "Descripción ñ"

    with pytest.raises(StructuralError) as error:
        CsvBatchReader().read(request(cp1252, delimiter=";"))
    assert error.value.code == "invalid_encoding"
    assert error.value.file_role is FileRole.TICKETS


@pytest.mark.req("FR-002a", "FR-017b")
@pytest.mark.parametrize(
    ("header", "missing"),
    [
        ("external_id,short_description,status\n", "description"),
        ("short_description,description,status\n", "external_id"),
        ("description\n", "external_id,short_description,status"),
    ],
)
def test_missing_required_columns_are_fatal(tmp_path: Path, header: str, missing: str) -> None:
    path = write(tmp_path / "tickets.csv", header + "a,b,c\n")

    with pytest.raises(StructuralError) as error:
        CsvBatchReader().read(request(path))

    assert error.value.code == "missing_required_columns"
    assert error.value.file_role is FileRole.TICKETS
    assert error.value.field == missing


@pytest.mark.req("FR-002a", "FR-017b")
def test_missing_required_columns_in_history_and_resolutions(tmp_path: Path) -> None:
    tickets = write(tmp_path / "tickets.csv", TICKET_HEADER + "INC1,t,d,Resolved\n")
    history = write(tmp_path / "history.csv", "ticket_external_id,content\nINC1,x\n")
    resolutions = write(tmp_path / "resolutions.csv", "external_id,solution\nR1,x\n")

    with pytest.raises(StructuralError) as history_error:
        CsvBatchReader().read(request(tickets, history_file=history))
    with pytest.raises(StructuralError) as resolution_error:
        CsvBatchReader().read(request(tickets, resolutions_file=resolutions))

    assert (history_error.value.code, history_error.value.file_role, history_error.value.field) == (
        "missing_required_columns",
        FileRole.HISTORY,
        "entry_at",
    )
    assert resolution_error.value.file_role is FileRole.RESOLUTIONS
    assert resolution_error.value.field == "ticket_external_id"


@pytest.mark.req("FR-002b", "FR-017b")
def test_history_and_resolutions_only_batch_is_valid(tmp_path: Path) -> None:
    history = write(
        tmp_path / "history.csv",
        "ticket_external_id,entry_at,content\nINC1,2025-03-01T08:20:00Z,Nota\n",
    )
    resolutions = write(
        tmp_path / "resolutions.csv", "ticket_external_id,solution\nINC1,Reiniciar\n"
    )

    batch = CsvBatchReader().read(request(None, history_file=history, resolutions_file=resolutions))

    assert batch.tickets == ()
    assert len(batch.history) == 1
    assert len(batch.resolutions) == 1


@pytest.mark.req("FR-021")
def test_formulas_are_kept_as_literal_text(tmp_path: Path) -> None:
    path = write(
        tmp_path / "tickets.csv",
        TICKET_HEADER + 'INC1,=CMD("calc"),"@SUM(A1:A2) ; rm -rf /",Resolved\n',
    )

    batch = CsvBatchReader().read(request(path))

    assert batch.tickets[0].fields["short_description"] == '=CMD("calc")'
    assert batch.tickets[0].fields["description"] == "@SUM(A1:A2) ; rm -rf /"


@pytest.mark.req("FR-017b")
def test_empty_and_header_only_files_are_fatal(tmp_path: Path) -> None:
    empty = write(tmp_path / "empty.csv", b"")
    header_only = write(tmp_path / "header.csv", TICKET_HEADER)

    for path in (empty, header_only):
        with pytest.raises(StructuralError) as error:
            CsvBatchReader().read(request(path))
        assert error.value.code == "empty_file"


@pytest.mark.req("FR-017b")
@pytest.mark.parametrize(
    "content",
    [
        TICKET_HEADER + "INC1,t,d,Resolved,fila,con,celdas,de,más\n",
        "external_id,external_id,short_description,description,status\nA,B,c,d,e\n",
        TICKET_HEADER + 'INC1,"comillas sin cerrar,d,Resolved\n',
    ],
)
def test_malformed_csv_is_fatal(tmp_path: Path, content: str) -> None:
    path = write(tmp_path / "tickets.csv", content)

    with pytest.raises(StructuralError) as error:
        CsvBatchReader().read(request(path))

    assert error.value.code == "malformed_csv"


@pytest.mark.req("FR-017b", "FR-042")
def test_missing_directory_and_oversized_files(tmp_path: Path) -> None:
    path = write(tmp_path / "tickets.csv", TICKET_HEADER + "INC1,t,d,Resolved\n")

    with pytest.raises(StructuralError) as missing:
        CsvBatchReader().read(request(tmp_path / "no-existe.csv"))
    with pytest.raises(StructuralError) as oversized:
        CsvBatchReader().read(request(path, max_file_bytes=5))

    assert missing.value.code == "file_not_found"
    assert (oversized.value.code, oversized.value.file_role) == (
        "file_too_large",
        FileRole.TICKETS,
    )


@pytest.mark.req("FR-016")
def test_short_rows_leave_missing_cells_empty_and_blank_lines_are_skipped(tmp_path: Path) -> None:
    path = write(tmp_path / "tickets.csv", TICKET_HEADER + "INC1,t,d\n\nINC2,t,d,Resolved\n")

    batch = CsvBatchReader().read(request(path))

    assert [r.position for r in batch.tickets] == [1, 2]
    assert batch.tickets[0].fields["status"] == ""
