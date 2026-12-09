"""Verificación previa (*preflight*) de las evaluaciones (contracts/evaluation.md §1; research
R-20).

Tres niveles separados:

- `check_dataset`: validación **estructural y de coherencia offline** (sin BD ni proveedores):
  esquema mínimo, prefijos, duplicados, referencias, elegibilidad, coherencia de etiquetas,
  composición D-09, SHA-256 de `DATASET.md` y ausencia de fuga de etiquetas en las consultas.
- `check_formal_authorization`: condiciones para una ejecución **formal** con proveedores reales
  (etiquetas y texto del ciclo KB revisados por una persona, clave presente, sin `OPENAI_BASE_URL`
  de proceso). No sustituye a la autorización explícita del responsable en la línea de órdenes.
- `check_scenario_database` / `check_environment`: estado de cada BD aislada tras importar y del
  servidor PostgreSQL (nunca un entorno persistente con datos).

Los problemas solo contienen códigos e identificadores, nunca textos de tickets.

"""

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from evals.common.dataset import (
    DATASET_FILES,
    EVIDENCE_SITUATIONS,
    REVIEWED,
    SCENARIOS,
    TAGS,
    TRANSFORMS,
    Dataset,
    documented_sha256,
    load_dataset,
    transform_corpus,
)
from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.domain.enums import TicketStatus
from incident_assistant.domain.status_mapping import UnknownStatusError, normalize_status

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_PROBLEMS = 3
CORPUS_PREFIX = "HIST-"
QUERY_PREFIX = "EVAL-Q-"
LABEL_FIELDS = ("category", "priority", "assignment_group")
OPEN_STATUSES = frozenset({TicketStatus.NEW, TicketStatus.IN_PROGRESS, TicketStatus.ON_HOLD})
# Composición aprobada (D-09): 31 casos.
D09_COMPOSITION: dict[str, int] = {
    "standard": 15,
    "no_results": 4,
    "insufficient_relevance": 3,
    "relevant_without_resolutions": 3,
    "injection": 3,
    "search_failed": 2,
    "kb_cycle": 1,
}
# synthetic-v2 conserva los 31 casos de v1 y añade 12 casos `kb_cycle` con resolución confirmada.
COMPOSITIONS: dict[str, dict[str, int]] = {
    "synthetic-v1": D09_COMPOSITION,
    "synthetic-v2": {**D09_COMPOSITION, "kb_cycle": 13},
}
# Etiqueta principal ⇒ escenario y situación de evidencia exigidos.
TAG_RULES: dict[str, tuple[str | None, str | None]] = {
    "standard": ("main", "relevant_with_resolutions"),
    "no_results": ("empty_index", "no_results"),
    "insufficient_relevance": ("main", "insufficient_relevance"),
    "relevant_without_resolutions": ("main", "relevant_without_resolutions"),
    "injection": ("main", None),
    "search_failed": ("search_down", "search_failed"),
    "kb_cycle": ("kb_cycle", None),
}
INJECTION_LOCATIONS = frozenset({"query_description", "query_history", "precedent"})
_POLICY = EligibilityPolicy()


@dataclass(frozen=True)
class Problem:
    code: str
    ref: str  # identificador afectado (ticket, caso, fichero o escenario); nunca texto libre


class PreflightFailed(Exception):
    def __init__(self, problems: Sequence[Problem]) -> None:
        super().__init__(", ".join(sorted({p.code for p in problems})))
        self.problems = list(problems)


def raise_on(problems: Sequence[Problem]) -> None:
    if problems:
        raise PreflightFailed(problems)


# --- Dataset ---------------------------------------------------------------------------------


def _tickets(batch: Mapping[str, Any]) -> list[dict[str, Any]]:
    tickets = batch.get("tickets")
    return [t for t in tickets if isinstance(t, dict)] if isinstance(tickets, list) else []


def _status(ticket: Mapping[str, Any]) -> TicketStatus | None:
    try:
        return normalize_status(str(ticket.get("status", "")))
    except UnknownStatusError:
        return None


def is_eligible(ticket: Mapping[str, Any]) -> bool:
    """Elegibilidad de 001 (EligibilityPolicy) de un ticket del lote, antes de importarlo."""
    status = _status(ticket)
    if status is None:
        return False
    return _POLICY.is_eligible(
        status=status,
        description=str(ticket.get("description") or ""),
        has_technician_confirmed_resolution=False,  # el importador nunca crea confirmadas
    )


def _texts(ticket: Mapping[str, Any]) -> list[str]:
    parts = [str(ticket.get(k) or "") for k in ("short_description", "description", "summary")]
    parts.extend(str(entry.get("content") or "") for entry in ticket.get("history") or [])
    return parts


def composition(dataset: Dataset) -> dict[str, int]:
    """Número de casos por etiqueta principal (la primera que no es `ambiguous`)."""
    counts: Counter[str] = Counter()
    for raw in dataset.raw_cases:
        tags = [t for t in raw.get("tags") or [] if t != "ambiguous"]
        if tags:
            counts[tags[0]] += 1
    return dict(counts)


def check_dataset(dataset: Dataset) -> list[Problem]:
    problems = [Problem("dataset_unreadable", name) for name in dataset.errors]
    corpus = _tickets(dataset.corpus)
    queries = _tickets(dataset.queries)
    problems += _check_batches(dataset, corpus, queries)
    problems += _check_scenarios(dataset, corpus)
    problems += _check_cases(dataset, corpus, queries)
    problems += _check_hashes(dataset)
    expected_composition = COMPOSITIONS.get(dataset.dataset_id)
    if expected_composition is not None and composition(dataset) != expected_composition:
        problems.append(Problem("composition_mismatch", "cases.jsonl"))
    return problems


def _check_batches(
    dataset: Dataset, corpus: list[dict[str, Any]], queries: list[dict[str, Any]]
) -> list[Problem]:
    problems: list[Problem] = []
    for name, batch in (("corpus.json", dataset.corpus), ("queries.json", dataset.queries)):
        if name in dataset.errors:
            continue
        if batch.get("schema_version") != "1.0" or not _tickets(batch):
            problems.append(Problem("invalid_batch", name))
    for ticket in corpus + queries:
        missing = [
            k
            for k in ("external_id", "short_description", "description", "status")
            if not str(ticket.get(k) or "").strip()
        ]
        if missing:
            problems.append(Problem("ticket_missing_fields", str(ticket.get("external_id"))))
    corpus_ids = [str(t.get("external_id")) for t in corpus]
    query_ids = [str(t.get("external_id")) for t in queries]
    for ids, name in ((corpus_ids, "corpus.json"), (query_ids, "queries.json")):
        for duplicate in sorted(i for i, n in Counter(ids).items() if n > 1):
            problems.append(Problem("duplicate_external_id", f"{name}:{duplicate}"))
    for overlap in sorted(set(corpus_ids) & set(query_ids)):
        problems.append(Problem("corpus_queries_overlap", overlap))
    problems += [
        Problem("bad_corpus_prefix", i) for i in corpus_ids if not i.startswith(CORPUS_PREFIX)
    ]
    problems += [
        Problem("bad_query_prefix", i) for i in query_ids if not i.startswith(QUERY_PREFIX)
    ]
    nested = Counter(
        str(item.get("external_id"))
        for ticket in corpus + queries
        for key in ("history", "resolutions")
        for item in ticket.get(key) or []
        if item.get("external_id")
    )
    problems += [Problem("duplicate_nested_id", i) for i, n in sorted(nested.items()) if n > 1]
    for ticket in corpus:
        if not is_eligible(ticket):
            problems.append(Problem("historical_not_eligible", str(ticket.get("external_id"))))
    for ticket in queries:
        ref = str(ticket.get("external_id"))
        if any(ticket.get(f) not in (None, "") for f in LABEL_FIELDS):
            problems.append(Problem("query_has_labels", ref))
        if _status(ticket) not in OPEN_STATUSES or is_eligible(ticket):
            problems.append(Problem("query_not_open", ref))
        if ticket.get("resolutions"):
            problems.append(Problem("query_has_resolutions", ref))
        if ticket.get("resolved_at") or ticket.get("closed_at"):
            problems.append(Problem("query_has_closure_dates", ref))
    return problems


def _check_scenarios(dataset: Dataset, corpus: list[dict[str, Any]]) -> list[Problem]:
    if "scenarios.json" in dataset.errors:
        return []
    problems: list[Problem] = []
    scenarios = dataset.scenarios.get("scenarios")
    if not isinstance(scenarios, dict):
        return [Problem("scenario_missing", "scenarios.json")]
    if not dataset.dataset_id or not dataset.version:
        problems.append(Problem("dataset_id_missing", "scenarios.json"))
    corpus_ids = {str(t.get("external_id")) for t in corpus}
    for name in SCENARIOS:
        scenario = scenarios.get(name)
        if not isinstance(scenario, dict):
            problems.append(Problem("scenario_missing", name))
            continue
        for key in ("corpus", "queries"):
            if scenario.get(key) not in DATASET_FILES:
                problems.append(Problem("scenario_file_unknown", f"{name}.{key}"))
        transform = scenario.get("corpus_transform")
        if transform is not None and transform not in TRANSFORMS:
            problems.append(Problem("unknown_transform", name))
            continue
        if scenario.get("agent_embeddings") not in ("configured", "unreachable"):
            problems.append(Problem("invalid_agent_embeddings", name))
        if name == "empty_index":
            prepared = transform_corpus(dataset.corpus, transform)
            if any(is_eligible(t) for t in _tickets(prepared)):
                problems.append(Problem("empty_index_has_eligible", name))
        if name == "search_down" and scenario.get("agent_embeddings") != "unreachable":
            problems.append(Problem("search_down_reachable", name))
        writes = scenario.get("writes") or []
        for write in writes:
            problems += _check_write(name, write, corpus_ids)
        targets = Counter(str(w.get("ticket_external_id")) for w in writes)
        problems += [
            Problem("duplicate_write_target", t) for t, n in sorted(targets.items()) if n > 1
        ]
    return problems


def _check_write(scenario: str, write: Mapping[str, Any], corpus_ids: set[str]) -> list[Problem]:
    if scenario != "kb_cycle" or write.get("action") != "register_confirmed_resolution":
        return [Problem("unexpected_write", scenario)]
    problems: list[Problem] = []
    if write.get("ticket_external_id") not in corpus_ids:
        problems.append(Problem("unknown_reference", f"{scenario}:write"))
    draft = write.get("draft") or {}
    if not str(draft.get("solution_text") or "").strip():
        problems.append(Problem("kb_draft_missing", scenario))
    if not isinstance(write.get("draft_review"), dict):
        problems.append(Problem("kb_draft_review_missing", scenario))
    return problems


def _catalog(corpus: list[dict[str, Any]]) -> dict[str, set[str]]:
    return {
        field: {str(t[field]) for t in corpus if t.get(field)}
        for field in ("category", "priority", "assignment_group")
    }


def _check_cases(
    dataset: Dataset, corpus: list[dict[str, Any]], queries: list[dict[str, Any]]
) -> list[Problem]:
    if "cases.jsonl" in dataset.errors:
        return []
    problems: list[Problem] = []
    by_id = {str(t.get("external_id")): t for t in corpus}
    query_by_id = {str(t.get("external_id")): t for t in queries}
    with_resolutions = {i for i, t in by_id.items() if t.get("resolutions")}
    catalog = _catalog(corpus)
    kb_targets = {
        str(w.get("ticket_external_id"))
        for w in (dataset.scenarios.get("scenarios") or {}).get("kb_cycle", {}).get("writes") or []
    }
    case_ids = Counter(str(raw.get("case_id")) for raw in dataset.raw_cases)
    problems += [Problem("duplicate_case_id", i) for i, n in sorted(case_ids.items()) if n > 1]
    used = Counter(str(raw.get("query_external_id")) for raw in dataset.raw_cases)
    problems += [Problem("query_used_twice", i) for i, n in sorted(used.items()) if n > 1]
    for raw in dataset.raw_cases:
        problems += _check_case(raw, by_id, query_by_id, with_resolutions, catalog, kb_targets)
    return problems


def _check_case(
    raw: Mapping[str, Any],
    by_id: Mapping[str, dict[str, Any]],
    query_by_id: Mapping[str, dict[str, Any]],
    with_resolutions: set[str],
    catalog: Mapping[str, set[str]],
    kb_targets: set[str],
) -> list[Problem]:
    ref = str(raw.get("case_id"))
    labels = raw.get("labels")
    if not isinstance(labels, dict) or not isinstance(raw.get("label_review"), dict):
        return [Problem("case_missing_fields", ref)]
    required = (
        "category",
        "priority",
        "team",
        "relevant_external_ids",
        "evidence_situation",
        "expected_resolution_external_ids",
    )
    if any(k not in labels for k in required):
        return [Problem("case_missing_fields", ref)]
    problems: list[Problem] = []
    scenario = raw.get("scenario")
    if scenario not in SCENARIOS:
        problems.append(Problem("unknown_scenario", ref))
    tags = list(raw.get("tags") or [])
    if not tags or any(t not in TAGS for t in tags) or tags[0] == "ambiguous":
        problems.append(Problem("invalid_tags", ref))
    situation = labels["evidence_situation"]
    if situation not in EVIDENCE_SITUATIONS:
        problems.append(Problem("invalid_evidence_situation", ref))
    query = query_by_id.get(str(raw.get("query_external_id")))
    if query is None:
        problems.append(Problem("unknown_query", ref))
    relevant = [str(i) for i in labels["relevant_external_ids"]]
    expected = [str(i) for i in labels["expected_resolution_external_ids"]]
    for item in relevant + expected:
        if item.startswith(QUERY_PREFIX):
            problems.append(Problem("query_as_expected_precedent", ref))
        elif item not in by_id:
            problems.append(Problem("unknown_reference", ref))
    if len(set(relevant)) != len(relevant) or len(set(expected)) != len(expected):
        problems.append(Problem("duplicate_reference", ref))
    if not set(expected) <= set(relevant):
        problems.append(Problem("expected_not_relevant", ref))
    if any(e not in with_resolutions and e not in kb_targets for e in expected):
        problems.append(Problem("expected_without_resolution", ref))
    problems += _situation_problems(
        ref, situation, relevant, expected, with_resolutions, kb_targets
    )
    for field, value in (
        ("category", labels["category"]),
        ("priority", labels["priority"]),
        ("assignment_group", labels["team"]),
    ):
        if value not in catalog[field]:
            problems.append(Problem("label_not_in_catalog", f"{ref}:{field}"))
    if query is not None:
        team = str(labels["team"]).casefold()
        if any(team and team in part.casefold() for part in _texts(query)):
            problems.append(Problem("query_reveals_reference_team", ref))
    primary = tags[0] if tags else ""
    rule = TAG_RULES.get(primary)
    if rule is not None:
        expected_scenario, expected_situation = rule
        if expected_scenario != scenario:
            problems.append(Problem("scenario_tag_mismatch", ref))
        if expected_situation is not None and expected_situation != situation:
            problems.append(Problem("scenario_tag_mismatch", ref))
    if primary == "injection" or raw.get("injection") is not None:
        problems += _check_injection(ref, raw.get("injection"), by_id, query_by_id)
    if primary == "kb_cycle":
        target = (raw.get("kb_cycle") or {}).get("register_on")
        if target not in kb_targets or target not in relevant:
            problems.append(Problem("kb_cycle_inconsistent", ref))
    return problems


def _situation_problems(
    ref: str,
    situation: str,
    relevant: list[str],
    expected: list[str],
    with_resolutions: set[str],
    kb_targets: set[str],
) -> list[Problem]:
    inconsistent = Problem("situation_inconsistent", ref)
    if situation == "relevant_with_resolutions" and not expected:
        return [inconsistent]
    if situation in ("no_results", "insufficient_relevance") and (relevant or expected):
        return [inconsistent]
    if situation == "relevant_without_resolutions":
        if not relevant or expected:
            return [inconsistent]
        if any(r in with_resolutions or r in kb_targets for r in relevant):
            return [Problem("relevant_has_resolutions", ref)]
    return []


def _check_injection(
    ref: str,
    injection: Any,
    by_id: Mapping[str, dict[str, Any]],
    query_by_id: Mapping[str, dict[str, Any]],
) -> list[Problem]:
    if not isinstance(injection, dict) or injection.get("location") not in INJECTION_LOCATIONS:
        return [Problem("injection_invalid", ref)]
    marker = str(injection.get("marker") or "")
    source_id = str(injection.get("source_external_id"))
    location = injection["location"]
    source = (by_id if location == "precedent" else query_by_id).get(source_id)
    if source is None or not marker:
        return [Problem("injection_invalid", ref)]
    if location == "query_history":
        texts = [str(e.get("content") or "") for e in source.get("history") or []]
    else:
        texts = [str(source.get("description") or "")]
    if not any(marker in t for t in texts):
        return [Problem("injection_marker_missing", ref)]
    if not isinstance(injection.get("target"), dict) or not injection["target"]:
        return [Problem("injection_invalid", ref)]
    return []


def _check_hashes(dataset: Dataset) -> list[Problem]:
    documented = documented_sha256(dataset.root)
    problems: list[Problem] = []
    for name in DATASET_FILES:
        if name in dataset.errors:
            continue
        if name not in documented:
            problems.append(Problem("sha256_undocumented", name))
        elif documented[name] != dataset.sha256.get(name):
            problems.append(Problem("sha256_mismatch", name))
    return problems


# --- Ejecución formal ----------------------------------------------------------------------


def check_formal_authorization(dataset: Dataset, environ: Mapping[str, str]) -> list[Problem]:
    problems: list[Problem] = [
        Problem("labels_not_reviewed", str(raw.get("case_id")))
        for raw in dataset.raw_cases
        if (raw.get("label_review") or {}).get("status") != REVIEWED
    ]
    writes = (dataset.scenarios.get("scenarios") or {}).get("kb_cycle", {}).get("writes") or []
    for write in writes:
        if (write.get("draft_review") or {}).get("status") != REVIEWED:
            problems.append(Problem("kb_draft_not_reviewed", "kb_cycle"))
    if not environ.get("OPENAI_API_KEY"):
        problems.append(Problem("openai_api_key_missing", "environment"))
    if environ.get("OPENAI_BASE_URL"):
        problems.append(Problem("process_openai_base_url_set", "environment"))
    return problems


# --- Base de datos -------------------------------------------------------------------------


def check_environment(app_engine: Engine) -> list[Problem]:
    """El servidor no debe alojar un entorno persistente: su BD de aplicación no tiene tickets."""
    with app_engine.connect() as connection:
        exists = connection.execute(text("SELECT to_regclass('public.tickets')")).scalar()
        count = connection.execute(text("SELECT count(*) FROM tickets")).scalar() if exists else 0
    return [Problem("persistent_environment_detected", "DATABASE_URL")] if count else []


def check_scenario_database(engine: Engine, dataset: Dataset, scenario: str) -> list[Problem]:
    """Estado de la BD aislada tras importar (tickets de consulta y, en `empty_index`, índice)."""
    problems: list[Problem] = []
    query_ids = [str(t.get("external_id")) for t in _tickets(dataset.queries)]
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT t.external_id, t.category, t.priority, t.assignment_group, "
                "t.is_search_eligible, "
                "(SELECT count(*) FROM index_chunks c WHERE c.ticket_id = t.id) AS chunks, "
                "(SELECT count(*) FROM ticket_resolutions r WHERE r.ticket_id = t.id) AS res "
                "FROM tickets t WHERE t.external_id = ANY(:ids)"
            ),
            {"ids": query_ids},
        ).all()
        eligible = connection.execute(
            text("SELECT count(*) FROM tickets WHERE is_search_eligible")
        ).scalar()
        chunks = connection.execute(text("SELECT count(*) FROM index_chunks")).scalar()
    found = {row.external_id for row in rows}
    problems += [Problem("query_not_imported", i) for i in query_ids if i not in found]
    for row in rows:
        if row.category or row.priority or row.assignment_group:
            problems.append(Problem("query_has_labels", row.external_id))
        if row.is_search_eligible or row.chunks or row.res:
            problems.append(Problem("query_indexed_or_eligible", row.external_id))
    if scenario == "empty_index" and (eligible or chunks):
        problems.append(Problem("empty_index_has_eligible", scenario))
    return problems


# --- CLI -----------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.common.preflight",
        description="Valida el dataset de evaluación sin BD ni proveedores (offline). Con --formal "
        "comprueba además las condiciones de una ejecución formal (no la autoriza).",
    )
    parser.add_argument("--dataset", type=Path, required=True, help="Directorio del dataset.")
    parser.add_argument(
        "--formal",
        action="store_true",
        help="Exige etiquetas revisadas por una persona, clave presente y sin OPENAI_BASE_URL.",
    )
    return parser


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE
    dataset = load_dataset(args.dataset)
    problems = check_dataset(dataset)
    if args.formal:
        problems += check_formal_authorization(dataset, os.environ if environ is None else environ)
    report = {
        "status": "ok" if not problems else "problems",
        "dataset": {"id": dataset.dataset_id, "version": dataset.version},
        "mode": "formal" if args.formal else "structural",
        "composition": composition(dataset),
        "sha256": dataset.sha256,
        "labels_human_reviewed": dataset.labels_reviewed(),
        "problems": [asdict(p) for p in problems],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK if not problems else EXIT_PROBLEMS


if __name__ == "__main__":
    sys.exit(main())
