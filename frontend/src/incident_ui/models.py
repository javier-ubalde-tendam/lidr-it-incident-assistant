"""Respuestas tipadas de la API (contracts/api-rest.md §2–§4) y su lectura tolerante."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

JsonObject = Mapping[str, Any]


class MalformedResponse(ValueError):
    """La respuesta no cumple el contrato."""


def _object(value: Any) -> JsonObject:
    if not isinstance(value, Mapping):
        raise MalformedResponse("se esperaba un objeto")
    return value


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise MalformedResponse("se esperaba una lista")
    return value


def _str(data: JsonObject, key: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise MalformedResponse(f"{key} no es texto")
    return value


def _opt_str(data: JsonObject, key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise MalformedResponse(f"{key} no es texto")
    return value


def _int(data: JsonObject, key: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise MalformedResponse(f"{key} no es entero")
    return value


def _bool(data: JsonObject, key: str) -> bool:
    value = data[key]
    if not isinstance(value, bool):
        raise MalformedResponse(f"{key} no es booleano")
    return value


def _datetime(data: JsonObject, key: str) -> datetime:
    return datetime.fromisoformat(_str(data, key))


def _opt_datetime(data: JsonObject, key: str) -> datetime | None:
    value = _opt_str(data, key)
    return None if value is None else datetime.fromisoformat(value)


@dataclass(frozen=True)
class UserInfo:
    id: int
    username: str
    display_name: str

    @classmethod
    def parse(cls, raw: Any) -> UserInfo:
        data = _object(raw)
        return cls(_int(data, "id"), _str(data, "username"), _str(data, "display_name"))


@dataclass(frozen=True)
class LoginResult:
    access_token: str = field(repr=False)
    expires_at: datetime
    user: UserInfo

    @classmethod
    def parse(cls, raw: Any) -> LoginResult:
        data = _object(raw)
        return cls(
            _str(data, "access_token"), _datetime(data, "expires_at"), UserInfo.parse(data["user"])
        )


@dataclass(frozen=True)
class CatalogEntry:
    value: str
    ticket_count: int


@dataclass(frozen=True)
class Catalog:
    categories: tuple[CatalogEntry, ...]
    priorities: tuple[CatalogEntry, ...]
    teams: tuple[CatalogEntry, ...]

    @classmethod
    def parse(cls, raw: Any) -> Catalog:
        data = _object(raw)

        def entries(key: str) -> tuple[CatalogEntry, ...]:
            return tuple(
                CatalogEntry(_str(item, "value"), _int(item, "ticket_count"))
                for item in map(_object, _list(data[key]))
            )

        return cls(entries("categories"), entries("priorities"), entries("teams"))


@dataclass(frozen=True)
class TicketListItem:
    id: int
    source_key: str
    external_id: str
    short_description: str
    status: str
    priority: str | None
    category: str | None
    assignment_group: str | None
    opened_at: datetime | None
    has_analysis: bool

    @classmethod
    def parse(cls, raw: Any) -> TicketListItem:
        data = _object(raw)
        return cls(
            id=_int(data, "id"),
            source_key=_str(data, "source_key"),
            external_id=_str(data, "external_id"),
            short_description=_str(data, "short_description"),
            status=_str(data, "status"),
            priority=_opt_str(data, "priority"),
            category=_opt_str(data, "category"),
            assignment_group=_opt_str(data, "assignment_group"),
            opened_at=_opt_datetime(data, "opened_at"),
            has_analysis=_bool(data, "has_analysis"),
        )


@dataclass(frozen=True)
class TicketPage:
    items: tuple[TicketListItem, ...]
    page: int
    page_size: int
    total: int

    @classmethod
    def parse(cls, raw: Any) -> TicketPage:
        data = _object(raw)
        return cls(
            items=tuple(TicketListItem.parse(item) for item in _list(data["items"])),
            page=_int(data, "page"),
            page_size=_int(data, "page_size"),
            total=_int(data, "total"),
        )


@dataclass(frozen=True)
class TicketRecord:
    id: int
    source_key: str
    external_id: str
    short_description: str
    description: str
    summary: str | None
    source_status: str
    status: str
    category: str | None
    priority: str | None
    assignment_group: str | None
    opened_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    is_search_eligible: bool
    data_protection_applied: bool

    @classmethod
    def parse(cls, raw: Any) -> TicketRecord:
        data = _object(raw)
        return cls(
            id=_int(data, "id"),
            source_key=_str(data, "source_key"),
            external_id=_str(data, "external_id"),
            short_description=_str(data, "short_description"),
            description=_str(data, "description"),
            summary=_opt_str(data, "summary"),
            source_status=_str(data, "source_status"),
            status=_str(data, "status"),
            category=_opt_str(data, "category"),
            priority=_opt_str(data, "priority"),
            assignment_group=_opt_str(data, "assignment_group"),
            opened_at=_opt_datetime(data, "opened_at"),
            resolved_at=_opt_datetime(data, "resolved_at"),
            closed_at=_opt_datetime(data, "closed_at"),
            is_search_eligible=_bool(data, "is_search_eligible"),
            data_protection_applied=_bool(data, "data_protection_applied"),
        )


@dataclass(frozen=True)
class HistoryEntry:
    entry_type: str | None
    author: str | None
    entry_at: datetime
    content: str

    @classmethod
    def parse(cls, raw: Any) -> HistoryEntry:
        data = _object(raw)
        return cls(
            _opt_str(data, "entry_type"),
            _opt_str(data, "author"),
            _datetime(data, "entry_at"),
            _str(data, "content"),
        )


@dataclass(frozen=True)
class UserRef:
    id: int
    display_name: str


@dataclass(frozen=True)
class Resolution:
    resolution_id: int
    provenance: str
    validation_status: str
    version_no: int
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    confirmed_by: UserRef | None
    confirmed_at: datetime | None

    @classmethod
    def parse(cls, raw: Any) -> Resolution:
        data = _object(raw)
        author = data.get("confirmed_by")
        confirmed_by = None
        if author is not None:
            author_data = _object(author)
            confirmed_by = UserRef(_int(author_data, "id"), _str(author_data, "display_name"))
        return cls(
            resolution_id=_int(data, "resolution_id"),
            provenance=_str(data, "provenance"),
            validation_status=_str(data, "validation_status"),
            version_no=_int(data, "version_no"),
            solution_text=_str(data, "solution_text"),
            diagnosis=_opt_str(data, "diagnosis"),
            steps_text=_opt_str(data, "steps_text"),
            references_text=_opt_str(data, "references_text"),
            confirmed_by=confirmed_by,
            confirmed_at=_opt_datetime(data, "confirmed_at"),
        )


@dataclass(frozen=True)
class TicketDetail:
    ticket: TicketRecord
    history: tuple[HistoryEntry, ...]
    history_truncated: bool
    resolutions: tuple[Resolution, ...]
    # Reservados para los incrementos 2 y 3: la API los devuelve `null` en el incremento 1.
    latest_analysis: JsonObject | None
    latest_decision: JsonObject | None

    @classmethod
    def parse(cls, raw: Any) -> TicketDetail:
        data = _object(raw)
        analysis = data.get("latest_analysis")
        decision = data.get("latest_decision")
        return cls(
            ticket=TicketRecord.parse(data["ticket"]),
            history=tuple(HistoryEntry.parse(e) for e in _list(data["history"])),
            history_truncated=_bool(data, "history_truncated"),
            resolutions=tuple(Resolution.parse(r) for r in _list(data["resolutions"])),
            latest_analysis=None if analysis is None else _object(analysis),
            latest_decision=None if decision is None else _object(decision),
        )
