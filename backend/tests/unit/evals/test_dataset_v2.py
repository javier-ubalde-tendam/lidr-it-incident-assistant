"""Dataset `synthetic-v2` (resoluciones confirmadas adicionales en `kb_cycle`).

Se comprueba su estructura, que conserva intactos los 31 casos y el corpus de v1 (comparabilidad) y
que el cierre de la revisión humana de los casos nuevos es un requisito de la ejecución formal.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from evals.common.dataset import load_dataset
from evals.common.preflight import check_dataset, check_formal_authorization, composition

from tests.unit.evals.conftest import DATASET_DIR

pytestmark = pytest.mark.req("FR-045", "FR-047", "RA-05")

V2_DIR = DATASET_DIR.parent / "synthetic-v2"
NEW_CASES = [f"kb-{n:03d}" for n in range(32, 44)]


def test_synthetic_v2_passes_the_structural_preflight() -> None:
    dataset = load_dataset(V2_DIR)

    assert check_dataset(dataset) == []
    assert (dataset.dataset_id, dataset.version) == ("synthetic-v2", "2.0.0")
    assert composition(dataset)["kb_cycle"] == 13
    assert sum(composition(dataset).values()) == 43


def test_synthetic_v2_keeps_v1_cases_and_corpus_except_neutral_notes() -> None:
    v1, v2 = load_dataset(DATASET_DIR), load_dataset(V2_DIR)

    neutral = "Resolución importada del sistema de origen."
    assert all(
        r["notes"] == neutral for t in v2.corpus["tickets"] for r in t.get("resolutions") or []
    )
    for ticket in v1.corpus["tickets"]:  # solo cambia `notes` de las resoluciones importadas
        for resolution in ticket.get("resolutions") or []:
            resolution["notes"] = neutral
    assert v2.corpus["tickets"] == v1.corpus["tickets"]
    inherited = [raw for raw in v2.raw_cases if raw["case_id"] not in NEW_CASES]
    assert inherited == v1.raw_cases
    v1_queries = {t["external_id"]: t for t in v1.queries["tickets"]}
    v2_queries = {t["external_id"]: t for t in v2.queries["tickets"]}
    assert all(v2_queries[key] == value for key, value in v1_queries.items())


def test_synthetic_v2_registers_one_distinct_confirmed_resolution_per_kb_case() -> None:
    dataset = load_dataset(V2_DIR)
    writes: list[dict[str, Any]] = dataset.scenarios["scenarios"]["kb_cycle"]["writes"]
    kb_cases = [raw for raw in dataset.raw_cases if raw["tags"][0] == "kb_cycle"]

    targets = [w["ticket_external_id"] for w in writes]
    assert len(targets) == len(set(targets)) == len(kb_cases) == 13
    assert {raw["kb_cycle"]["register_on"] for raw in kb_cases} == set(targets)
    assert all(raw["kb_cycle"]["expected_provenance"] == "technician_confirmed" for raw in kb_cases)
    assert all(
        raw["labels"]["expected_resolution_external_ids"] == [raw["kb_cycle"]["register_on"]]
        for raw in kb_cases
    )
    assert all(w["draft"]["solution_text"].strip() and w["draft"]["diagnosis"] for w in writes)


def test_synthetic_v2_new_texts_are_pending_review_and_block_a_formal_run() -> None:
    dataset = load_dataset(V2_DIR)
    environ = {"OPENAI_API_KEY": "valor-ficticio"}
    unreviewed = {
        raw["case_id"]
        for raw in dataset.raw_cases
        if (raw.get("label_review") or {}).get("status") != "approved"
    }
    pending_drafts = [
        w
        for w in dataset.scenarios["scenarios"]["kb_cycle"]["writes"]
        if (w.get("draft_review") or {}).get("status") != "approved"
    ]

    assert unreviewed <= set(NEW_CASES)  # los 31 heredados mantienen su revisión de v1
    assert len(pending_drafts) <= len(NEW_CASES)
    problems = check_formal_authorization(dataset, environ)
    assert (not unreviewed and not pending_drafts) == (problems == [])


def test_duplicate_confirmed_write_target_is_reported(tmp_path: Path) -> None:
    import shutil

    target = tmp_path / "synthetic-v2"
    shutil.copytree(V2_DIR, target)
    path = target / "scenarios.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    writes = data["scenarios"]["kb_cycle"]["writes"]
    writes.append(dict(writes[-1]))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    found = {p.code for p in check_dataset(load_dataset(target))}

    assert "duplicate_write_target" in found
