"""Planificación de cambios por ticket, sin escrituras (R-10; FR-007, FR-008, FR-012, FR-014b).

`ImportPlanner` compara cada ticket validado con su estado almacenado, que obtiene a través del
puerto `StoredStateReader`, y decide qué crear, actualizar u omitir. Es la única lógica de decisión:
la comparten la importación real (`ImportApplier`) y, más adelante, el dry-run, por lo que sus
recuentos coinciden por construcción.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.embeddings.models import IndexableTicket
from incident_assistant.ingestion.records import SourceKey
from incident_assistant.ingestion.validation import (
    ChildOnlyTicket,
    ValidatedBatch,
    ValidatedHistoryEntry,
    ValidatedResolution,
    ValidatedTicket,
)


class TicketAction(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    UNCHANGED = "unchanged"


class ChildAction(StrEnum):
    ADD = "add"
    UPDATE = "update"
    UNCHANGED = "unchanged"


class ResolutionAction(StrEnum):
    CREATE = "create"
    NEW_VERSION = "new_version"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class StoredJournalEntry:
    id: int
    external_id: str | None
    entry_at: datetime
    author: str | None
    entry_type: str | None
    content_hash: str


@dataclass(frozen=True)
class StoredResolution:
    """Resolución importada con su versión vigente (las confirmadas por técnico no se cargan)."""

    id: int
    external_id: str | None
    source_ordinal: int | None
    current_version_no: int
    current_content_hash: str


@dataclass(frozen=True)
class StoredTicketState:
    id: int
    source_fingerprint: str
    is_search_eligible: bool
    protection_categories: tuple[str, ...]
    journal: tuple[StoredJournalEntry, ...]
    resolutions: tuple[StoredResolution, ...]


class StoredStateReader(Protocol):
    """Puerto de solo lectura sobre el estado almacenado (implementado por los repositorios)."""

    def existing_ticket_keys(self, keys: Collection[SourceKey]) -> set[SourceKey]: ...

    def load_ticket_states(
        self, keys: Collection[SourceKey]
    ) -> Mapping[SourceKey, StoredTicketState]: ...

    def has_technician_confirmed(self, ticket_id: int) -> bool: ...


@dataclass(frozen=True)
class JournalPlan:
    entry: ValidatedHistoryEntry
    action: ChildAction
    stored_id: int | None


@dataclass(frozen=True)
class ResolutionPlan:
    resolution: ValidatedResolution
    action: ResolutionAction
    stored_id: int | None
    version_no: int  # versión vigente resultante (1 al crear; n+1 con nueva versión)


@dataclass(frozen=True)
class PlanCounts:
    tickets_created: int = 0
    tickets_updated: int = 0
    tickets_unchanged: int = 0
    history_added: int = 0
    history_updated: int = 0
    history_unchanged: int = 0
    resolutions_created: int = 0
    resolutions_new_versions: int = 0
    resolutions_unchanged: int = 0
    became_eligible: int = 0
    became_ineligible: int = 0


@dataclass(frozen=True)
class TicketPlan:
    """Cambios previstos de un ticket. `ticket` es `None` si el lote solo trae sus hijos."""

    key: SourceKey
    action: TicketAction
    stored_id: int | None
    ticket: ValidatedTicket | None
    ticket_fields_changed: bool
    is_search_eligible: bool | None  # `None`: no se reevalúa (el ticket no viene en el lote)
    eligibility_changed: bool
    was_eligible: bool
    protection_categories: tuple[str, ...]
    protection_changed: bool
    journal: tuple[JournalPlan, ...]
    resolutions: tuple[ResolutionPlan, ...]

    @property
    def data_protection_applied(self) -> bool:
        return bool(self.protection_categories)

    @property
    def has_child_changes(self) -> bool:
        return any(j.action is not ChildAction.UNCHANGED for j in self.journal) or any(
            r.action is not ResolutionAction.UNCHANGED for r in self.resolutions
        )

    @property
    def write_ticket_row(self) -> bool:
        """Si hay que reescribir los campos de la fila del ticket (alta o cambio propio)."""
        return (
            self.action is TicketAction.CREATE
            or self.ticket_fields_changed
            or self.eligibility_changed
            or self.protection_changed
        )


def count_plans(plans: Iterable[TicketPlan]) -> PlanCounts:
    counts = {name: 0 for name in PlanCounts.__dataclass_fields__}
    for plan in plans:
        counts[f"tickets_{_TICKET_COUNTER[plan.action]}"] += 1
        for entry in plan.journal:
            counts[f"history_{_HISTORY_COUNTER[entry.action]}"] += 1
        for resolution in plan.resolutions:
            counts[f"resolutions_{_RESOLUTION_COUNTER[resolution.action]}"] += 1
        if plan.eligibility_changed:
            counts["became_eligible" if plan.is_search_eligible else "became_ineligible"] += 1
    return PlanCounts(**counts)


_TICKET_COUNTER = {
    TicketAction.CREATE: "created",
    TicketAction.UPDATE: "updated",
    TicketAction.UNCHANGED: "unchanged",
}
_HISTORY_COUNTER = {
    ChildAction.ADD: "added",
    ChildAction.UPDATE: "updated",
    ChildAction.UNCHANGED: "unchanged",
}
_RESOLUTION_COUNTER = {
    ResolutionAction.CREATE: "created",
    ResolutionAction.NEW_VERSION: "new_versions",
    ResolutionAction.UNCHANGED: "unchanged",
}


@dataclass(frozen=True)
class ImportPlan:
    tickets: tuple[TicketPlan, ...]

    @property
    def counts(self) -> PlanCounts:
        return count_plans(self.tickets)

    @property
    def has_writes(self) -> bool:
        return any(plan.action is not TicketAction.UNCHANGED for plan in self.tickets)

    @property
    def index_candidates(self) -> tuple[IndexableTicket, ...]:
        """Estado resultante de los tickets creados o actualizados, para predecir la indexación.

        Los tickets sin cambios no se incluyen: su texto y su elegibilidad no varían, así que solo
        pueden tener indexaciones pendientes de ejecuciones anteriores.
        """
        return tuple(
            IndexableTicket(
                ticket_id=plan.stored_id,
                source_key=str(plan.key),
                description=plan.ticket.description,
                summary=plan.ticket.summary,
                eligible=bool(plan.is_search_eligible),
            )
            for plan in self.tickets
            if plan.ticket is not None and plan.action is not TicketAction.UNCHANGED
        )


def _journal_matches(entry: ValidatedHistoryEntry, stored: StoredJournalEntry) -> bool:
    return (
        entry.entry_at == stored.entry_at
        and entry.author == stored.author
        and entry.entry_type == stored.entry_type
        and entry.content_hash == stored.content_hash
    )


class ImportPlanner:
    def __init__(self, eligibility: EligibilityPolicy, stored_state: StoredStateReader) -> None:
        self._eligibility = eligibility
        self._stored = stored_state

    def plan(self, batch: ValidatedBatch) -> ImportPlan:
        keys = [ticket.key for ticket in batch.tickets] + [c.key for c in batch.child_only]
        states = self._stored.load_ticket_states(keys) if keys else {}
        plans = [self._plan_ticket(ticket, states.get(ticket.key)) for ticket in batch.tickets]
        plans += [self._plan_child_only(child, states[child.key]) for child in batch.child_only]
        return ImportPlan(tuple(plans))

    def _plan_ticket(self, ticket: ValidatedTicket, state: StoredTicketState | None) -> TicketPlan:
        stored_id = state.id if state else None
        confirmed = (
            self._stored.has_technician_confirmed(stored_id) if stored_id is not None else False
        )
        eligible = self._eligibility.is_eligible(
            status=ticket.status,
            description=ticket.description,
            has_technician_confirmed_resolution=confirmed,
        )
        was_eligible = state.is_search_eligible if state else False
        # La protección es acumulativa: una categoría detectada antes no se pierde al reimportar.
        categories = tuple(
            sorted(
                set(ticket.protection_categories)
                | set(state.protection_categories if state else ())
            )
        )
        journal = self._plan_journal(ticket.history, state)
        resolutions = self._plan_resolutions(ticket.resolutions, state)
        fields_changed = state is not None and state.source_fingerprint != ticket.source_fingerprint
        eligibility_changed = eligible != was_eligible
        protection_changed = state is not None and categories != state.protection_categories
        has_changes = (
            state is None
            or fields_changed
            or eligibility_changed
            or protection_changed
            or any(j.action is not ChildAction.UNCHANGED for j in journal)
            or any(r.action is not ResolutionAction.UNCHANGED for r in resolutions)
        )
        action = (
            TicketAction.CREATE
            if state is None
            else TicketAction.UPDATE
            if has_changes
            else TicketAction.UNCHANGED
        )
        return TicketPlan(
            key=ticket.key,
            action=action,
            stored_id=stored_id,
            ticket=ticket,
            ticket_fields_changed=fields_changed,
            is_search_eligible=eligible,
            eligibility_changed=eligibility_changed,
            was_eligible=was_eligible,
            protection_categories=categories,
            protection_changed=protection_changed,
            journal=journal,
            resolutions=resolutions,
        )

    def _plan_child_only(self, child: ChildOnlyTicket, state: StoredTicketState) -> TicketPlan:
        categories = tuple(
            sorted(set(child.protection_categories) | set(state.protection_categories))
        )
        journal = self._plan_journal(child.history, state)
        resolutions = self._plan_resolutions(child.resolutions, state)
        protection_changed = categories != state.protection_categories
        has_changes = (
            protection_changed
            or any(j.action is not ChildAction.UNCHANGED for j in journal)
            or any(r.action is not ResolutionAction.UNCHANGED for r in resolutions)
        )
        return TicketPlan(
            key=child.key,
            action=TicketAction.UPDATE if has_changes else TicketAction.UNCHANGED,
            stored_id=state.id,
            ticket=None,
            ticket_fields_changed=False,
            is_search_eligible=None,
            eligibility_changed=False,
            was_eligible=state.is_search_eligible,
            protection_categories=categories,
            protection_changed=protection_changed,
            journal=journal,
            resolutions=resolutions,
        )

    def _plan_journal(
        self, entries: tuple[ValidatedHistoryEntry, ...], state: StoredTicketState | None
    ) -> tuple[JournalPlan, ...]:
        stored = state.journal if state else ()
        by_external_id = {s.external_id: s for s in stored if s.external_id is not None}
        without_id = [s for s in stored if s.external_id is None]
        plans = []
        for entry in entries:
            if entry.external_id is not None:
                match = by_external_id.get(entry.external_id)
                if match is None:
                    plans.append(JournalPlan(entry, ChildAction.ADD, None))
                elif _journal_matches(entry, match):
                    plans.append(JournalPlan(entry, ChildAction.UNCHANGED, match.id))
                else:
                    plans.append(JournalPlan(entry, ChildAction.UPDATE, match.id))
                continue
            same = next((s for s in without_id if _journal_matches(entry, s)), None)
            if same is None:
                plans.append(JournalPlan(entry, ChildAction.ADD, None))
            else:
                plans.append(JournalPlan(entry, ChildAction.UNCHANGED, same.id))
        return tuple(plans)

    def _plan_resolutions(
        self, resolutions: tuple[ValidatedResolution, ...], state: StoredTicketState | None
    ) -> tuple[ResolutionPlan, ...]:
        stored = state.resolutions if state else ()
        by_external_id = {s.external_id: s for s in stored if s.external_id is not None}
        by_ordinal = {s.source_ordinal: s for s in stored if s.external_id is None}
        plans = []
        for resolution in resolutions:
            match = (
                by_external_id.get(resolution.external_id)
                if resolution.external_id is not None
                else by_ordinal.get(resolution.source_ordinal)
            )
            if match is None:
                plans.append(ResolutionPlan(resolution, ResolutionAction.CREATE, None, 1))
            elif match.current_content_hash == resolution.content_hash:
                plans.append(
                    ResolutionPlan(
                        resolution, ResolutionAction.UNCHANGED, match.id, match.current_version_no
                    )
                )
            else:
                plans.append(
                    ResolutionPlan(
                        resolution,
                        ResolutionAction.NEW_VERSION,
                        match.id,
                        match.current_version_no + 1,
                    )
                )
        return tuple(plans)
