import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, Literal

REDACTED = "[REDACTED]"
MAX_FIELD_LENGTH = 200

# Solo identificadores, códigos y recuentos: ningún campo de texto libre (FR-020).
ALLOWED_FIELDS = frozenset(
    {
        "job_id",
        "ticket_id",
        "source_key",
        "code",
        "entity",
        "file_role",
        "position",
        "field",
        "severity",
        "status",
        "count",
        "counts",
        "duration_ms",
        "requests",
        "input_tokens",
        "embedding_model",
    }
)


class Sensitive:
    """Marca un valor como sensible: se sustituye por `[REDACTED]` al registrarlo."""

    def __init__(self, value: object) -> None:
        self._value = value

    def __repr__(self) -> str:
        return REDACTED

    __str__ = __repr__


_DROPPED = object()


def _safe_value(value: object) -> object:
    if isinstance(value, Sensitive):
        return REDACTED
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value[:MAX_FIELD_LENGTH]
    if isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool)
        for k, v in value.items()
    ):
        return dict(value)
    return _DROPPED


def _safe_fields(record: logging.LogRecord) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name in ALLOWED_FIELDS:
        if name in record.__dict__:
            value = _safe_value(record.__dict__[name])
            if value is not _DROPPED:
                fields[name] = value
    if record.exc_info and record.exc_info[0] is not None:
        fields["exc_type"] = record.exc_info[0].__name__
    return dict(sorted(fields.items()))


def _timestamp(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")


class JsonFormatter(logging.Formatter):
    """Una línea JSON por registro; `record.msg` es el evento y sus argumentos se ignoran."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": _timestamp(record),
            "level": record.levelname,
            "logger": record.name,
            "event": str(record.msg),
            **_safe_fields(record),
        }
        return json.dumps(payload, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = " ".join(f"{k}={v}" for k, v in _safe_fields(record).items())
        line = f"{_timestamp(record)} {record.levelname} {record.name} {record.msg}"
        return f"{line} {fields}".rstrip()


def configure_logging(level: str = "INFO", log_format: Literal["json", "text"] = "json") -> None:
    """Configura el logger raíz hacia `stderr`; llamarla de nuevo reemplaza su manejador."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_incident_assistant", False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler._incident_assistant = True  # type: ignore[attr-defined]
    handler.setFormatter(JsonFormatter() if log_format == "json" else TextFormatter())
    root.addHandler(handler)
    root.setLevel(level.upper())
