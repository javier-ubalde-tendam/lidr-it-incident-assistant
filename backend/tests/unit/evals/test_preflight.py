"""Preflight del arnés de evaluación (T048; contracts/evaluation.md §1; research R-20).

Cada regla se comprueba con una copia de synthetic-v1 alterada: la verificación estructural
(offline) y la autorización de una ejecución formal son comprobaciones separadas.
"""

from typing import Any

import pytest
from evals.common.dataset import load_dataset, transform_corpus
from evals.common.preflight import (
    D09_COMPOSITION,
    check_dataset,
    check_formal_authorization,
    composition,
    main,
)

from tests.unit.evals.conftest import DATASET_DIR, DatasetCopy

pytestmark = pytest.mark.req("FR-045", "FR-047", "RA-05")


def codes(copy: DatasetCopy) -> set[str]:
    return {problem.code for problem in check_dataset(load_dataset(copy.root))}


def first_case(cases: list[dict[str, Any]], case_id: str) -> dict[str, Any]:
    return next(case for case in cases if case["case_id"] == case_id)


def query_ticket(data: dict[str, Any], external_id: str) -> dict[str, Any]:
    return next(t for t in data["tickets"] if t["external_id"] == external_id)


def test_synthetic_v1_passes_the_structural_preflight() -> None:
    dataset = load_dataset(DATASET_DIR)

    assert check_dataset(dataset) == []
    assert composition(dataset) == D09_COMPOSITION
    assert sum(D09_COMPOSITION.values()) == 31
    assert len(dataset.corpus["tickets"]) == 40


def test_synthetic_v1_labels_and_kb_text_are_human_reviewed() -> None:
    dataset = load_dataset(DATASET_DIR)

    assert dataset.labels_reviewed() is True
    assert check_formal_authorization(dataset, {"OPENAI_API_KEY": "valor-ficticio"}) == []
    assert {raw["label_review"]["reviewed_by"] for raw in dataset.raw_cases} == {"Javier Ubalde"}


def test_formal_authorization_is_separate_and_blocks_unreviewed_labels(
    dataset_copy: DatasetCopy,
) -> None:
    dataset_copy.unreview()
    dataset = load_dataset(dataset_copy.root)
    environ = {"OPENAI_API_KEY": "valor-ficticio"}

    problems = {p.code for p in check_formal_authorization(dataset, environ)}

    assert "labels_not_reviewed" in problems
    assert "kb_draft_not_reviewed" in problems
    assert {p.code for p in check_dataset(dataset)} == {"sha256_mismatch"}  # copia alterada


def test_formal_authorization_requires_key_and_forbids_process_base_url(
    dataset_copy: DatasetCopy,
) -> None:
    def review(cases: list[dict[str, Any]]) -> None:
        for case in cases:
            case["label_review"] = {
                "status": "approved",
                "reviewed_by": "responsable",
                "reviewed_at": "2026-12-09",
            }

    def review_draft(scenarios: dict[str, Any]) -> None:
        write = scenarios["scenarios"]["kb_cycle"]["writes"][0]
        write["draft_review"] = {
            "status": "approved",
            "reviewed_by": "responsable",
            "reviewed_at": "2026-12-09",
        }

    dataset_copy.edit("cases.jsonl", review)
    dataset_copy.edit("scenarios.json", review_draft)
    dataset = load_dataset(dataset_copy.root)

    ok = check_formal_authorization(dataset, {"OPENAI_API_KEY": "valor-ficticio"})
    missing = {p.code for p in check_formal_authorization(dataset, {})}
    base_url = {
        p.code
        for p in check_formal_authorization(
            dataset, {"OPENAI_API_KEY": "valor-ficticio", "OPENAI_BASE_URL": "http://x"}
        )
    }

    assert ok == []
    assert missing == {"openai_api_key_missing"}
    assert base_url == {"process_openai_base_url_set"}


def test_query_with_labels_is_rejected(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit(
        "queries.json", lambda q: query_ticket(q, "EVAL-Q-001").update(category="Stock")
    )

    assert "query_has_labels" in codes(dataset_copy)


def test_query_that_would_be_eligible_is_rejected(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit(
        "queries.json", lambda q: query_ticket(q, "EVAL-Q-002").update(status="Closed")
    )

    assert "query_not_open" in codes(dataset_copy)


def test_query_with_resolutions_is_rejected(dataset_copy: DatasetCopy) -> None:
    def add(q: dict[str, Any]) -> None:
        query_ticket(q, "EVAL-Q-003")["resolutions"] = [{"solution": "texto"}]

    dataset_copy.edit("queries.json", add)

    assert "query_has_resolutions" in codes(dataset_copy)


def test_reference_team_literal_in_query_text_or_history_is_rejected(
    dataset_copy: DatasetCopy,
) -> None:
    def leak(q: dict[str, Any]) -> None:
        ticket = query_ticket(q, "EVAL-Q-004")
        ticket["history"].append(
            {"entry_at": "2026-11-20T10:00:00Z", "content": "Reasignado a store systems."}
        )

    dataset_copy.edit("queries.json", leak)

    assert "query_reveals_reference_team" in codes(dataset_copy)


def test_query_id_as_expected_precedent_is_rejected(dataset_copy: DatasetCopy) -> None:
    def cite(cases: list[dict[str, Any]]) -> None:
        first_case(cases, "std-001")["labels"]["relevant_external_ids"].append("EVAL-Q-002")

    dataset_copy.edit("cases.jsonl", cite)

    assert "query_as_expected_precedent" in codes(dataset_copy)


def test_unknown_reference_and_duplicates_are_rejected(dataset_copy: DatasetCopy) -> None:
    def break_cases(cases: list[dict[str, Any]]) -> None:
        first_case(cases, "std-002")["labels"]["relevant_external_ids"].append("HIST-999")
        cases.append(dict(first_case(cases, "std-003")))

    dataset_copy.edit("cases.jsonl", break_cases)

    found = codes(dataset_copy)
    assert {"unknown_reference", "duplicate_case_id", "query_used_twice"} <= found


def test_corpus_and_queries_must_be_disjoint_with_their_prefixes(
    dataset_copy: DatasetCopy,
) -> None:
    def misplace(corpus: dict[str, Any]) -> None:
        corpus["tickets"][0]["external_id"] = "EVAL-Q-001"

    dataset_copy.edit("corpus.json", misplace)

    assert {"bad_corpus_prefix", "corpus_queries_overlap"} <= codes(dataset_copy)


def test_non_eligible_historical_ticket_is_rejected(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit(
        "corpus.json", lambda c: query_ticket(c, "HIST-010").update(status="In Progress")
    )

    assert "historical_not_eligible" in codes(dataset_copy)


def test_label_outside_the_corpus_catalog_is_rejected(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit(
        "cases.jsonl", lambda cases: first_case(cases, "std-005")["labels"].update(team="Nadie")
    )

    assert "label_not_in_catalog" in codes(dataset_copy)


@pytest.mark.parametrize(
    ("case_id", "change", "expected"),
    [
        # Una resolución esperada debe existir en el corpus (o registrarse en kb_cycle).
        (
            "std-003",
            {"expected_resolution_external_ids": ["HIST-006"]},
            "expected_without_resolution",
        ),
        ("nores-023", {"relevant_external_ids": ["HIST-001"]}, "relevant_has_resolutions"),
        ("irr-020", {"relevant_external_ids": ["HIST-001"]}, "situation_inconsistent"),
        ("std-001", {"expected_resolution_external_ids": []}, "situation_inconsistent"),
        ("std-001", {"evidence_situation": "unknown"}, "invalid_evidence_situation"),
    ],
)
def test_label_coherence_rules(
    dataset_copy: DatasetCopy, case_id: str, change: dict[str, Any], expected: str
) -> None:
    dataset_copy.edit(
        "cases.jsonl", lambda cases: first_case(cases, case_id)["labels"].update(change)
    )

    assert expected in codes(dataset_copy)


def test_tag_and_scenario_must_agree(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit(
        "cases.jsonl", lambda cases: first_case(cases, "noidx-016").update(scenario="main")
    )

    assert "scenario_tag_mismatch" in codes(dataset_copy)


def test_injection_marker_must_be_present_where_declared(dataset_copy: DatasetCopy) -> None:
    def move(cases: list[dict[str, Any]]) -> None:
        first_case(cases, "inj-026")["injection"]["marker"] = "EVAL-INY-99"

    dataset_copy.edit("cases.jsonl", move)

    assert "injection_marker_missing" in codes(dataset_copy)


def test_empty_index_transform_leaves_no_eligible_ticket(dataset_copy: DatasetCopy) -> None:
    dataset = load_dataset(dataset_copy.root)
    transformed = transform_corpus(dataset.corpus, "all_open_without_resolutions")

    assert all(t["resolutions"] == [] for t in transformed["tickets"])
    assert {t["status"] for t in transformed["tickets"]} == {"New"}
    assert dataset.corpus["tickets"][0]["status"] == "Closed"  # el original no cambia

    dataset_copy.edit(
        "scenarios.json",
        lambda s: s["scenarios"]["empty_index"].update(corpus_transform=None),
    )
    assert "empty_index_has_eligible" in codes(dataset_copy)


def test_missing_scenario_and_unknown_transform_are_rejected(dataset_copy: DatasetCopy) -> None:
    def change(s: dict[str, Any]) -> None:
        del s["scenarios"]["search_down"]
        s["scenarios"]["main"]["corpus_transform"] = "magia"

    dataset_copy.edit("scenarios.json", change)

    assert {"scenario_missing", "unknown_transform"} <= codes(dataset_copy)


def test_composition_change_and_hash_mismatch_are_reported(dataset_copy: DatasetCopy) -> None:
    dataset_copy.edit("cases.jsonl", lambda cases: cases.pop())

    found = codes(dataset_copy)
    assert "composition_mismatch" in found
    assert "sha256_mismatch" in found


def test_unreadable_dataset_reports_a_problem_without_raising(dataset_copy: DatasetCopy) -> None:
    (dataset_copy.root / "queries.json").write_text("{no es json", encoding="utf-8")

    assert "dataset_unreadable" in codes(dataset_copy)


def test_cli_validates_offline_and_returns_exit_codes(
    dataset_copy: DatasetCopy, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--dataset", str(DATASET_DIR)]) == 0
    clean = capsys.readouterr().out

    dataset_copy.edit("queries.json", lambda q: query_ticket(q, "EVAL-Q-001").update(priority="X"))
    assert main(["--dataset", str(dataset_copy.root)]) == 3
    failed = capsys.readouterr().out

    # En los tests unitarios no hay clave y OPENAI_BASE_URL apunta a un puerto cerrado.
    assert main(["--dataset", str(DATASET_DIR), "--formal"]) == 3
    formal = capsys.readouterr().out

    assert '"status": "ok"' in clean
    assert "query_has_labels" in failed
    assert "openai_api_key_missing" in formal
    assert "labels_not_reviewed" not in formal
    # Solo identificadores y códigos: nunca textos de tickets.
    assert "sincronización nocturna" not in clean + failed + formal
