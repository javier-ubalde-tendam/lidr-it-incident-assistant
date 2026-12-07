"""`ApprovalService` con PostgreSQL real (T034; data-model §5 «Decisión»; FR-030–FR-032).

Los análisis se siembran en la base de datos; no hay proveedores de IA ni mocks. Cubre aprobación,
modificación y rechazo, la validación contra el catálogo vigente (también al aprobar), la
normalización `btrim`, la observación obligatoria, el enmascarado de secretos, la autoría, la
instantánea de la propuesta, la unicidad (doble envío y concurrencia) y la no escritura sobre el
ticket y el análisis.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from incident_assistant.approvals.service import (
    DecisionAlreadyExists,
    InvalidDecision,
    NoValidProposal,
)
from incident_assistant.bootstrap import AppDependencies
from incident_assistant.orchestration.queries import AnalysisNotFound
from incident_assistant.tickets.views import UserRef
from tests.support.auth import create_user
from tests.support.db_snapshot import take_snapshot
from tests.support.decision_seed import (
    OTHER_TEAM,
    PROPOSED_TEAM,
    SeededDecisionTarget,
    seed_catalog_teams,
    seed_decision_target,
)

pytestmark = pytest.mark.req("002:FR-030", "002:FR-031", "002:FR-032", "AC-03", "MVP-08", "D-06")
SECRET = "password=Sup3rS3cretValue!"


@pytest.fixture
def author(deps: AppDependencies) -> UserRef:
    return UserRef(create_user(deps), "Ana Técnica")


@pytest.fixture
def target(deps: AppDependencies, author: UserRef) -> SeededDecisionTarget:
    seed_catalog_teams(deps)
    return seed_decision_target(deps, author.id)


def invalid(error: pytest.ExceptionInfo[InvalidDecision]) -> tuple[str, str]:
    return error.value.field, error.value.code


def test_approve_keeps_the_proposed_team_and_snapshots_the_proposal(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    view = deps.approval_service.decide(target.analysis_id, "approved", author=author)

    assert (view.decision, view.final_team, view.comment) == ("approved", PROPOSED_TEAM, None)
    assert (view.proposed_team, view.proposed_category, view.proposed_priority) == (
        PROPOSED_TEAM,
        "Red",
        "2 - High",
    )
    assert view.decided_by == author and view.ticket_id == target.ticket_id
    assert deps.approval_service.get_for_analysis(target.analysis_id) == view


def test_approve_accepts_the_proposed_team_explicitly_and_with_outer_spaces(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    view = deps.approval_service.decide(
        target.analysis_id,
        "approved",
        author=author,
        final_team=f"  {PROPOSED_TEAM} ",
        comment="ok",
    )

    assert view.final_team == PROPOSED_TEAM and view.comment == "ok"


def test_modify_stores_the_other_team_and_the_original_proposal(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    view = deps.approval_service.decide(
        target.analysis_id,
        "modified",
        author=author,
        final_team=f" {OTHER_TEAM} ",
        comment="Lo valida primero Service Desk.",
    )

    assert (view.decision, view.final_team) == ("modified", OTHER_TEAM)
    assert view.proposed_team == PROPOSED_TEAM
    assert view.comment == "Lo valida primero Service Desk."


def test_reject_has_no_final_team_and_requires_a_comment(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    view = deps.approval_service.decide(
        target.analysis_id, "rejected", author=author, comment="La propuesta no procede."
    )

    assert (view.decision, view.final_team, view.proposed_team) == (
        "rejected",
        None,
        PROPOSED_TEAM,
    )


@pytest.mark.parametrize("comment", [None, "", "   ", " \n\t "])
@pytest.mark.parametrize("decision", ["modified", "rejected"])
def test_modify_and_reject_require_a_non_blank_comment(
    deps: AppDependencies,
    author: UserRef,
    target: SeededDecisionTarget,
    decision: str,
    comment: str | None,
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id,
            decision,
            author=author,
            final_team=OTHER_TEAM if decision == "modified" else None,
            comment=comment,
        )

    assert invalid(error) == ("comment", "required")
    assert deps.approval_service.get_for_analysis(target.analysis_id) is None


def test_modified_team_must_differ_from_the_proposal_after_btrim(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id,
            "modified",
            author=author,
            final_team=f"  {PROPOSED_TEAM}  ",
            comment="x",
        )

    assert invalid(error) == ("final_team", "must_differ_from_proposal")


def test_variants_of_writing_are_not_merged(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    """Sin equivalencias adicionales a `btrim` (R-12): mayúsculas/minúsculas son otro equipo."""
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id,
            "modified",
            author=author,
            final_team=OTHER_TEAM.upper(),
            comment="x",
        )

    assert invalid(error) == ("final_team", "team_not_in_catalog")


@pytest.mark.parametrize("final_team", [None, "", "   "])
def test_modify_requires_a_final_team(
    deps: AppDependencies,
    author: UserRef,
    target: SeededDecisionTarget,
    final_team: str | None,
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id, "modified", author=author, final_team=final_team, comment="x"
        )

    assert invalid(error) == ("final_team", "required")


def test_approve_requires_the_final_team_to_match_the_proposal_when_given(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id, "approved", author=author, final_team=OTHER_TEAM
        )

    assert invalid(error) == ("final_team", "must_match_proposal")


def test_reject_does_not_accept_a_final_team(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id, "rejected", author=author, final_team=OTHER_TEAM, comment="x"
        )

    assert invalid(error) == ("final_team", "not_allowed")


def test_modified_team_must_be_in_the_current_catalog(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id,
            "modified",
            author=author,
            final_team="Equipo inexistente",
            comment="x",
        )

    assert invalid(error) == ("final_team", "team_not_in_catalog")


def test_approval_is_rejected_when_the_proposed_team_left_the_catalog(
    deps: AppDependencies, author: UserRef
) -> None:
    seed_catalog_teams(deps, (OTHER_TEAM,))
    stale = seed_decision_target(deps, author.id, team="Equipo retirado")

    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(stale.analysis_id, "approved", author=author)

    assert invalid(error) == ("final_team", "team_not_in_catalog")
    assert deps.approval_service.get_for_analysis(stale.analysis_id) is None


def test_rejection_does_not_need_the_proposed_team_to_be_in_the_catalog(
    deps: AppDependencies, author: UserRef
) -> None:
    seed_catalog_teams(deps, (OTHER_TEAM,))
    stale = seed_decision_target(deps, author.id, team="Equipo retirado")

    view = deps.approval_service.decide(
        stale.analysis_id, "rejected", author=author, comment="Equipo ya inexistente."
    )

    assert view.proposed_team == "Equipo retirado" and view.final_team is None


def test_an_analysis_without_a_valid_proposal_cannot_be_decided(
    deps: AppDependencies, author: UserRef
) -> None:
    seed_catalog_teams(deps)
    failed = seed_decision_target(deps, author.id, valid_proposal=False)

    with pytest.raises(NoValidProposal):
        deps.approval_service.decide(failed.analysis_id, "rejected", author=author, comment="x")


def test_unknown_analysis_and_unknown_decision(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(AnalysisNotFound):
        deps.approval_service.decide(999_999, "approved", author=author)
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(target.analysis_id, "deleted", author=author)

    assert invalid(error) == ("decision", "invalid_choice")


def test_comment_is_limited_to_2000_characters(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    with pytest.raises(InvalidDecision) as error:
        deps.approval_service.decide(
            target.analysis_id, "rejected", author=author, comment="x" * 2001
        )
    assert invalid(error) == ("comment", "too_long")

    view = deps.approval_service.decide(
        target.analysis_id, "rejected", author=author, comment="x" * 2000
    )
    assert view.comment is not None and len(view.comment) == 2000


def test_secrets_in_the_comment_are_masked_before_persisting(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    view = deps.approval_service.decide(
        target.analysis_id, "rejected", author=author, comment=f"Revisar. {SECRET}"
    )

    assert view.comment is not None and "Sup3rS3cretValue" not in view.comment
    with deps.session_factory() as session:
        stored = session.execute(text("SELECT comment FROM approval_decisions")).scalar_one()
    assert stored == view.comment


def test_a_second_decision_is_rejected_and_names_the_first(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    first = deps.approval_service.decide(target.analysis_id, "approved", author=author)

    with pytest.raises(DecisionAlreadyExists) as error:
        deps.approval_service.decide(
            target.analysis_id, "rejected", author=author, comment="Cambio de opinión."
        )

    assert error.value.decision_id == first.id
    assert deps.approval_service.get_for_analysis(target.analysis_id) == first


def test_concurrent_submissions_store_exactly_one_decision(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    def attempt(_: int) -> str:
        try:
            deps.approval_service.decide(target.analysis_id, "approved", author=author)
        except DecisionAlreadyExists:
            return "duplicate"
        return "created"

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(attempt, range(6)))

    assert outcomes.count("created") == 1
    assert outcomes.count("duplicate") == 5
    with deps.session_factory() as session:
        count = session.execute(text("SELECT count(*) FROM approval_decisions")).scalar_one()
    assert count == 1


def test_a_new_analysis_of_the_same_ticket_can_be_decided_again(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    from tests.support.decision_seed import add_analysis

    deps.approval_service.decide(target.analysis_id, "approved", author=author)
    newer = add_analysis(deps, author.id, target.ticket_id)

    view = deps.approval_service.decide(
        newer, "rejected", author=author, comment="El nuevo análisis no sirve."
    )

    assert view.analysis_id == newer and view.ticket_id == target.ticket_id


def test_deciding_only_writes_approval_decisions(
    deps: AppDependencies, author: UserRef, target: SeededDecisionTarget
) -> None:
    before = take_snapshot(deps.engine)

    deps.approval_service.decide(
        target.analysis_id, "modified", author=author, final_team=OTHER_TEAM, comment="Motivo"
    )

    after = take_snapshot(deps.engine)
    changed = before.diff(after)
    assert changed and all("approval_decisions" in name for name in changed), changed
