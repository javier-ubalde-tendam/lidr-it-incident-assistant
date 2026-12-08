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


def _opt_user(data: JsonObject, key: str) -> UserRef | None:
    raw = data.get(key)
    if raw is None:
        return None
    user = _object(raw)
    return UserRef(_int(user, "id"), _str(user, "display_name"))


@dataclass(frozen=True)
class ConfirmedVersion:
    """Versión de la resolución confirmada por técnico (api-rest §7)."""

    version_no: int
    is_current: bool
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    change_reason: str | None
    created_by: UserRef | None
    created_at: datetime
    superseded_at: datetime | None

    @classmethod
    def parse(cls, raw: Any) -> ConfirmedVersion:
        data = _object(raw)
        return cls(
            version_no=_int(data, "version_no"),
            is_current=_bool(data, "is_current"),
            solution_text=_str(data, "solution_text"),
            diagnosis=_opt_str(data, "diagnosis"),
            steps_text=_opt_str(data, "steps_text"),
            references_text=_opt_str(data, "references_text"),
            change_reason=_opt_str(data, "change_reason"),
            created_by=_opt_user(data, "created_by"),
            created_at=_datetime(data, "created_at"),
            superseded_at=_opt_datetime(data, "superseded_at"),
        )


@dataclass(frozen=True)
class ConfirmedResolution:
    """Resolución confirmada con todas sus versiones, vigente primero (api-rest §7)."""

    resolution_id: int
    ticket_id: int
    current_version_no: int
    versions: tuple[ConfirmedVersion, ...]

    @property
    def current(self) -> ConfirmedVersion:
        return next(v for v in self.versions if v.is_current)

    @classmethod
    def parse(cls, raw: Any) -> ConfirmedResolution:
        data = _object(raw)
        if _str(data, "provenance") != "technician_confirmed":
            raise MalformedResponse("procedencia inesperada")
        versions = tuple(ConfirmedVersion.parse(v) for v in _list(data["versions"]))
        current = _int(data, "current_version_no")
        if not any(v.is_current and v.version_no == current for v in versions):
            raise MalformedResponse("sin versión vigente")
        return cls(_int(data, "resolution_id"), _int(data, "ticket_id"), current, versions)


@dataclass(frozen=True)
class IndexingResult:
    status: str  # indexed | unchanged | pending | disabled
    eligible: bool
    code: str | None

    @classmethod
    def parse(cls, raw: Any) -> IndexingResult:
        data = _object(raw)
        return cls(_str(data, "status"), _bool(data, "eligible"), _opt_str(data, "code"))


@dataclass(frozen=True)
class ResolutionWrite:
    resolution: ConfirmedResolution
    indexing: IndexingResult

    @classmethod
    def parse(cls, raw: Any) -> ResolutionWrite:
        data = _object(raw)
        return cls(
            ConfirmedResolution.parse(data["resolution"]), IndexingResult.parse(data["indexing"])
        )


@dataclass(frozen=True)
class LatestAnalysis:
    """Resumen del análisis más reciente que acompaña al detalle del ticket (api-rest §4)."""

    id: int
    status: str
    requested_at: datetime
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    ticket_changed_since_analysis: bool
    changed_parts: tuple[str, ...]

    @classmethod
    def parse(cls, raw: Any) -> LatestAnalysis:
        data = _object(raw)
        return cls(
            id=_int(data, "id"),
            status=_str(data, "status"),
            requested_at=_datetime(data, "requested_at"),
            triage_status=_str(data, "triage_status"),
            investigation_status=_str(data, "investigation_status"),
            evidence_situation=_opt_str(data, "evidence_situation"),
            ticket_changed_since_analysis=_bool(data, "ticket_changed_since_analysis"),
            changed_parts=_parts(data),
        )


def _parts(data: JsonObject) -> tuple[str, ...]:
    return tuple(str(part) for part in _list(data.get("changed_parts", [])))


def _opt_int(data: JsonObject, key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise MalformedResponse(f"{key} no es entero")
    return value


def _opt_float(data: JsonObject, key: str) -> float | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise MalformedResponse(f"{key} no es numérico")
    return float(value)


def _objects(data: JsonObject, key: str) -> tuple[JsonObject, ...]:
    return tuple(_object(item) for item in _list(data.get(key) or []))


@dataclass(frozen=True)
class Decision:
    """Decisión humana registrada sobre la propuesta de equipo de un análisis (api-rest §6)."""

    id: int
    analysis_id: int
    ticket_id: int
    decision: str  # approved | modified | rejected
    proposed_team: str
    proposed_category: str | None
    proposed_priority: str | None
    final_team: str | None
    comment: str | None
    decided_by: UserRef
    decided_at: datetime

    @classmethod
    def parse(cls, raw: Any) -> Decision:
        data = _object(raw)
        proposed = _object(data["proposed"])
        author = _object(data["decided_by"])
        return cls(
            id=_int(data, "id"),
            analysis_id=_int(data, "analysis_id"),
            ticket_id=_int(data, "ticket_id"),
            decision=_str(data, "decision"),
            proposed_team=_str(proposed, "team"),
            proposed_category=_opt_str(proposed, "category"),
            proposed_priority=_opt_str(proposed, "priority"),
            final_team=_opt_str(data, "final_team"),
            comment=_opt_str(data, "comment"),
            decided_by=UserRef(_int(author, "id"), _str(author, "display_name")),
            decided_at=_datetime(data, "decided_at"),
        )


@dataclass(frozen=True)
class LatestDecision:
    """Resumen `latest_decision` que acompaña al detalle del ticket (api-rest §4)."""

    decision: str
    final_team: str | None
    decided_at: datetime
    decided_by: UserRef

    @classmethod
    def parse(cls, raw: Any) -> LatestDecision:
        data = _object(raw)
        author = _object(data["decided_by"])
        return cls(
            decision=_str(data, "decision"),
            final_team=_opt_str(data, "final_team"),
            decided_at=_datetime(data, "decided_at"),
            decided_by=UserRef(_int(author, "id"), _str(author, "display_name")),
        )


@dataclass(frozen=True)
class AnalysisSummary:
    id: int
    ticket_id: int
    status: str
    status_reason: str | None
    requested_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    ticket_changed_since_analysis: bool
    changed_parts: tuple[str, ...]

    @classmethod
    def parse(cls, raw: Any) -> AnalysisSummary:
        data = _object(raw)
        return cls(
            id=_int(data, "id"),
            ticket_id=_int(data, "ticket_id"),
            status=_str(data, "status"),
            status_reason=_opt_str(data, "status_reason"),
            requested_at=_datetime(data, "requested_at"),
            finished_at=_opt_datetime(data, "finished_at"),
            duration_ms=_opt_int(data, "duration_ms"),
            triage_status=_str(data, "triage_status"),
            investigation_status=_str(data, "investigation_status"),
            evidence_situation=_opt_str(data, "evidence_situation"),
            ticket_changed_since_analysis=_bool(data, "ticket_changed_since_analysis"),
            changed_parts=_parts(data),
        )


@dataclass(frozen=True)
class StageOutcome:
    """Estado de una etapa (Triage o Investigador) y su resultado validado, si existe."""

    status: str
    reason: str | None
    result: JsonObject | None
    evidence_situation: str | None = None
    evidence_level: str | None = None
    has_valid_team_proposal: bool = False

    @classmethod
    def parse(cls, raw: Any) -> StageOutcome:
        data = _object(raw)
        result = data.get("result")
        return cls(
            status=_str(data, "status"),
            reason=_opt_str(data, "reason"),
            result=None if result is None else _object(result),
            evidence_situation=_opt_str(data, "evidence_situation"),
            evidence_level=_opt_str(data, "evidence_level"),
            has_valid_team_proposal=data.get("has_valid_team_proposal") is True,
        )


@dataclass(frozen=True)
class SourceVersion:
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None

    @classmethod
    def parse(cls, raw: Any) -> SourceVersion:
        data = _object(raw)
        return cls(
            _str(data, "solution_text"),
            _opt_str(data, "diagnosis"),
            _opt_str(data, "steps_text"),
            _opt_str(data, "references_text"),
        )


@dataclass(frozen=True)
class AnalysisSource:
    source_kind: str  # precedent | resolution
    ticket_id: int
    source_key: str
    cited: bool
    similarity: float | None
    excerpt: str | None
    relevance: str | None
    resolution_id: int | None
    version_no: int | None
    provenance: str | None
    validation_status: str | None
    origin: str | None  # technician_confirmed | imported | synthetic_unreviewed
    is_current_version: bool | None
    version: SourceVersion | None

    @classmethod
    def parse(cls, raw: Any) -> AnalysisSource:
        data = _object(raw)
        version = data.get("version")
        current = data.get("is_current_version")
        return cls(
            source_kind=_str(data, "source_kind"),
            ticket_id=_int(data, "ticket_id"),
            source_key=_str(data, "source_key"),
            cited=_bool(data, "cited"),
            similarity=_opt_float(data, "similarity"),
            excerpt=_opt_str(data, "excerpt"),
            relevance=_opt_str(data, "relevance"),
            resolution_id=_opt_int(data, "resolution_id"),
            version_no=_opt_int(data, "version_no"),
            provenance=_opt_str(data, "provenance"),
            validation_status=_opt_str(data, "validation_status"),
            origin=_opt_str(data, "origin"),
            is_current_version=current if isinstance(current, bool) else None,
            version=None if version is None else SourceVersion.parse(version),
        )


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


@dataclass(frozen=True)
class AnalysisDetail:
    id: int
    ticket_id: int
    status: str
    status_reason: str | None
    requested_by: str | None
    requested_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    ticket_changed_since_analysis: bool
    changed_parts: tuple[str, ...]
    triage: StageOutcome
    investigation: StageOutcome
    sources: tuple[AnalysisSource, ...]
    usage: Usage
    decision: Decision | None = None

    @classmethod
    def parse(cls, raw: Any) -> AnalysisDetail:
        data = _object(raw)
        author = data.get("requested_by")
        usage = _object(data["usage"])
        return cls(
            id=_int(data, "id"),
            ticket_id=_int(data, "ticket_id"),
            status=_str(data, "status"),
            status_reason=_opt_str(data, "status_reason"),
            requested_by=None if author is None else _str(_object(author), "display_name"),
            requested_at=_datetime(data, "requested_at"),
            finished_at=_opt_datetime(data, "finished_at"),
            duration_ms=_opt_int(data, "duration_ms"),
            ticket_changed_since_analysis=_bool(data, "ticket_changed_since_analysis"),
            changed_parts=_parts(data),
            triage=StageOutcome.parse(data["triage"]),
            investigation=StageOutcome.parse(data["investigation"]),
            sources=tuple(AnalysisSource.parse(item) for item in _list(data["sources"])),
            usage=Usage(
                _int(usage, "input_tokens"),
                _int(usage, "output_tokens"),
                _opt_float(usage, "estimated_cost_usd"),
            ),
            decision=None if data.get("decision") is None else Decision.parse(data["decision"]),
        )


@dataclass(frozen=True)
class TraceStage:
    agent: str
    status: str
    reason: str | None
    duration_ms: int | None
    iterations: int
    repair_attempts: int
    model_requested: str
    model_returned: str | None
    reasoning_effort: str
    context_composition: tuple[JsonObject, ...]
    llm_calls: tuple[JsonObject, ...]
    tool_calls: tuple[JsonObject, ...]
    validation_summary: JsonObject | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None

    @classmethod
    def parse(cls, raw: Any) -> TraceStage:
        data = _object(raw)
        summary = data.get("validation_summary")
        return cls(
            agent=_str(data, "agent"),
            status=_str(data, "status"),
            reason=_opt_str(data, "reason"),
            duration_ms=_opt_int(data, "duration_ms"),
            iterations=_int(data, "iterations"),
            repair_attempts=_int(data, "repair_attempts"),
            model_requested=_str(data, "model_requested"),
            model_returned=_opt_str(data, "model_returned"),
            reasoning_effort=_str(data, "reasoning_effort"),
            context_composition=_objects(data, "context_composition"),
            llm_calls=_objects(data, "llm_calls"),
            tool_calls=_objects(data, "tool_calls"),
            validation_summary=None if summary is None else _object(summary),
            input_tokens=_int(data, "input_tokens"),
            output_tokens=_int(data, "output_tokens"),
            estimated_cost_usd=_opt_float(data, "estimated_cost_usd"),
        )


@dataclass(frozen=True)
class AnalysisTrace:
    analysis_id: int
    status: str
    agents: JsonObject
    prompt_versions: JsonObject
    embedding_model: str | None
    app_version: str | None
    stages: tuple[TraceStage, ...]

    @classmethod
    def parse(cls, raw: Any) -> AnalysisTrace:
        data = _object(raw)
        config = _object(data["config"])
        return cls(
            analysis_id=_int(data, "analysis_id"),
            status=_str(data, "status"),
            agents=_object(config["agents"]),
            prompt_versions=_object(config["prompt_versions"]),
            embedding_model=_opt_str(config, "embedding_model"),
            app_version=_opt_str(config, "app_version"),
            stages=tuple(TraceStage.parse(item) for item in _list(data["stages"])),
        )


@dataclass(frozen=True)
class TicketDetail:
    ticket: TicketRecord
    history: tuple[HistoryEntry, ...]
    history_truncated: bool
    resolutions: tuple[Resolution, ...]
    latest_analysis: LatestAnalysis | None
    latest_decision: LatestDecision | None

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
            latest_analysis=None if analysis is None else LatestAnalysis.parse(analysis),
            latest_decision=None if decision is None else LatestDecision.parse(decision),
        )
