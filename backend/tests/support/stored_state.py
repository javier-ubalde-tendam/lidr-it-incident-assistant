"""Doble en memoria del puerto `StoredStateReader` para tests del planificador y del informe."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from incident_assistant.ingestion.planner import (
    ImportPlan,
    StoredJournalEntry,
    StoredResolution,
    StoredTicketState,
)
from incident_assistant.ingestion.records import SourceKey


@dataclass
class InMemoryStoredState:
    """Doble en memoria del puerto `StoredStateReader`: el planificador no escribe en ninguna BD."""

    states: dict[SourceKey, StoredTicketState] = field(default_factory=dict)
    confirmed_ids: set[int] = field(default_factory=set)
    confirmed_lookups: list[int] = field(default_factory=list)

    def existing_ticket_keys(self, keys: Collection[SourceKey]) -> set[SourceKey]:
        return {key for key in keys if key in self.states}

    def load_ticket_states(
        self, keys: Collection[SourceKey]
    ) -> Mapping[SourceKey, StoredTicketState]:
        return {key: self.states[key] for key in keys if key in self.states}

    def has_technician_confirmed(self, ticket_id: int) -> bool:
        self.confirmed_lookups.append(ticket_id)
        return ticket_id in self.confirmed_ids

    def store(self, plan: ImportPlan) -> None:
        """Emula la persistencia del plan para poder replanificar contra el estado resultante."""
        for item in plan.tickets:
            previous = self.states.get(item.key)
            ticket_id = item.stored_id or len(self.states) + 1
            journal = list(previous.journal) if previous else []
            for entry in item.journal:
                stored = StoredJournalEntry(
                    id=entry.stored_id or len(journal) + 1,
                    external_id=entry.entry.external_id,
                    entry_at=entry.entry.entry_at,
                    author=entry.entry.author,
                    entry_type=entry.entry.entry_type,
                    content_hash=entry.entry.content_hash,
                )
                journal = [j for j in journal if j.id != stored.id] + [stored]
            resolutions = list(previous.resolutions) if previous else []
            for resolution in item.resolutions:
                stored_resolution = StoredResolution(
                    id=resolution.stored_id or len(resolutions) + 1,
                    external_id=resolution.resolution.external_id,
                    source_ordinal=resolution.resolution.source_ordinal,
                    current_version_no=resolution.version_no,
                    current_content_hash=resolution.resolution.content_hash,
                )
                resolutions = [r for r in resolutions if r.id != stored_resolution.id] + [
                    stored_resolution
                ]
            fingerprint = (
                item.ticket.source_fingerprint if item.ticket else previous.source_fingerprint
            )
            eligible = (
                item.is_search_eligible
                if item.is_search_eligible is not None
                else previous.is_search_eligible
            )
            self.states[item.key] = StoredTicketState(
                id=ticket_id,
                source_fingerprint=fingerprint,
                is_search_eligible=eligible,
                protection_categories=item.protection_categories,
                journal=tuple(journal),
                resolutions=tuple(resolutions),
            )
