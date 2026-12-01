"""Modelos de entrada de la importación y su validación (FR-002a, FR-016; R-05).

Los errores de Pydantic se traducen a códigos del catálogo **sin incluir el valor recibido**
(FR-020). El mismo modelo valida CSV y JSON: ambos formatos producen mapas campo → valor.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal, NamedTuple
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    StringConstraints,
    ValidationError,
    ValidationInfo,
)
from pydantic_core import PydanticCustomError

SOURCE_SYSTEM_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
EXTERNAL_ID_MAX = 128
SHORT_TEXT_MAX = 1_000
LONG_TEXT_MAX = 100_000

# Formato del contrato (batch-file-format.md): ISO-8601 o `YYYY-MM-DD HH:MM:SS`, con zona opcional.
_DATETIME_FORMAT = re.compile(
    r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?(Z|[+-]\d{2}:?\d{2})?$"
)


class SourceKey(NamedTuple):
    """Clave de origen estable de un ticket (FR-006)."""

    source_system: str
    external_id: str

    def __str__(self) -> str:
        return f"{self.source_system}:{self.external_id}"


def clean_text(value: object) -> object:
    """Recorta los bordes de las cadenas; la cadena vacía equivale a ausente."""
    if isinstance(value, str):
        return value.strip() or None
    return value


def _required(value: object) -> object:
    cleaned = clean_text(value)
    if cleaned is None:
        raise PydanticCustomError("missing_required_field", "campo obligatorio")
    return cleaned


def parse_datetime(value: object, default_timezone: ZoneInfo) -> datetime | None:
    """Fecha en UTC; sin zona se interpreta en `default_timezone` (P-14). `None` si está ausente."""
    cleaned = clean_text(value)
    if cleaned is None:
        return None
    if not isinstance(cleaned, str) or _DATETIME_FORMAT.fullmatch(cleaned) is None:
        raise PydanticCustomError("invalid_datetime", "fecha no válida")
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        raise PydanticCustomError("invalid_datetime", "fecha no válida") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=default_timezone)
    return parsed.astimezone(UTC)


def _timezone(info: ValidationInfo) -> ZoneInfo:
    context = info.context or {}
    timezone = context.get("default_timezone")
    return timezone if isinstance(timezone, ZoneInfo) else ZoneInfo("UTC")


def _optional_datetime(value: object, info: ValidationInfo) -> datetime | None:
    return parse_datetime(value, _timezone(info))


def _required_datetime(value: object, info: ValidationInfo) -> datetime:
    parsed = parse_datetime(value, _timezone(info))
    if parsed is None:
        raise PydanticCustomError("missing_required_field", "campo obligatorio")
    return parsed


RequiredId = Annotated[
    str, BeforeValidator(_required), StringConstraints(max_length=EXTERNAL_ID_MAX)
]
RequiredShort = Annotated[
    str, BeforeValidator(_required), StringConstraints(max_length=SHORT_TEXT_MAX)
]
RequiredLong = Annotated[
    str, BeforeValidator(_required), StringConstraints(max_length=LONG_TEXT_MAX)
]
RequiredStatus = Annotated[str, BeforeValidator(_required), StringConstraints(max_length=64)]

OptionalLong = Annotated[
    Annotated[str, StringConstraints(max_length=LONG_TEXT_MAX)] | None,
    BeforeValidator(clean_text),
]
Optional255 = Annotated[
    Annotated[str, StringConstraints(max_length=255)] | None, BeforeValidator(clean_text)
]
Optional128 = Annotated[
    Annotated[str, StringConstraints(max_length=EXTERNAL_ID_MAX)] | None,
    BeforeValidator(clean_text),
]
Optional64 = Annotated[
    Annotated[str, StringConstraints(max_length=64)] | None, BeforeValidator(clean_text)
]
OptionalSourceSystem = Annotated[
    Annotated[str, StringConstraints(pattern=SOURCE_SYSTEM_PATTERN.pattern)] | None,
    BeforeValidator(clean_text),
]
OptionalDatetime = Annotated[datetime | None, BeforeValidator(_optional_datetime)]
RequiredDatetime = Annotated[datetime, BeforeValidator(_required_datetime)]
OptionalEntryType = Annotated[Literal["comment", "work_note"] | None, BeforeValidator(clean_text)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)


class TicketRecord(_Record):
    """data-model.md §3 · `tickets.*`."""

    source_system: OptionalSourceSystem = None
    external_id: RequiredId
    short_description: RequiredShort
    description: RequiredLong
    summary: OptionalLong = None
    status: RequiredStatus
    category: Optional255 = None
    priority: Optional64 = None
    assignment_group: Optional255 = None
    opened_at: OptionalDatetime = None
    resolved_at: OptionalDatetime = None
    closed_at: OptionalDatetime = None


class HistoryRecord(_Record):
    """data-model.md §3 · `ticket_journal_entries.*`."""

    source_system: OptionalSourceSystem = None
    ticket_external_id: Optional128 = None
    external_id: Optional128 = None
    entry_at: RequiredDatetime
    author: Optional255 = None
    entry_type: OptionalEntryType = None
    content: RequiredLong


class ResolutionRecord(_Record):
    """data-model.md §3 · `ticket_resolution_versions.*`."""

    source_system: OptionalSourceSystem = None
    ticket_external_id: Optional128 = None
    external_id: Optional128 = None
    solution: RequiredLong
    diagnosis: OptionalLong = None
    notes: OptionalLong = None
    resolved_at: OptionalDatetime = None
    resolved_by: Optional255 = None
    source_validation_status: Optional64 = None


@dataclass(frozen=True)
class FieldError:
    code: str
    field: str


_PASS_THROUGH_CODES = frozenset({"missing_required_field", "invalid_datetime"})


def _error_code(error_type: str, field: str) -> str:
    if error_type == "missing":
        return "missing_required_field"
    if error_type in _PASS_THROUGH_CODES:
        return error_type
    if error_type in {"string_too_long", "too_long"}:
        return "field_too_long"
    if error_type == "string_pattern_mismatch" and field == "source_system":
        return "invalid_source_system"
    if error_type == "literal_error" and field == "entry_type":
        return "invalid_entry_type"
    return "invalid_type"


def translate_errors(error: ValidationError) -> tuple[FieldError, ...]:
    """Códigos del catálogo por campo, sin el valor de entrada (FR-020)."""
    translated: list[FieldError] = []
    for item in error.errors(include_input=False, include_url=False, include_context=False):
        field = str(item["loc"][0]) if item["loc"] else ""
        translated.append(FieldError(_error_code(item["type"], field), field))
    return tuple(translated)


def parse_record[R: _Record](
    model: type[R], fields: Mapping[str, object], default_timezone: ZoneInfo
) -> R | tuple[FieldError, ...]:
    """El registro validado o la lista de errores por campo."""
    try:
        return model.model_validate(dict(fields), context={"default_timezone": default_timezone})
    except ValidationError as error:
        return translate_errors(error)
