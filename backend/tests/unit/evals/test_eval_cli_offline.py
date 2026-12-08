"""CLIs de evaluación sin proveedores ni BD (T048–T052): ayuda, modo plan y autorización.

Sin `--authorize-provider-run` ninguna CLI crea bases ni llama a proveedores; con ella, el
*preflight* formal aborta antes de construir nada mientras las etiquetas no estén revisadas.
Los dobles de prueba (mundo y servicio de recuperación) solo se usan aquí (tests unitarios).
"""

import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from evals.assistant import compare, human_review
from evals.assistant import run as assistant_run
from evals.common import database, preflight
from evals.common.dataset import DATASET_FILES, file_sha256, load_dataset
from evals.retrieval import run as retrieval_run

from incident_assistant.embeddings.providers.base import EmbeddingProviderUnavailable
from incident_assistant.retrieval.models import SearchRequest, SearchResponse, SimilarTicket
from tests.unit.evals.conftest import DATASET_DIR, DatasetCopy

pytestmark = pytest.mark.req("FR-045", "FR-047", "RA-05")

ARGS = ["--dataset", str(DATASET_DIR), "--out", "/tmp/evals-no-usar"]


@pytest.mark.parametrize(
    "entry",
    [
        preflight.main,
        database.main,
        retrieval_run.main,
        assistant_run.main,
        compare.main,
        human_review.main,
    ],
)
def test_every_cli_has_help(entry: Any, capsys: pytest.CaptureFixture[str]) -> None:
    assert entry(["--help"]) == 0
    assert "usage" in capsys.readouterr().out


@pytest.mark.parametrize("entry", [retrieval_run.main, assistant_run.main])
def test_plan_mode_validates_and_never_calls_providers(
    entry: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entry(ARGS) == 0

    plan = json.loads(capsys.readouterr().out)
    assert plan["status"] == "plan"
    assert plan["provider_calls"] == 0
    assert plan["labels_human_reviewed"] is True


def test_assistant_plan_lists_cases_per_scenario(capsys: pytest.CaptureFixture[str]) -> None:
    assistant_run.main(ARGS)

    scenarios = json.loads(capsys.readouterr().out)["scenarios"]
    assert {k: len(v) for k, v in scenarios.items()} == {
        "main": 24,
        "empty_index": 4,
        "search_down": 2,
        "kb_cycle": 1,
    }


def test_retrieval_plan_uses_main_cases_and_reports_exclusions(
    capsys: pytest.CaptureFixture[str],
) -> None:
    retrieval_run.main(ARGS)

    plan = json.loads(capsys.readouterr().out)
    assert plan["queries"] == 24
    assert plan["excluded"] == {
        "scenario_empty_index": 4,
        "scenario_search_down": 2,
        "scenario_kb_cycle": 1,
    }


@pytest.mark.parametrize("entry", [retrieval_run.main, assistant_run.main])
def test_authorized_run_aborts_in_formal_preflight_without_review(
    entry: Any, dataset_copy: DatasetCopy, capsys: pytest.CaptureFixture[str]
) -> None:
    dataset_copy.unreview()
    # La copia alterada tampoco coincide con los SHA-256 publicados: se reescribe DATASET.md.
    rewrite_hashes(dataset_copy)
    args = ["--dataset", str(dataset_copy.root), "--out", "/tmp/evals-no-usar"]

    assert entry([*args, "--authorize-provider-run"]) == 3

    report = json.loads(capsys.readouterr().out)
    codes = {p["code"] for p in report["problems"]}
    assert report["stage"] == "formal"
    assert {"labels_not_reviewed", "kb_draft_not_reviewed", "openai_api_key_missing"} <= codes


@pytest.mark.parametrize("entry", [retrieval_run.main, assistant_run.main])
def test_reviewed_dataset_reaches_the_provider_gate_and_stops_without_key(
    entry: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    assert entry([*ARGS, "--authorize-provider-run"]) == 3

    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == "formal"
    assert {p["code"] for p in report["problems"]} == {
        "openai_api_key_missing",
        "process_openai_base_url_set",
    }


def rewrite_hashes(copy: DatasetCopy) -> None:
    doc = copy.root / "DATASET.md"
    text = doc.read_text(encoding="utf-8")
    for name, digest in load_dataset(DATASET_DIR).sha256.items():
        text = text.replace(digest, file_sha256(copy.root / name))
    assert all(file_sha256(copy.root / n) in text for n in DATASET_FILES)
    doc.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("entry", [retrieval_run.main, assistant_run.main])
def test_invalid_dataset_aborts_in_structural_preflight(
    entry: Any, dataset_copy: DatasetCopy, capsys: pytest.CaptureFixture[str]
) -> None:
    dataset_copy.edit("queries.json", lambda q: q["tickets"][0].update(assignment_group="X"))

    assert entry(["--dataset", str(dataset_copy.root), "--out", "/tmp/x"]) == 3
    assert json.loads(capsys.readouterr().out)["stage"] == "structural"


# --- Adaptadores de los runners con dobles (solo unitarios) ---------------------------------


@dataclass
class FakeRetrieval:
    response: SearchResponse | Exception
    requests: list[SearchRequest] = field(default_factory=list)

    def search(self, request: SearchRequest) -> SearchResponse:
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@dataclass
class FakeDeps:
    retrieval_service: Any = None
    analysis_orchestrator: Any = None


@dataclass
class FakeWorld:
    deps: FakeDeps
    ids: dict[str, int]

    def ticket_id(self, external_id: str) -> int:
        return self.ids[external_id]

    def external_id(self, ticket_id: int) -> str | None:
        return next((e for e, i in self.ids.items() if i == ticket_id), None)


def similar(ticket_id: int, similarity: float) -> SimilarTicket:
    return SimilarTicket(ticket_id, f"synthetic-v1:{ticket_id}", similarity, "description", 0, "")


def std_case() -> Any:
    return next(c for c in load_dataset(DATASET_DIR).cases() if c.case_id == "std-001")


def test_retrieval_search_maps_ranked_results_to_external_ids() -> None:
    response = SearchResponse("results", [similar(2, 0.9), similar(1, 0.8)], "m", 50, 5, None)
    fake = FakeRetrieval(response)
    world = FakeWorld(
        FakeDeps(retrieval_service=fake), {"EVAL-Q-001": 50, "HIST-001": 1, "HIST-002": 2}
    )

    query = retrieval_run.search_case(world, std_case(), 5)  # type: ignore[arg-type]

    assert fake.requests == [SearchRequest(ticket_id=50, top_k=5)]
    assert query.retrieved == ("HIST-002", "HIST-001")
    assert query.relevant == frozenset({"HIST-001", "HIST-002"})
    assert query.status == "results"


def test_retrieval_search_failure_is_recorded_as_failed() -> None:
    fake = FakeRetrieval(EmbeddingProviderUnavailable("caído"))
    world = FakeWorld(FakeDeps(retrieval_service=fake), {"EVAL-Q-001": 50})

    query = retrieval_run.search_case(world, std_case(), 5)  # type: ignore[arg-type]

    assert query.status == "failed" and query.retrieved == ()


def test_assistant_without_llm_records_an_error_case() -> None:
    world = FakeWorld(FakeDeps(analysis_orchestrator=None), {"EVAL-Q-001": 50})

    observation = assistant_run.analyze_case(world, std_case())  # type: ignore[arg-type]

    assert observation.status == "error" and observation.error == "llm_not_configured"


def test_human_review_template_records_the_seed_and_ignores_failed_claims() -> None:
    claims = [
        {
            "claim_id": f"{i}:step:0",
            "case_id": "std-001",
            "agent": "investigator",
            "situation": "relevant_with_resolutions",
            "status": "judged",
            "verdict": "supported",
        }
        for i in range(3)
    ]
    claims.append({**claims[0], "claim_id": "9:step:0", "status": "failed", "verdict": None})

    template = assistant_run.human_review_template("r1", {"claims": claims}, 42)
    empty = assistant_run.human_review_template("r2", {"claims": claims[3:]}, 42)

    assert template is not None and template["seed"] == 42
    assert template["population"] == 3 and template["size"] == 3
    assert empty is None
