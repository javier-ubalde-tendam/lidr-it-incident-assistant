"""Registro reproducible de ejecuciones de evaluación (T048; evaluation.md §3; FR-045, FR-047)."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from evals.common.dataset import DATASET_FILES, load_dataset
from evals.common.registry import (
    METHODOLOGY,
    FreeTextLeak,
    agents_config,
    build_registry,
    ensure_no_free_text,
    record_models_returned,
    write_report,
)
from pydantic import SecretStr

from incident_assistant.agents.prompts import load_prompt
from incident_assistant.bootstrap import app_version
from incident_assistant.config import Settings
from tests.unit.evals.conftest import DATASET_DIR

pytestmark = pytest.mark.req("FR-045", "FR-047", "RA-05")

DB_URL = "postgresql+psycopg://incidents:ClaveFicticia42@db:5432/incidents"
API_KEY = "sk-ficticia-no-valida-0000"
STARTED = datetime(2026, 12, 8, 10, 30, tzinfo=UTC)


def settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": SecretStr(DB_URL),
        "openai_api_key": SecretStr(API_KEY),
        "triage_llm_model": "gpt-6-luna",
        "investigator_llm_model": "gpt-6-luna",
        "triage_llm_reasoning_effort": "low",
        "investigator_llm_reasoning_effort": "low",
        "search_default_top_k": 5,
        "eval_judge_model": "gpt-6.1-terra",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def registry(**overrides: object) -> dict[str, object]:
    return build_registry(
        "assistant_eval",
        load_dataset(DATASET_DIR),
        settings(**overrides),
        comparison_kind="baseline",
        started_at=STARTED,
        git_commit="2ff0001abc",
        migration_head="0005_confirmed_resolutions",
        eval_user="evaluacion.synthetic-v1",
        judge={"model": "gpt-6.1-terra", "reasoning_effort": "low", "prompt_version": "abc"},
    )


def test_dataset_block_has_per_file_sha256_and_review_state() -> None:
    record = registry()
    dataset = record["dataset"]

    assert isinstance(dataset, dict)
    assert dataset["id"] == "synthetic-v1"
    assert dataset["version"] == "1.0.0"
    assert dataset["synthetic"] is True
    assert dataset["labels_human_reviewed"] is True
    assert set(dataset["sha256"]) == set(DATASET_FILES)
    for name, digest in dataset["sha256"].items():
        assert digest == hashlib.sha256((DATASET_DIR / name).read_bytes()).hexdigest()


def test_system_methodology_and_dates_are_recorded() -> None:
    record = registry()

    assert record["kind"] == "assistant_eval"
    assert record["comparison_kind"] == "baseline"
    assert record["started_at"] == "2026-12-08T10:30:00+00:00"
    assert record["system"] == {
        "app_version": app_version(),
        "git_commit": "2ff0001abc",
        "git_commit_source": "argument",
        "migration_head": "0005_confirmed_resolutions",
    }
    assert record["methodology"] == METHODOLOGY
    assert record["eval_user"] == "evaluacion.synthetic-v1"


def test_effective_configuration_per_agent_embeddings_and_prompts() -> None:
    record = registry(triage_llm_model="gpt-6.1-terra", investigator_llm_reasoning_effort="medium")
    config = record["config"]

    assert isinstance(config, dict)
    triage = config["agents"]["triage"]
    investigator = config["agents"]["investigator"]
    assert triage["model_requested"] == "gpt-6.1-terra"
    assert triage["models_returned"] == []
    assert investigator["reasoning_effort"] == "medium"
    assert triage["limits"]["max_iterations"] == 4
    assert investigator["limits"]["max_tool_calls"] == 14
    assert config["embedding_model"] == "openai:text-embedding-3-small@1536"
    assert config["embedding_dimensions"] == 1536
    assert config["chunker_version"] == "v1"
    assert config["top_k"] == 5
    assert config["agent_search_max_top_k"] == 10
    assert config["prompt_versions"] == {
        "triage": load_prompt("triage").prompt_version,
        "investigator": load_prompt("investigator").prompt_version,
    }
    assert config["judge"]["model"] == "gpt-6.1-terra"


def test_agents_config_is_independent_of_the_registry() -> None:
    config = agents_config(settings(investigator_llm_model="gpt-6.1-terra"))

    assert config["investigator"]["model_requested"] == "gpt-6.1-terra"
    assert config["triage"]["model_requested"] == "gpt-6-luna"


def test_models_returned_are_aggregated_from_persisted_stages() -> None:
    record = registry()

    record_models_returned(
        record,
        [
            ("triage", "gpt-6-luna-2026-10-01"),
            ("triage", "gpt-6-luna-2026-10-01"),
            ("investigator", None),
            ("investigator", "gpt-6-luna-2026-11-15"),
        ],
    )

    agents = record["config"]["agents"]  # type: ignore[index]
    assert agents["triage"]["models_returned"] == ["gpt-6-luna-2026-10-01"]
    assert agents["investigator"]["models_returned"] == ["gpt-6-luna-2026-11-15"]


def test_missing_commit_is_recorded_as_unavailable_not_invented() -> None:
    record = build_registry(
        "retrieval_eval",
        load_dataset(DATASET_DIR),
        settings(),
        comparison_kind="baseline",
        started_at=STARTED,
        git_commit=None,
        migration_head=None,
        eval_user=None,
    )

    assert record["system"]["git_commit"] is None  # type: ignore[index]
    assert record["system"]["git_commit_source"] == "unavailable"  # type: ignore[index]
    assert record["config"]["judge"] is None  # type: ignore[index]


def test_registry_never_contains_secrets() -> None:
    serialized = json.dumps(registry())

    assert API_KEY not in serialized
    assert "ClaveFicticia42" not in serialized


def test_free_text_guard_detects_ticket_text_in_a_record() -> None:
    dataset = load_dataset(DATASET_DIR)
    clean = registry()
    description = dataset.queries["tickets"][0]["description"]
    leaked = dict(clean, cases=[{"case_id": "std-001", "note": description}])

    ensure_no_free_text(clean, dataset)
    with pytest.raises(FreeTextLeak) as error:
        ensure_no_free_text(leaked, dataset)
    assert description not in str(error.value)


def test_write_report_names_by_timestamp_and_never_overwrites(tmp_path: Path) -> None:
    record = registry()

    first = write_report(record, tmp_path, "assistant", now=STARTED)
    second = write_report(record, tmp_path, "assistant", now=STARTED)

    assert first.name == "assistant-20261208T103000Z.json"
    assert second.name == "assistant-20261208T103000Z-1.json"
    assert json.loads(first.read_text(encoding="utf-8"))["run_id"] == record["run_id"]
