"""Validación por registro, normalización y protección de datos (FR-016, FR-017, FR-017a, FR-019).

Transforma un `RawBatch` en un `ValidatedBatch`: tickets válidos con sus hijos, hijos de tickets ya
almacenados, y la lista de incidencias (errores y advertencias) sin valores de los registros
(FR-020). Los secretos se enmascaran antes de calcular las huellas, de modo que la reimportación
del mismo texto produce la misma huella (idempotencia, SC-001).
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from incident_assistant.domain.enums import TicketStatus
from incident_assistant.domain.fingerprints import fingerprint, text_hash
from incident_assistant.domain.status_mapping import UnknownStatusError, normalize_status
from incident_assistant.ingestion.issues import (
    Entity,
    FileRole,
    ImportIssue,
    error_issue,
    warning_issue,
)
from incident_assistant.ingestion.limits import check_ticket_count
from incident_assistant.ingestion.readers.base import RawBatch, RawRecord
from incident_assistant.ingestion.records import (
    EXTERNAL_ID_MAX,
    SOURCE_SYSTEM_PATTERN,
    FieldError,
    HistoryRecord,
    ResolutionRecord,
    SourceKey,
    TicketRecord,
    clean_text,
    parse_record,
)
from incident_assistant.protection.protector import DataProtector, ProtectedText

TICKET_TEXT_FIELDS = ("short_description", "description", "summary")
HISTORY_TEXT_FIELDS = ("content",)
RESOLUTION_TEXT_FIELDS = ("solution", "diagnosis", "notes")

_TICKET_FIELDS = frozenset(TicketRecord.model_fields)
_HISTORY_FIELDS = frozenset(HistoryRecord.model_fields)
_RESOLUTION_FIELDS = frozenset(ResolutionRecord.model_fields)
_LINK_FIELDS = frozenset({"source_system", "ticket_external_id"})

type FindStoredTickets = Callable[[Collection[SourceKey]], Set[SourceKey]]


@dataclass(frozen=True)
class ValidatedHistoryEntry:
    position: int
    external_id: str | None
    entry_at: datetime
    author: str | None
    entry_type: str | None
    content: str
    content_hash: str


@dataclass(frozen=True)
class ValidatedResolution:
    """El hash cubre todo el contenido de la versión (texto, diagnóstico, notas y metadatos de
    origen): cualquier cambio en el origen genera una nueva versión auditable (FR-014b)."""

    position: int
    external_id: str | None
    source_ordinal: int | None
    solution_text: str
    diagnosis: str | None
    notes: str | None
    resolved_at_source: datetime | None
    resolved_by_source: str | None
    source_validation_status: str | None
    content_hash: str


@dataclass(frozen=True)
class ValidatedTicket:
    key: SourceKey
    file_role: FileRole
    position: int
    short_description: str
    description: str
    summary: str | None
    source_status: str
    status: TicketStatus
    category: str | None
    priority: str | None
    assignment_group: str | None
    opened_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    source_fingerprint: str
    protection_categories: tuple[str, ...]
    history: tuple[ValidatedHistoryEntry, ...]
    resolutions: tuple[ValidatedResolution, ...]


@dataclass(frozen=True)
class ChildOnlyTicket:
    """Historial y resoluciones de un ticket ya almacenado que no viene en el lote."""

    key: SourceKey
    protection_categories: tuple[str, ...]
    history: tuple[ValidatedHistoryEntry, ...]
    resolutions: tuple[ValidatedResolution, ...]


@dataclass(frozen=True)
class EntityCounts:
    tickets: int = 0
    history: int = 0
    resolutions: int = 0


@dataclass(frozen=True)
class ValidatedBatch:
    tickets: tuple[ValidatedTicket, ...]
    child_only: tuple[ChildOnlyTicket, ...]
    issues: tuple[ImportIssue, ...]
    read: EntityCounts
    rejected: EntityCounts


# --- Estado interno de una validación -------------------------------------------------------


@dataclass
class _Outcome:
    raw: RawRecord
    entity: Entity
    key: SourceKey | None
    issues: list[ImportIssue] = field(default_factory=list)
    rejected: bool = False
    protected: dict[str, ProtectedText] = field(default_factory=dict)

    def reject(self, code: str, field_name: str | None = None) -> None:
        self.rejected = True
        self.issues.append(
            error_issue(
                code,
                self.entity,
                file_role=self.raw.file_role,
                position=self.raw.position,
                source_key=str(self.key) if self.key else None,
                field=field_name,
            )
        )

    def reject_all(self, errors: Iterable[FieldError | tuple[str, str | None]]) -> None:
        for error in errors:
            if isinstance(error, FieldError):
                self.reject(error.code, error.field or None)
            else:
                self.reject(*error)


@dataclass
class _TicketOutcome(_Outcome):
    record: TicketRecord | None = None
    status: TicketStatus | None = None


@dataclass
class _ChildOutcome(_Outcome):
    record: HistoryRecord | ResolutionRecord | None = None
    parent: _TicketOutcome | None = None
    ordinal: int | None = None
    content_hash: str = ""
    detached: bool = False
    collapsed: bool = False

    @property
    def is_history(self) -> bool:
        return self.entity is Entity.HISTORY


class BatchValidator:
    def __init__(
        self, protector: DataProtector, *, default_timezone: ZoneInfo, max_records: int
    ) -> None:
        self._protector = protector
        self._timezone = default_timezone
        self._max_records = max_records

    def validate(
        self,
        batch: RawBatch,
        *,
        source_system_param: str | None,
        find_stored_tickets: FindStoredTickets,
    ) -> ValidatedBatch:
        check_ticket_count(len(batch.tickets), self._max_records)
        return _Validation(
            self._protector,
            self._timezone,
            batch,
            source_system_param,
            find_stored_tickets,
        ).run()


def _valid_source_system(value: object) -> str | None:
    cleaned = clean_text(value)
    if isinstance(cleaned, str) and SOURCE_SYSTEM_PATTERN.fullmatch(cleaned):
        return cleaned
    return None


def _valid_external_id(value: object) -> str | None:
    cleaned = clean_text(value)
    if isinstance(cleaned, str) and len(cleaned) <= EXTERNAL_ID_MAX:
        return cleaned
    return None


class _Validation:
    """Una pasada de validación; separa las etapas para que cada una sea legible."""

    def __init__(
        self,
        protector: DataProtector,
        timezone: ZoneInfo,
        batch: RawBatch,
        source_system_param: str | None,
        find_stored: FindStoredTickets,
    ) -> None:
        self._protector = protector
        self._timezone = timezone
        self._batch = batch
        self._param = source_system_param
        self._find_stored = find_stored
        self._warnings: list[ImportIssue] = []
        self._seen_unknown: set[tuple[FileRole, Entity, str]] = set()

    def run(self) -> ValidatedBatch:
        self._scan_unknown_fields()
        tickets = [self._ticket_outcome(raw) for raw in self._batch.tickets]
        self._reject_duplicate_ticket_keys(tickets)
        by_position = {outcome.raw.position: outcome for outcome in tickets}
        by_key: dict[SourceKey, list[_TicketOutcome]] = defaultdict(list)
        for outcome in tickets:
            if outcome.key is not None:
                by_key[outcome.key].append(outcome)
        children = self._child_outcomes(by_position, by_key)
        self._resolve_detached(children)
        self._reject_duplicate_children(children)
        return self._finalize(tickets, children)

    # --- Etapa 0: campos desconocidos --------------------------------------------------------

    def _scan_unknown_fields(self) -> None:
        for records, entity, known in (
            (self._batch.tickets, Entity.TICKET, _TICKET_FIELDS),
            (self._batch.history, Entity.HISTORY, _HISTORY_FIELDS),
            (self._batch.resolutions, Entity.RESOLUTION, _RESOLUTION_FIELDS),
        ):
            for raw in records:
                allowed = known - _LINK_FIELDS if raw.parent_position is not None else known
                for name in raw.fields:
                    if (
                        name not in allowed
                        and (raw.file_role, entity, name) not in self._seen_unknown
                    ):
                        self._seen_unknown.add((raw.file_role, entity, name))
                        self._warnings.append(
                            warning_issue(
                                "unknown_field",
                                Entity.FILE,
                                file_role=raw.file_role,
                                field=str(name)[:64],
                            )
                        )

    # --- Etapa 1: tickets ----------------------------------------------------------------------

    def _effective_source_system(self, own: object) -> object:
        return clean_text(own) or self._batch.batch_source_system or self._param

    def _ticket_key(self, fields: Mapping[str, object]) -> SourceKey | None:
        external_id = _valid_external_id(fields.get("external_id"))
        source_system = _valid_source_system(
            self._effective_source_system(fields.get("source_system"))
        )
        if external_id is None or source_system is None:
            return None
        return SourceKey(source_system, external_id)

    def _ticket_outcome(self, raw: RawRecord) -> _TicketOutcome:
        outcome = _TicketOutcome(raw, Entity.TICKET, self._ticket_key(raw.fields))
        if raw.problems:
            outcome.reject_all((problem.code, problem.field) for problem in raw.problems)
            return outcome
        parsed = parse_record(TicketRecord, raw.fields, self._timezone)
        if isinstance(parsed, tuple):
            outcome.reject_all(parsed)
            self._check_source_system_and_status(outcome, parsed_errors=parsed)
            return outcome
        outcome.record = parsed
        self._check_source_system_and_status(outcome, parsed_errors=())
        if not outcome.rejected:
            outcome.protected = self._protect(parsed, TICKET_TEXT_FIELDS)
        return outcome

    def _check_source_system_and_status(
        self, outcome: _TicketOutcome, *, parsed_errors: tuple[FieldError, ...]
    ) -> None:
        failed_fields = {error.field for error in parsed_errors}
        if "source_system" not in failed_fields:
            effective = self._effective_source_system(outcome.raw.fields.get("source_system"))
            if effective is None:
                outcome.reject("source_system_missing", "source_system")
            elif _valid_source_system(effective) is None:
                outcome.reject("invalid_source_system", "source_system")
        record = outcome.record
        if record is not None:
            try:
                outcome.status = normalize_status(record.status)
            except UnknownStatusError:
                outcome.reject("unknown_status", "status")

    def _reject_duplicate_ticket_keys(self, tickets: list[_TicketOutcome]) -> None:
        occurrences = Counter(outcome.key for outcome in tickets if outcome.key is not None)
        for outcome in tickets:
            if outcome.key is not None and occurrences[outcome.key] > 1:
                outcome.reject("duplicate_ticket_key", "external_id")

    # --- Etapa 2: hijos --------------------------------------------------------------------------

    def _child_outcomes(
        self,
        by_position: Mapping[int, _TicketOutcome],
        by_key: Mapping[SourceKey, list[_TicketOutcome]],
    ) -> list[_ChildOutcome]:
        csv_ordinals: Counter[SourceKey] = Counter()
        outcomes = [
            self._child_outcome(raw, Entity.HISTORY, by_position, by_key, csv_ordinals)
            for raw in self._batch.history
        ]
        outcomes += [
            self._child_outcome(raw, Entity.RESOLUTION, by_position, by_key, csv_ordinals)
            for raw in self._batch.resolutions
        ]
        return outcomes

    def _child_key(
        self, raw: RawRecord, by_position: Mapping[int, _TicketOutcome]
    ) -> tuple[SourceKey | None, _TicketOutcome | None]:
        if raw.parent_position is not None:
            parent = by_position.get(raw.parent_position)
            return (parent.key if parent else None), parent
        external_id = _valid_external_id(raw.fields.get("ticket_external_id"))
        source_system = _valid_source_system(
            self._effective_source_system(raw.fields.get("source_system"))
        )
        if external_id is None or source_system is None:
            return None, None
        return SourceKey(source_system, external_id), None

    def _child_outcome(
        self,
        raw: RawRecord,
        entity: Entity,
        by_position: Mapping[int, _TicketOutcome],
        by_key: Mapping[SourceKey, list[_TicketOutcome]],
        csv_ordinals: Counter[SourceKey],
    ) -> _ChildOutcome:
        key, json_parent = self._child_key(raw, by_position)
        outcome = _ChildOutcome(raw, entity, key)
        if entity is Entity.RESOLUTION:
            if raw.parent_position is not None:
                outcome.ordinal = raw.position
            elif key is not None:
                csv_ordinals[key] += 1
                outcome.ordinal = csv_ordinals[key]
        if raw.problems:
            outcome.reject_all((problem.code, problem.field) for problem in raw.problems)
            return outcome
        parsed: HistoryRecord | ResolutionRecord | tuple[FieldError, ...]
        if entity is Entity.HISTORY:
            parsed = parse_record(HistoryRecord, raw.fields, self._timezone)
        else:
            parsed = parse_record(ResolutionRecord, raw.fields, self._timezone)
        if isinstance(parsed, tuple):
            outcome.reject_all(parsed)
            return outcome
        outcome.record = parsed
        self._check_child_link(outcome, json_parent, by_key)
        if not outcome.rejected:
            fields = HISTORY_TEXT_FIELDS if entity is Entity.HISTORY else RESOLUTION_TEXT_FIELDS
            outcome.protected = self._protect(parsed, fields)
        return outcome

    def _check_child_link(
        self,
        outcome: _ChildOutcome,
        json_parent: _TicketOutcome | None,
        by_key: Mapping[SourceKey, list[_TicketOutcome]],
    ) -> None:
        raw = outcome.raw
        if raw.parent_position is not None:
            if json_parent is None or json_parent.rejected:
                outcome.reject("parent_ticket_rejected")
            else:
                outcome.parent = json_parent
            return
        record = outcome.record
        if record is not None and record.ticket_external_id is None:
            outcome.reject("missing_required_field", "ticket_external_id")
            return
        effective = self._effective_source_system(raw.fields.get("source_system"))
        if effective is None:
            outcome.reject("source_system_missing", "source_system")
        elif _valid_source_system(effective) is None:
            outcome.reject("invalid_source_system", "source_system")
        if outcome.rejected or outcome.key is None:
            return
        in_batch = by_key.get(outcome.key)
        if not in_batch:
            outcome.detached = True
        elif any(ticket.rejected for ticket in in_batch):
            outcome.reject("parent_ticket_rejected")
        else:
            outcome.parent = in_batch[0]

    def _resolve_detached(self, children: list[_ChildOutcome]) -> None:
        detached = {child.key for child in children if child.detached and child.key is not None}
        stored = set(self._find_stored(detached)) if detached else set()
        for child in children:
            if child.detached and child.key not in stored:
                child.reject("orphan_child_record")

    def _reject_duplicate_children(self, children: list[_ChildOutcome]) -> None:
        self._dedupe([c for c in children if c.is_history and not c.rejected])
        self._dedupe([c for c in children if not c.is_history and not c.rejected])

    def _dedupe(self, children: list[_ChildOutcome]) -> None:
        by_identity: dict[tuple[object, ...], list[_ChildOutcome]] = defaultdict(list)
        for child in children:
            identity = self._identity(child)
            if identity is not None:
                by_identity[identity].append(child)
        for group in by_identity.values():
            if len(group) < 2:
                continue
            if group[0].is_history:
                self._collapse_or_reject(group)
            else:
                for child in group:
                    child.reject("duplicate_child_key", "external_id")

    def _identity(self, child: _ChildOutcome) -> tuple[object, ...] | None:
        """Identidad lógica del hijo dentro de su ticket (FR-012, FR-014a); `None` si es única."""
        record = child.record
        assert record is not None
        if record.external_id is not None:
            return (child.key, record.external_id)
        if isinstance(record, HistoryRecord):
            return (child.key, None, record.entry_at, self._content_hash(child))
        return (
            None  # resolución sin id: su identidad es el orden de aparición, único por construcción
        )

    def _content_hash(self, child: _ChildOutcome) -> str:
        if not child.content_hash:
            protected = child.protected.get("content")
            child.content_hash = text_hash(protected.text if protected else None) or ""
        return child.content_hash

    def _collapse_or_reject(self, group: list[_ChildOutcome]) -> None:
        record = group[0].record
        assert isinstance(record, HistoryRecord)
        if record.external_id is not None:
            signatures = {self._history_signature(child) for child in group}
            if len(signatures) > 1:
                for child in group:
                    child.reject("duplicate_child_key", "external_id")
                return
        for repeated in group[1:]:
            repeated.rejected = True
            repeated.collapsed = True
            repeated.issues.append(
                warning_issue(
                    "duplicate_history_collapsed",
                    Entity.HISTORY,
                    file_role=repeated.raw.file_role,
                    position=repeated.raw.position,
                    source_key=str(repeated.key) if repeated.key else None,
                )
            )

    def _history_signature(self, child: _ChildOutcome) -> tuple[object, ...]:
        record = child.record
        assert isinstance(record, HistoryRecord)
        return (record.entry_at, record.author, record.entry_type, self._content_hash(child))

    # --- Protección de datos -----------------------------------------------------------------

    def _protect(self, record: object, names: tuple[str, ...]) -> dict[str, ProtectedText]:
        protected: dict[str, ProtectedText] = {}
        for name in names:
            value = getattr(record, name)
            if value is not None:
                protected[name] = self._protector.mask_secrets(value)
        return protected

    def _protection_report(self, outcome: _Outcome) -> set[str]:
        """Advertencias `secret_masked` y categorías de protección del registro superviviente."""
        categories: set[str] = set()
        for name, protected in outcome.protected.items():
            for finding in protected.findings:
                categories.add(f"secret:{finding.category}")
                outcome.issues.append(
                    warning_issue(
                        "secret_masked",
                        outcome.entity,
                        file_role=outcome.raw.file_role,
                        position=outcome.raw.position,
                        source_key=str(outcome.key) if outcome.key else None,
                        field=name,
                        detail=finding.category,
                    )
                )
            personal = self._protector.anonymize_for_external(protected.text)
            categories.update(f"pii:{f.category}" for f in personal.findings if f.kind == "pii")
        return categories

    # --- Etapa final -----------------------------------------------------------------------------

    def _finalize(
        self, tickets: list[_TicketOutcome], children: list[_ChildOutcome]
    ) -> ValidatedBatch:
        survivors_by_ticket: dict[int, list[_ChildOutcome]] = defaultdict(list)
        stored_only: dict[SourceKey, list[_ChildOutcome]] = defaultdict(list)
        for child in children:
            if child.rejected:
                continue
            if child.parent is not None:
                survivors_by_ticket[id(child.parent)].append(child)
            elif child.key is not None:
                stored_only[child.key].append(child)

        validated_tickets = []
        for outcome in tickets:
            if outcome.rejected:
                continue
            own = survivors_by_ticket.get(id(outcome), [])
            validated_tickets.append(self._build_ticket(outcome, own))
        child_only = [self._build_child_only(key, items) for key, items in stored_only.items()]

        issues = list(self._warnings)
        outcomes: list[_Outcome] = [*tickets, *children]
        for item in outcomes:
            issues.extend(item.issues)
        rejected = EntityCounts(
            tickets=sum(1 for t in tickets if t.rejected),
            history=sum(1 for c in children if c.is_history and c.rejected and not c.collapsed),
            resolutions=sum(
                1 for c in children if not c.is_history and c.rejected and not c.collapsed
            ),
        )
        read = EntityCounts(
            len(self._batch.tickets), len(self._batch.history), len(self._batch.resolutions)
        )
        return ValidatedBatch(
            tickets=tuple(validated_tickets),
            child_only=tuple(child_only),
            issues=tuple(issues),
            read=read,
            rejected=rejected,
        )

    def _build_ticket(
        self, outcome: _TicketOutcome, children: list[_ChildOutcome]
    ) -> ValidatedTicket:
        record, key, status = outcome.record, outcome.key, outcome.status
        assert record is not None and key is not None and status is not None
        categories = self._protection_report(outcome)
        history, resolutions, child_categories = self._build_children(children)
        categories |= child_categories
        text = {name: outcome.protected.get(name) for name in TICKET_TEXT_FIELDS}

        def masked(name: str) -> str | None:
            protected = text[name]
            return protected.text if protected else None

        short_description = masked("short_description")
        description = masked("description")
        assert short_description is not None and description is not None
        summary = masked("summary")
        return ValidatedTicket(
            key=key,
            file_role=outcome.raw.file_role,
            position=outcome.raw.position,
            short_description=short_description,
            description=description,
            summary=summary,
            source_status=record.status,
            status=status,
            category=record.category,
            priority=record.priority,
            assignment_group=record.assignment_group,
            opened_at=record.opened_at,
            resolved_at=record.resolved_at,
            closed_at=record.closed_at,
            source_fingerprint=fingerprint(
                {
                    "source_system": key.source_system,
                    "external_id": key.external_id,
                    "short_description": short_description,
                    "description": description,
                    "summary": summary,
                    "source_status": record.status,
                    "status": status.value,
                    "category": record.category,
                    "priority": record.priority,
                    "assignment_group": record.assignment_group,
                    "opened_at": record.opened_at,
                    "resolved_at": record.resolved_at,
                    "closed_at": record.closed_at,
                }
            ),
            protection_categories=tuple(sorted(categories)),
            history=history,
            resolutions=resolutions,
        )

    def _build_child_only(self, key: SourceKey, children: list[_ChildOutcome]) -> ChildOnlyTicket:
        history, resolutions, categories = self._build_children(children)
        return ChildOnlyTicket(key, tuple(sorted(categories)), history, resolutions)

    def _build_children(
        self, children: list[_ChildOutcome]
    ) -> tuple[tuple[ValidatedHistoryEntry, ...], tuple[ValidatedResolution, ...], set[str]]:
        history: list[ValidatedHistoryEntry] = []
        resolutions: list[ValidatedResolution] = []
        categories: set[str] = set()
        for child in children:
            categories |= self._protection_report(child)
            record = child.record
            if isinstance(record, HistoryRecord):
                history.append(self._history_entry(child, record))
            elif isinstance(record, ResolutionRecord):
                resolutions.append(self._resolution(child, record))
        return tuple(history), tuple(resolutions), categories

    def _history_entry(self, child: _ChildOutcome, record: HistoryRecord) -> ValidatedHistoryEntry:
        return ValidatedHistoryEntry(
            position=child.raw.position,
            external_id=record.external_id,
            entry_at=record.entry_at,
            author=record.author,
            entry_type=record.entry_type,
            content=child.protected["content"].text,
            content_hash=self._content_hash(child),
        )

    def _resolution(self, child: _ChildOutcome, record: ResolutionRecord) -> ValidatedResolution:
        def masked(name: str) -> str | None:
            protected = child.protected.get(name)
            return protected.text if protected else None

        solution = masked("solution")
        assert solution is not None
        diagnosis, notes = masked("diagnosis"), masked("notes")
        return ValidatedResolution(
            position=child.raw.position,
            external_id=record.external_id,
            source_ordinal=None if record.external_id is not None else child.ordinal,
            solution_text=solution,
            diagnosis=diagnosis,
            notes=notes,
            resolved_at_source=record.resolved_at,
            resolved_by_source=record.resolved_by,
            source_validation_status=record.source_validation_status,
            content_hash=fingerprint(
                {
                    "solution": solution,
                    "diagnosis": diagnosis,
                    "notes": notes,
                    "resolved_at": record.resolved_at,
                    "resolved_by": record.resolved_by,
                    "source_validation_status": record.source_validation_status,
                }
            ),
        )
