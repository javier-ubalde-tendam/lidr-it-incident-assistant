import io
import json
import logging

import pytest

from incident_assistant.logging_setup import (
    REDACTED,
    JsonFormatter,
    Sensitive,
    TextFormatter,
    configure_logging,
    unexpected_error_fields,
)

TICKET_TEXT = "El usuario Ana no puede entrar, su clave es Hunter2"


def make_record(msg: str = "ticket_imported", **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("incident_assistant.test", logging.INFO, __file__, 1, msg, (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def format_record(record: logging.LogRecord) -> dict[str, object]:
    return json.loads(JsonFormatter().format(record))  # type: ignore[no-any-return]


@pytest.mark.req("FR-020")
def test_formatter_emits_ids_codes_and_counts() -> None:
    payload = format_record(
        make_record(job_id="a1b2", source_key="sn:INC1", code="invalid_status", count=3)
    )

    assert payload["event"] == "ticket_imported"
    assert payload["level"] == "INFO"
    assert payload["job_id"] == "a1b2"
    assert payload["source_key"] == "sn:INC1"
    assert payload["code"] == "invalid_status"
    assert payload["count"] == 3
    assert "timestamp" in payload


@pytest.mark.req("FR-020")
def test_formatter_drops_free_text_fields() -> None:
    record = make_record(description=TICKET_TEXT, content=TICKET_TEXT, solution=TICKET_TEXT)

    output = JsonFormatter().format(record)

    assert TICKET_TEXT not in output
    assert "Hunter2" not in output
    assert set(json.loads(output)) <= {"timestamp", "level", "logger", "event"}


@pytest.mark.req("FR-020")
def test_formatter_never_interpolates_message_arguments() -> None:
    record = logging.LogRecord(
        "incident_assistant.test", logging.INFO, __file__, 1, "texto: %s", (TICKET_TEXT,), None
    )

    output = JsonFormatter().format(record)

    assert TICKET_TEXT not in output


@pytest.mark.req("FR-020")
def test_formatter_redacts_values_marked_as_sensitive() -> None:
    payload = format_record(make_record(code=Sensitive("password-123")))

    assert payload["code"] == REDACTED
    assert "password-123" not in json.dumps(payload)


@pytest.mark.req("FR-020")
def test_formatter_does_not_leak_exception_messages() -> None:
    try:
        raise ValueError(TICKET_TEXT)
    except ValueError as exc:
        record = make_record()
        record.exc_info = (type(exc), exc, exc.__traceback__)

    output = JsonFormatter().format(record)

    assert TICKET_TEXT not in output
    assert json.loads(output)["exc_type"] == "ValueError"


@pytest.mark.req("FR-020")
def test_formatter_drops_non_scalar_values_but_keeps_integer_counters() -> None:
    payload = format_record(
        make_record(
            counts={"created": 2, "rejected": 1}, position=[TICKET_TEXT], field=TICKET_TEXT * 10
        )
    )

    assert payload["counts"] == {"created": 2, "rejected": 1}
    assert "position" not in payload
    assert len(str(payload["field"])) <= 200


@pytest.mark.req("FR-020")
def test_configure_logging_writes_json_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "json")
    logging.getLogger("incident_assistant.test").info("job_started", extra={"job_id": "j-1"})

    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err.strip().splitlines()[-1])["job_id"] == "j-1"


@pytest.mark.req("FR-020")
def test_configure_logging_is_idempotent_and_supports_text_format() -> None:
    configure_logging("INFO", "json")
    configure_logging("DEBUG", "text")

    root = logging.getLogger()
    managed = [h for h in root.handlers if getattr(h, "_incident_assistant", False)]
    assert len(managed) == 1
    assert root.level == logging.DEBUG

    stream = io.StringIO()
    managed[0].setStream(stream)  # type: ignore[attr-defined]
    logging.getLogger("incident_assistant.test").info("job_finished", extra={"count": 4})
    assert "job_finished" in stream.getvalue()
    assert "count=4" in stream.getvalue()


@pytest.mark.req("FR-020", "FR-021")
@pytest.mark.parametrize("formatter", [TextFormatter(), JsonFormatter()], ids=["text", "json"])
def test_control_characters_in_identifiers_cannot_forge_log_lines(
    formatter: logging.Formatter,
) -> None:
    record = make_record(source_key="demo:INC-1\nERROR falso\x1b[2J", field="a\rb")

    line = formatter.format(record)

    assert "\n" not in line
    assert not any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in line)
    assert "INC-1" in line


@pytest.mark.req("FR-020", "FR-041")
def test_unexpected_error_fields_carry_type_and_origin_but_never_the_message() -> None:
    try:
        raise RuntimeError(TICKET_TEXT)
    except RuntimeError as exc:
        fields = unexpected_error_fields(exc)

    assert fields["code"] == "unexpected_error"
    assert fields["status"] == "RuntimeError"
    assert str(fields["location"]).startswith(f"{__name__}:")
    assert TICKET_TEXT not in repr(fields)
    payload = format_record(make_record(**fields))
    assert payload["location"] == fields["location"]
    assert TICKET_TEXT not in json.dumps(payload)


@pytest.mark.req("FR-020")
def test_unexpected_error_fields_without_a_traceback_report_an_unknown_origin() -> None:
    assert unexpected_error_fields(RuntimeError("x"))["location"] == "unknown"
