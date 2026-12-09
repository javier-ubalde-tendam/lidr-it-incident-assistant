"""Revisión humana reproducible del juez (T051; D-08): muestreo, tamaños, plantilla y acuerdo."""

import json
from pathlib import Path

import pytest
from evals.assistant.human_review import (
    PopulationClaim,
    agreement,
    build_template,
    cohen_kappa,
    resolve_case_row,
    sample_size,
    stratified_sample,
    write_template,
)

pytestmark = pytest.mark.req("FR-045", "RA-05")


def population(n_a: int, n_b: int) -> list[PopulationClaim]:
    claims = [
        PopulationClaim(f"{i}:step:0", f"c{i}", "investigator", "relevant_with_resolutions")
        for i in range(n_a)
    ]
    claims += [
        PopulationClaim(
            f"{1000 + i}:cause:0", f"d{i}", "investigator", "relevant_without_resolutions"
        )
        for i in range(n_b)
    ]
    return claims


@pytest.mark.parametrize(
    ("judged", "expected"),
    [(0, 0), (10, 10), (29, 29), (30, 30), (100, 30), (150, 30), (151, 31), (200, 40)],
)
def test_sample_size_is_max_of_20_percent_and_30_or_all(judged: int, expected: int) -> None:
    assert sample_size(judged) == expected


def test_sample_is_reproducible_with_the_seed_and_stratified() -> None:
    claims = population(120, 40)

    first = stratified_sample(claims, seed=2026)
    again = stratified_sample(list(reversed(claims)), seed=2026)
    other = stratified_sample(claims, seed=7)

    assert [c.claim_id for c in first] == [c.claim_id for c in again]
    assert [c.claim_id for c in first] != [c.claim_id for c in other]
    assert len(first) == 32  # máx(20 % de 160, 30)
    by_situation = {
        s: sum(1 for c in first if c.situation == s)
        for s in ("relevant_with_resolutions", "relevant_without_resolutions")
    }
    assert by_situation == {"relevant_with_resolutions": 24, "relevant_without_resolutions": 8}
    assert len({c.claim_id for c in first}) == len(first)


def test_small_population_is_reviewed_entirely() -> None:
    claims = population(5, 3)

    assert {c.claim_id for c in stratified_sample(claims, seed=1)} == {c.claim_id for c in claims}


def test_template_contains_ids_but_no_text_nor_judge_verdict(tmp_path: Path) -> None:
    sample = stratified_sample(population(3, 2), seed=11)

    template = build_template("run123", sample, seed=11, population_size=5)
    path = write_template(template, tmp_path)

    assert path.name == "human-review-run123.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["method"] == "stratified_random"
    assert stored["seed"] == 11
    assert stored["size"] == 5 and stored["population"] == 5
    assert stored["reviewer"] is None
    assert set(stored["claims"][0]) == {
        "claim_id",
        "case_id",
        "agent",
        "situation",
        "human_verdict",
    }
    assert "judge_verdict" not in path.read_text(encoding="utf-8")


def test_cohen_kappa_and_percent_agreement() -> None:
    judge = ["supported", "supported", "not_supported", "not_supported", "supported"]
    human = ["supported", "not_supported", "not_supported", "not_supported", "supported"]

    # p_o = 4/5; p_e = (3/5·2/5) + (2/5·3/5) = 0.48 ⇒ κ = (0.8-0.48)/(1-0.48)
    assert cohen_kappa(judge, human) == pytest.approx((0.8 - 0.48) / 0.52)
    assert cohen_kappa(["supported"] * 3, ["supported"] * 3) is None  # p_e = 1: indefinido


def test_agreement_uses_annotated_claims_and_reports_exclusions() -> None:
    template = {
        "run_id": "r",
        "seed": 3,
        "method": "stratified_random",
        "size": 4,
        "reviewer": "responsable",
        "reviewed_at": "2026-12-10",
        "claims": [
            {"case_id": "k", "claim_id": "a", "human_verdict": "supported"},
            {"case_id": "k", "claim_id": "b", "human_verdict": "not_supported"},
            {"case_id": "k", "claim_id": "c", "human_verdict": None},  # sin anotar
            {"case_id": "k", "claim_id": "d", "human_verdict": "supported"},  # el juez falló en d
        ],
    }
    judge = {
        ("k", "a"): "supported",
        ("k", "b"): "supported",
        ("k", "c"): "supported",
        ("k", "d"): None,
    }

    result = agreement(template, judge)

    assert result["compared"] == 2
    assert result["excluded"] == {"not_annotated": 1, "judge_without_verdict": 1}
    assert result["percent_agreement"] == 0.5
    assert result["reviewer"] == "responsable"
    assert result["seed"] == 3


def test_agreement_keys_claims_by_case_because_claim_ids_repeat_across_scenarios() -> None:
    template = {
        "run_id": "r",
        "claims": [
            {"case_id": "std-001", "claim_id": "1:cause:0", "human_verdict": "supported"},
            {"case_id": "kb-031", "claim_id": "1:cause:0", "human_verdict": "supported"},
        ],
    }
    judge = {("std-001", "1:cause:0"): "not_supported", ("kb-031", "1:cause:0"): "supported"}

    result = agreement(template, judge)

    assert result["compared"] == 2
    assert result["percent_agreement"] == 0.5


def _report() -> dict[str, object]:
    return {
        "cases": [
            {"case_id": "std-001", "scenario": "main", "analysis_id": 1},
            {"case_id": "kb-031", "scenario": "kb_cycle", "analysis_id": 1},
            {"case_id": "std-002", "scenario": "main", "analysis_id": 2},
        ],
        "judge": {
            "claims": [
                {"claim_id": "1:step:0", "case_id": "kb-031"},
                {"claim_id": "1:cause:0", "case_id": "std-001"},
                {"claim_id": "1:cause:0", "case_id": "kb-031"},
            ]
        },
    }


def test_resolve_case_row_uses_judged_case_when_analysis_id_repeats() -> None:
    row, problem = resolve_case_row(_report(), "1:step:0")
    assert problem is None and row is not None and row["case_id"] == "kb-031"


def test_resolve_case_row_explicit_case_and_ambiguity() -> None:
    row, _ = resolve_case_row(_report(), "1:cause:0", "std-001")
    assert row is not None and row["scenario"] == "main"
    row, problem = resolve_case_row(_report(), "1:cause:0")
    assert row is None and problem is not None and "kb-031, std-001" in problem
    row, _ = resolve_case_row(_report(), "2:step:0")
    assert row is not None and row["case_id"] == "std-002"
    row, problem = resolve_case_row(_report(), "9:step:0")
    assert row is None and problem is not None
