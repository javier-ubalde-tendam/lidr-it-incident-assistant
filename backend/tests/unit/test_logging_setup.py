import io
import json
import logging

import pytest

from incident_assistant.logging_setup import REDACTED, JsonFormatter, Sensitive, configure_logging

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
