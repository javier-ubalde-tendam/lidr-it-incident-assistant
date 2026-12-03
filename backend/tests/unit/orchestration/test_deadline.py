"""`Deadline`: presupuesto temporal único de una etapa (T017; R-05, FR-009, FR-043).

Reloj simulado y determinista: ninguna operación se inicia con un timeout mayor que el tiempo
restante, que es el mínimo entre el plazo de la etapa y el global.
"""

import pytest

from incident_assistant.orchestration.deadline import Deadline

pytestmark = pytest.mark.req("002:FR-009", "002:FR-043", "002:R-05", "002:R-23")


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> Clock:
    return Clock()


def test_a_new_analysis_deadline_has_the_whole_global_budget(clock: Clock) -> None:
    deadline = Deadline.start(120, clock=clock)

    assert deadline.remaining() == 120
    assert deadline.global_remaining() == 120
    assert not deadline.expired


def test_the_remaining_time_decreases_with_the_clock_and_never_goes_negative(clock: Clock) -> None:
    deadline = Deadline.start(120, clock=clock)

    clock.advance(30)
    assert deadline.remaining() == 90
    clock.advance(500)
    assert deadline.remaining() == 0
    assert deadline.expired and deadline.global_expired


def test_a_stage_deadline_is_the_minimum_of_the_stage_and_global_budgets(clock: Clock) -> None:
    analysis = Deadline.start(120, clock=clock)

    triage = analysis.stage(45)

    assert triage.remaining() == 45
    assert triage.global_remaining() == 120


def test_the_global_deadline_caps_a_later_stage(clock: Clock) -> None:
    analysis = Deadline.start(120, clock=clock)
    clock.advance(70)

    investigator = analysis.stage(75)

    assert investigator.remaining() == 50
    assert investigator.global_remaining() == 50


def test_a_stage_expires_before_the_global_deadline_when_its_own_budget_runs_out(
    clock: Clock,
) -> None:
    stage = Deadline.start(120, clock=clock).stage(45)

    clock.advance(46)

    assert stage.expired and not stage.global_expired
    assert stage.global_remaining() == 74


def test_the_stage_clock_starts_when_the_stage_is_created(clock: Clock) -> None:
    analysis = Deadline.start(120, clock=clock)
    clock.advance(20)
    stage = analysis.stage(45)
    clock.advance(10)

    assert stage.remaining() == 35
    assert analysis.remaining() == 90


def test_an_operation_needs_the_whole_timeout_as_prior_budget(clock: Clock) -> None:
    stage = Deadline.start(120, clock=clock).stage(45)
    clock.advance(36)

    assert stage.remaining() == 9
    assert not stage.has_budget(10)  # embedding de agentes: AGENT_EMBEDDING_TIMEOUT_SECONDS
    assert stage.has_budget(9)
    assert stage.has_budget(5)  # TOOL_DB_TIMEOUT_SECONDS


def test_an_expired_deadline_has_no_budget_for_anything(clock: Clock) -> None:
    stage = Deadline.start(10, clock=clock)
    clock.advance(10)

    assert not stage.has_budget(0.001)


def test_the_timeout_of_an_operation_is_capped_by_the_remaining_time(clock: Clock) -> None:
    stage = Deadline.start(120, clock=clock).stage(45)

    assert stage.bound(30) == 30  # llamada LLM: LLM_TIMEOUT_SECONDS
    clock.advance(25)
    assert stage.bound(30) == 20
    clock.advance(25)
    assert stage.bound(30) == 0


def test_a_nested_stage_never_outlives_its_parent(clock: Clock) -> None:
    parent = Deadline.start(100, clock=clock).stage(40)
    clock.advance(30)

    child = parent.stage(75)

    assert child.remaining() == 10


@pytest.mark.parametrize("seconds", [0, -1])
def test_budgets_must_be_positive(clock: Clock, seconds: float) -> None:
    with pytest.raises(ValueError, match="positivo"):
        Deadline.start(seconds, clock=clock)
    with pytest.raises(ValueError, match="positivo"):
        Deadline.start(10, clock=clock).stage(seconds)


def test_the_default_clock_is_monotonic() -> None:
    deadline = Deadline.start(60)

    assert 0 < deadline.remaining() <= 60
