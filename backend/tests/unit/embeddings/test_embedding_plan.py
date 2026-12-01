from dataclasses import replace

import pytest
from sqlalchemy.orm import sessionmaker

from incident_assistant.embeddings.chunker import Chunker
from incident_assistant.embeddings.models import IndexableTicket, StoredUnit, UnitAction
from incident_assistant.embeddings.repository import IndexRepository
from incident_assistant.embeddings.service import EmbeddingService
from incident_assistant.embeddings.units import text_hash
from incident_assistant.protection.protector import DataProtector, ProtectedText
from tests.support.builders import FICTITIOUS_PII
from tests.support.fake_embedding_provider import FakeEmbeddingProvider

pytestmark = pytest.mark.req("FR-024", "FR-029", "FR-030")

DESCRIPTION = "El usuario no puede abrir Outlook tras actualizar Office."
SUMMARY = "Outlook no abre tras la actualizacion."


class EmptyingProtector(DataProtector):
    def anonymize_for_external(self, text: str) -> ProtectedText:
        return ProtectedText("  ", ())


def build_service(
    provider: FakeEmbeddingProvider | None = None, protector: DataProtector | None = None
) -> EmbeddingService:
    return EmbeddingService(
        repository=IndexRepository(),
        session_factory=sessionmaker(),
        protector=protector or DataProtector(),
        chunker=Chunker(),
        provider=provider or FakeEmbeddingProvider(),  # type: ignore[arg-type]
        batch_size=64,
    )


def indexed(
    raw_text: str, *, model: str = "fake:deterministic@1536", chunker: str = "v1"
) -> StoredUnit:
    protected = DataProtector().anonymize_for_external(raw_text).text
    return StoredUnit(
        source_text_hash=text_hash(protected),
        status="indexed",
        embedding_model=model,
        chunker_version=chunker,
    )


def ticket(**overrides: object) -> IndexableTicket:
    base = IndexableTicket(
        ticket_id=1,
        source_key="demo:INC1",
        description=DESCRIPTION,
        summary=None,
        eligible=True,
        stored={},
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def actions(plan: object) -> dict[str, UnitAction]:
    return {unit.unit_type: unit.action for unit in plan.units}  # type: ignore[attr-defined]


def test_eligible_ticket_without_index_plans_its_description() -> None:
    plan = build_service().plan_ticket(ticket())

    assert actions(plan) == {"description": UnitAction.EMBED, "summary": UnitAction.SKIP}
    assert plan.would_embed


def test_summary_is_a_second_unit_only_when_the_source_has_one() -> None:
    plan = build_service().plan_ticket(ticket(summary=SUMMARY))

    assert actions(plan) == {"description": UnitAction.EMBED, "summary": UnitAction.EMBED}


def test_only_description_and_summary_units_exist() -> None:
    plan = build_service().plan_ticket(ticket(summary=SUMMARY))

    assert {unit.unit_type for unit in plan.units} == {"description", "summary"}


def test_not_eligible_ticket_without_index_plans_nothing() -> None:
    plan = build_service().plan_ticket(ticket(eligible=False, summary=SUMMARY))

    assert set(actions(plan).values()) == {UnitAction.SKIP}
    assert not plan.would_embed


def test_unchanged_text_model_and_chunker_reuse_the_embeddings() -> None:
    stored = {"description": indexed(DESCRIPTION), "summary": indexed(SUMMARY)}

    plan = build_service().plan_ticket(ticket(summary=SUMMARY, stored=stored))

    assert set(actions(plan).values()) == {UnitAction.REUSE}
    assert not plan.would_embed


def test_changed_description_regenerates_only_that_unit() -> None:
    stored = {"description": indexed("Texto anterior distinto."), "summary": indexed(SUMMARY)}

    plan = build_service().plan_ticket(ticket(summary=SUMMARY, stored=stored))

    assert actions(plan) == {"description": UnitAction.EMBED, "summary": UnitAction.REUSE}


@pytest.mark.parametrize(
    ("model", "chunker"),
    [("openai:text-embedding-3-small@1536", "v1"), ("fake:deterministic@1536", "v0")],
    ids=["model-changed", "chunker-changed"],
)
def test_model_or_chunker_changes_regenerate_the_unit(model: str, chunker: str) -> None:
    stored = {"description": indexed(DESCRIPTION, model=model, chunker=chunker)}

    plan = build_service().plan_ticket(ticket(stored=stored))

    assert actions(plan)["description"] is UnitAction.EMBED


@pytest.mark.parametrize("status", ["pending", "failed", "empty"])
def test_units_that_are_not_indexed_are_generated(status: str) -> None:
    stored = {"description": replace(indexed(DESCRIPTION), status=status)}

    plan = build_service().plan_ticket(ticket(stored=stored))

    assert actions(plan)["description"] is UnitAction.EMBED


def test_text_that_is_empty_after_protection_is_marked_empty_with_a_warning() -> None:
    plan = build_service(protector=EmptyingProtector()).plan_ticket(ticket())

    description = plan.units[0]
    assert description.action is UnitAction.MARK_EMPTY
    assert description.empty_after_protection
    assert not plan.would_embed


def test_blank_summary_creates_no_unit() -> None:
    plan = build_service().plan_ticket(ticket(summary="   "))

    assert actions(plan)["summary"] is UnitAction.SKIP


def test_removed_summary_empties_its_stored_unit() -> None:
    stored = {"description": indexed(DESCRIPTION), "summary": indexed(SUMMARY)}

    plan = build_service().plan_ticket(ticket(summary=None, stored=stored))

    assert actions(plan) == {"description": UnitAction.REUSE, "summary": UnitAction.MARK_EMPTY}


def test_already_empty_summary_is_left_alone() -> None:
    stored = {
        "description": indexed(DESCRIPTION),
        "summary": StoredUnit(None, "empty", None, None),
    }

    plan = build_service().plan_ticket(ticket(summary=None, stored=stored))

    assert actions(plan)["summary"] is UnitAction.SKIP


def test_not_eligible_ticket_with_unchanged_text_keeps_its_chunks() -> None:
    stored = {"description": indexed(DESCRIPTION)}

    plan = build_service().plan_ticket(ticket(eligible=False, stored=stored))

    assert actions(plan)["description"] is UnitAction.KEEP
    assert not plan.would_embed


def test_not_eligible_ticket_with_changed_text_invalidates_without_generating() -> None:
    stored = {"description": indexed("Texto anterior distinto.")}

    plan = build_service().plan_ticket(ticket(eligible=False, stored=stored))

    unit = plan.units[0]
    assert unit.action is UnitAction.INVALIDATE
    assert unit.source_text_hash == text_hash(DESCRIPTION)
    assert not plan.would_embed


def test_planning_is_pure_and_never_calls_the_provider() -> None:
    provider = FakeEmbeddingProvider()
    service = build_service(provider)

    service.plan_ticket(ticket(summary=SUMMARY))

    assert provider.calls == []


def test_planned_text_is_the_protected_text() -> None:
    email = FICTITIOUS_PII["email"]

    plan = build_service().plan_ticket(ticket(description=f"Contactar con {email} por el fallo."))

    unit = plan.units[0]
    assert unit.text is not None
    assert email not in unit.text
    assert unit.source_text_hash == text_hash(unit.text)
