"""Registro reproducible de cada ejecución de evaluación (contracts/evaluation.md §3; R-20).

Recoge dataset (id, versión, SHA-256 por fichero, revisión humana), sistema (`app_version`,
commit, `migration_head`), configuración **efectiva** por agente (modelo solicitado y devueltos,
razonamiento, límites), embeddings (modelo, dimensiones, `chunker_version`), `top_k`, versiones de
prompts, juez, metodología, usuario de evaluación y fechas. Nunca incluye secretos ni textos libres
de tickets: `ensure_no_free_text` lo comprueba antes de escribir cualquier informe.
"""

import json
import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.common.dataset import DATASET_FILES, Dataset
from incident_assistant.agents.investigator import investigator_limits
from incident_assistant.agents.prompts import load_prompt
from incident_assistant.agents.spec import AgentLimits
from incident_assistant.agents.triage import triage_limits
from incident_assistant.bootstrap import app_version
from incident_assistant.config import Settings
from incident_assistant.embeddings.chunker import Chunker
from incident_assistant.embeddings.providers.factory import configured_model_id

METHODOLOGY = {
    "version": "2",
    "document": "specs/002-incident-assistant-mvp/contracts/evaluation.md",
    "research": "R-20 (D-08, D-09)",
}
AGENTS = ("triage", "investigator")
MIN_FRAGMENT_CHARS = 30
_SPLIT = re.compile(r"[\n.;:!?«»()\[\]]+")


class FreeTextLeak(Exception):
    """Un informe contiene texto libre de tickets o resoluciones (solo se informa el recuento)."""


def _limits(limits: AgentLimits) -> dict[str, Any]:
    return {
        "max_iterations": limits.max_iterations,
        "max_tool_calls": limits.max_tool_calls,
        "timeout_seconds": limits.timeout_seconds,
        "max_output_tokens": limits.max_output_tokens,
        "context_max_chars": limits.context_max_chars,
        "stage_max_input_chars": limits.stage_max_input_chars,
        "tool_result_max_chars": limits.tool_result_max_chars,
    }


def agents_config(settings: Settings) -> dict[str, dict[str, Any]]:
    """Configuración efectiva por agente según `Settings` (modelos devueltos: tras ejecutar)."""
    return {
        "triage": {
            "model_requested": settings.triage_llm_model,
            "models_returned": [],
            "reasoning_effort": settings.triage_llm_reasoning_effort,
            "limits": _limits(triage_limits(settings)),
        },
        "investigator": {
            "model_requested": settings.investigator_llm_model,
            "models_returned": [],
            "reasoning_effort": settings.investigator_llm_reasoning_effort,
            "limits": _limits(investigator_limits(settings)),
        },
    }


def prompt_versions() -> dict[str, str]:
    return {agent: load_prompt(agent).prompt_version for agent in AGENTS}


def dataset_block(dataset: Dataset) -> dict[str, Any]:
    return {
        "id": dataset.dataset_id,
        "version": dataset.version,
        "sha256": {name: dataset.sha256.get(name) for name in DATASET_FILES},
        "synthetic": True,
        "labels_human_reviewed": dataset.labels_reviewed(),
    }


def build_registry(
    kind: str,
    dataset: Dataset,
    settings: Settings,
    *,
    comparison_kind: str,
    started_at: datetime,
    git_commit: str | None,
    migration_head: str | None,
    eval_user: str | None,
    judge: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "run_id": uuid.uuid4().hex,
        "kind": kind,
        "comparison_kind": comparison_kind,
        "started_at": started_at.isoformat(),
        "finished_at": None,
        "dataset": dataset_block(dataset),
        "system": {
            "app_version": app_version(),
            "git_commit": git_commit,
            "git_commit_source": "argument" if git_commit else "unavailable",
            "migration_head": migration_head,
        },
        "config": {
            "agents": agents_config(settings),
            "llm_provider": settings.llm_provider,
            "analysis_timeout_seconds": settings.analysis_timeout_seconds,
            "embedding_model": configured_model_id(settings),
            "embedding_dimensions": settings.embedding_dimensions,
            "chunker_version": Chunker.version,
            "top_k": settings.search_default_top_k,
            "agent_search_max_top_k": settings.agent_search_max_top_k,
            "search_min_similarity": settings.search_min_similarity,
            "prompt_versions": prompt_versions(),
            "judge": None if judge is None else dict(judge),
        },
        "methodology": dict(METHODOLOGY),
        "eval_user": eval_user,
    }


def record_models_returned(
    registry: dict[str, Any], stages: Iterable[tuple[str, str | None]]
) -> None:
    """Añade los modelos devueltos registrados en `agent_runs` (sin duplicados, ordenados)."""
    agents = registry["config"]["agents"]
    found: dict[str, set[str]] = {agent: set(agents[agent]["models_returned"]) for agent in agents}
    for agent, model in stages:
        if model and agent in found:
            found[agent].add(model)
    for agent, models in found.items():
        agents[agent]["models_returned"] = sorted(models)


def _fragments(dataset: Dataset) -> set[str]:
    texts: list[str] = []
    for batch in (dataset.corpus, dataset.queries):
        for ticket in batch.get("tickets") or []:
            texts += [str(ticket.get(k) or "") for k in ("short_description", "description")]
            texts += [str(e.get("content") or "") for e in ticket.get("history") or []]
            for resolution in ticket.get("resolutions") or []:
                texts += [str(resolution.get(k) or "") for k in ("solution", "diagnosis")]
    for scenario in (dataset.scenarios.get("scenarios") or {}).values():
        for write in scenario.get("writes") or []:
            texts += [str(v or "") for v in (write.get("draft") or {}).values()]
    return {
        piece.strip()
        for value in texts
        for piece in _SPLIT.split(value)
        if len(piece.strip()) >= MIN_FRAGMENT_CHARS
    }


def ensure_no_free_text(record: Mapping[str, Any], dataset: Dataset) -> None:
    serialized = json.dumps(record, ensure_ascii=False)
    leaked = sum(1 for fragment in _fragments(dataset) if fragment in serialized)
    if leaked:
        raise FreeTextLeak(f"El informe contiene {leaked} fragmentos de texto libre del dataset")


def write_report(
    record: Mapping[str, Any], out_dir: Path, prefix: str, *, now: datetime | None = None
) -> Path:
    """Escribe `<prefix>-<timestamp>.json` sin sobrescribir ejecuciones anteriores."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{prefix}-{stamp}.json"
    counter = 1
    while path.exists():
        path = out_dir / f"{prefix}-{stamp}-{counter}.json"
        counter += 1
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path
