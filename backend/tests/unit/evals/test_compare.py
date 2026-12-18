"""Comparador de ejecuciones (T052; evaluation.md §4; FR-046.5; SC-012c; US6-AS5; D-01).

Registros de ejemplo construidos a mano: verifican deltas, numeradores/denominadores, casos que
cambian, tipos de comparación y diferencias que limitan la comparabilidad. Sin umbrales.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from evals.assistant.compare import compare, main, render_markdown

pytestmark = pytest.mark.req("FR-046", "SC-012", "RA-05")


def metric(value: float | None, numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "value": value,
        "numerator": numerator,
        "denominator": denominator,
        "excluded": {},
        "status": "measured",
        "limitation": None,
    }


def record(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "run_id": "base",
        "kind": "assistant_eval",
        "comparison_kind": "baseline",
        "started_at": "2026-12-10T10:00:00+00:00",
        "dataset": {
            "id": "synthetic-v1",
            "version": "1.0.0",
            "sha256": {"corpus.json": "a", "cases.jsonl": "b"},
            "synthetic": True,
            "labels_human_reviewed": True,
        },
        "system": {"app_version": "0.2.0", "git_commit": "c1", "migration_head": "0005"},
        "methodology": {"version": "2"},
        "config": {
            "agents": {
                "triage": {
                    "model_requested": "gpt-6-luna",
                    "models_returned": ["luna-1"],
                    "reasoning_effort": "low",
                    "limits": {"max_iterations": 4},
                },
                "investigator": {
                    "model_requested": "gpt-6-luna",
                    "models_returned": ["luna-1"],
                    "reasoning_effort": "low",
                    "limits": {"max_iterations": 12},
                },
            },
            "embedding_model": "openai:text-embedding-3-small@1536",
            "top_k": 5,
            "prompt_versions": {"triage": "p1", "investigator": "p2"},
            "judge": {"model": "gpt-6.1-terra", "prompt_version": "j1"},
        },
        "counts": {"cases": 2, "completed": 2},
        "metrics": {
            "classification": {"category_accuracy": metric(0.5, 1, 2)},
            "operations": {
                "latency_ms": {"analysis": {"p50": 1000, "p95": 2000, "n": 2}},
                "cost_usd_per_analysis": {"value": 0.02},
            },
            "citations": {"displayed_invalid": {"value": 0, "invariant": 0, "holds": True}},
        },
        "cases": [
            {
                "case_id": "a",
                "status": "completed",
                "predicted": {"category": "Stock", "team": "Inventory Apps"},
                "errors": [],
            },
            {
                "case_id": "b",
                "status": "completed",
                "predicted": {"category": "TPV", "team": "Store Systems"},
                "errors": ["category"],
            },
        ],
    }
    for key, value in changes.items():
        base[key] = value
    return base


def improved_run(**changes: Any) -> dict[str, Any]:
    run = record(run_id="run", comparison_kind="regression")
    run["system"] = {**run["system"], "git_commit": "c2"}
    run["metrics"]["classification"]["category_accuracy"] = metric(1.0, 2, 2)
    run["metrics"]["operations"]["latency_ms"]["analysis"]["p50"] = 1500
    run["cases"][1] = {
        "case_id": "b",
        "status": "completed",
        "predicted": {"category": "Stock", "team": "Store Systems"},
        "errors": [],
    }
    run.update(changes)
    return run


def test_regression_reports_deltas_with_numerators_and_changed_cases() -> None:
    result = compare(record(), improved_run())

    assert result["comparison_kind"] == "regression"
    assert result["comparable"] is True
    accuracy = result["metrics"]["classification.category_accuracy"]
    assert accuracy["baseline"] == {"value": 0.5, "numerator": 1, "denominator": 2}
    assert accuracy["run"] == {"value": 1.0, "numerator": 2, "denominator": 2}
    assert accuracy["delta"] == 0.5
    assert result["metrics"]["operations.latency_ms.analysis.p50"]["delta"] == 500
    assert result["changed_cases"] == [
        {"case_id": "b", "field": "errors", "baseline": ["category"], "run": []},
        {"case_id": "b", "field": "predicted.category", "baseline": "TPV", "run": "Stock"},
    ]
    assert result["system_differences"] == [
        {"field": "system.git_commit", "baseline": "c1", "run": "c2"}
    ]


def test_no_pass_or_fail_verdict_is_emitted() -> None:
    result = compare(record(), improved_run())
    text = json.dumps(result) + render_markdown(result)

    for word in ("aprobado", "suspenso", "pass", "fail", "threshold", "umbral"):
        assert word not in text.lower()


def test_configuration_comparison_lists_model_differences_and_returned_models() -> None:
    run = improved_run(comparison_kind="configuration")
    run["config"] = copy.deepcopy(run["config"])
    run["config"]["agents"]["triage"]["model_requested"] = "gpt-6.1-terra"
    run["config"]["agents"]["triage"]["models_returned"] = ["terra-1"]

    result = compare(record(), run)

    assert result["comparison_kind"] == "configuration"
    assert result["comparable"] is True
    assert {
        "field": "config.agents.triage.model_requested",
        "baseline": "gpt-6-luna",
        "run": "gpt-6.1-terra",
    } in result["configuration_differences"]
    assert {
        "field": "config.agents.triage.models_returned",
        "baseline": ["luna-1"],
        "run": ["terra-1"],
    } in result["comparability_notes"]
    assert result["satisfies_sc_012c"] is False


def test_regression_with_different_configuration_is_not_presented_as_regression() -> None:
    run = improved_run()
    run["config"] = copy.deepcopy(run["config"])
    run["config"]["top_k"] = 8

    result = compare(record(), run)

    assert result["comparable"] is False
    assert "configuration_differs_for_regression" in result["blocking_differences"]
    assert result["metrics"] is None
    assert result["changed_cases"] is None


@pytest.mark.parametrize(
    ("change", "blocking"),
    [
        (
            {
                "dataset": {
                    "id": "synthetic-v1",
                    "version": "1.1.0",
                    "sha256": {"corpus.json": "z"},
                    "synthetic": True,
                    "labels_human_reviewed": True,
                }
            },
            "dataset_differs",
        ),
        ({"methodology": {"version": "3"}}, "methodology_differs"),
        ({"kind": "retrieval_eval"}, "kind_differs"),
    ],
)
def test_incompatible_runs_are_blocked(change: dict[str, Any], blocking: str) -> None:
    result = compare(record(), improved_run(**change))

    assert result["comparable"] is False
    assert blocking in result["blocking_differences"]
    assert result["metrics"] is None


def test_regression_requires_a_changed_system_to_satisfy_sc_012c() -> None:
    same_system = improved_run()
    same_system["system"] = record()["system"]

    assert compare(record(), improved_run())["satisfies_sc_012c"] is True
    assert compare(record(), same_system)["satisfies_sc_012c"] is False


def test_unmeasurable_values_have_no_delta() -> None:
    run = improved_run()
    run["metrics"]["operations"]["cost_usd_per_analysis"]["value"] = None

    result = compare(record(), run)

    assert result["metrics"]["operations.cost_usd_per_analysis.value"]["delta"] is None


def test_cli_writes_json_and_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    baseline = tmp_path / "assistant-base.json"
    run = tmp_path / "assistant-run.json"
    baseline.write_text(json.dumps(record()), encoding="utf-8")
    run.write_text(json.dumps(improved_run()), encoding="utf-8")

    code = main(["--baseline", str(baseline), "--run", str(run), "--out", str(tmp_path / "out")])

    assert code == 0
    produced = sorted(p.suffix for p in (tmp_path / "out").iterdir())
    assert produced == [".json", ".md"]
    markdown = next((tmp_path / "out").glob("comparison-*.md")).read_text(encoding="utf-8")
    assert "classification.category_accuracy" in markdown
    assert "1/2" in markdown and "2/2" in markdown
    assert main(["--baseline", str(baseline)]) == 2
    capsys.readouterr()


def test_judge_prompt_change_is_a_declared_note_not_a_blocker() -> None:
    run = improved_run()
    run["system"] = record()["system"]
    run["config"]["judge"] = {"model": "gpt-6.1-terra", "prompt_version": "j2"}

    result = compare(record(), run, kind="regression")

    assert result["comparable"] is True
    assert result["blocking_differences"] == []
    assert result["configuration_differences"] == []
    assert any(
        n["field"] == "config.judge.prompt_version" and n["baseline"] == "j1" and n["run"] == "j2"
        for n in result["comparability_notes"]
    )
    # Cambiar solo el juez no es un cambio del sistema evaluado.
    assert result["satisfies_sc_012c"] is False
    assert "config.judge.prompt_version" in render_markdown(result)


def test_judge_model_change_still_blocks_a_regression() -> None:
    run = improved_run()
    run["config"]["judge"] = {"model": "otro-juez", "prompt_version": "j1"}

    result = compare(record(), run, kind="regression")

    assert result["comparable"] is False
    assert "configuration_differs_for_regression" in result["blocking_differences"]
