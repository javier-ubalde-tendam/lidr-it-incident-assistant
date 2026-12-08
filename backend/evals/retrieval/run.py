"""`python -m evals.retrieval.run`: evaluación de `RetrievalService` sobre el escenario `main`.

Compartida con T135 de 001 (un único arnés): consultas derivadas de `cases.jsonl` (casos del
escenario `main`), búsqueda directa por el ticket de consulta con `top_k = SEARCH_DEFAULT_TOP_K` y
embeddings reales. Escribe `retrieval-<timestamp>.json` sin umbrales, con el registro de T048 y los
metadatos que exige T135 (modelo y dimensiones de embeddings, `chunker_version`, hash del dataset y
commit). Se ejecuta **una sola vez** en la línea base (T053).
"""

import argparse
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from evals.common import execution as ex
from evals.common.database import (
    EvalDatabaseServer,
    ScenarioWorld,
    database_head,
    prepare_scenario,
)
from evals.common.dataset import Case, Dataset
from evals.common.registry import build_registry, ensure_no_free_text, write_report
from evals.retrieval.metrics import RetrievalQuery, aggregate, per_query
from incident_assistant.config import Settings
from incident_assistant.embeddings.providers.base import EmbeddingProviderError
from incident_assistant.retrieval.models import SearchRequest

SCENARIO = "main"
KIND = "retrieval_eval"


def evaluable_cases(dataset: Dataset) -> tuple[list[Case], dict[str, int]]:
    """Casos del escenario `main`; los demás se excluyen por motivo (no por resultado)."""
    included: list[Case] = []
    excluded: dict[str, int] = {}
    for case in dataset.cases():
        if case.scenario == SCENARIO:
            included.append(case)
        else:
            reason = f"scenario_{case.scenario}"
            excluded[reason] = excluded.get(reason, 0) + 1
    return included, excluded


def search_case(world: ScenarioWorld, case: Case, top_k: int) -> RetrievalQuery:
    relevant = frozenset(case.labels.relevant_external_ids)
    try:
        response = world.deps.retrieval_service.search(
            SearchRequest(ticket_id=world.ticket_id(case.query_external_id), top_k=top_k)
        )
    except EmbeddingProviderError as error:
        return RetrievalQuery(
            case.case_id,
            case.query_external_id,
            relevant,
            (),
            status="failed",
            error_code=getattr(error, "code", type(error).__name__),
        )
    retrieved = tuple(
        world.external_id(r.ticket_id) or f"id:{r.ticket_id}" for r in response.results
    )
    return RetrievalQuery(
        case.case_id, case.query_external_id, relevant, retrieved, status=response.status
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.retrieval.run",
        description="Evaluación de recuperación (Recall@K, Precision@K, MRR, autorrecuperación) "
        "sobre el escenario main con embeddings reales; compartida con T135 de 001.",
    )
    ex.add_common_arguments(parser)
    parser.add_argument(
        "--keep-databases",
        action="store_true",
        help="Conserva la BD ia_eval_* del escenario (por defecto se elimina al terminar).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = ex.parse(build_parser(), argv)
    if isinstance(args, int):
        return args
    dataset, problems = ex.structural_preflight(args.dataset)
    if problems:
        ex.report_problems("structural", problems)
        return ex.EXIT_PREFLIGHT
    cases, excluded = evaluable_cases(dataset)
    if not args.authorize_provider_run:
        ex.print_plan(
            KIND,
            dataset,
            {"scenario": SCENARIO, "queries": len(cases), "excluded": excluded},
        )
        return ex.EXIT_OK
    problems = ex.formal_problems(dataset)
    if problems:
        ex.report_problems("formal", problems)
        return ex.EXIT_PREFLIGHT
    return run(dataset, cases, excluded, args)


def run(
    dataset: Dataset, cases: list[Case], excluded: dict[str, int], args: argparse.Namespace
) -> int:
    settings = Settings()  # type: ignore[call-arg]
    server = EvalDatabaseServer(settings)
    world: ScenarioWorld | None = None
    try:
        problems = ex.environment_problems(server.app_engine())
        if problems:
            ex.report_problems("environment", problems)
            return ex.EXIT_PREFLIGHT
        started = datetime.now(UTC)
        run_id = uuid.uuid4().hex
        world = prepare_scenario(
            server, dataset, SCENARIO, settings, run_id=run_id, username=f"evaluacion.{run_id[:8]}"
        )
        if world.problems:
            ex.report_problems("database", world.problems)
            return ex.EXIT_PREFLIGHT
        top_k = settings.search_default_top_k
        queries = [search_case(world, case, top_k) for case in cases]
        record = build_registry(
            KIND,
            dataset,
            settings,
            comparison_kind=args.comparison_kind,
            started_at=started,
            git_commit=args.git_commit,
            migration_head=database_head(world.engine),
            eval_user=world.user.display_name,
        )
        record["run_id"] = run_id
        record["scenario"] = SCENARIO
        record["databases"] = {SCENARIO: world.database if args.keep_databases else None}
        record["t135"] = t135_metadata(record)
        record["metrics"] = {"retrieval": aggregate(queries, top_k), "excluded_cases": excluded}
        record["queries"] = per_query(queries, top_k)
        record["finished_at"] = datetime.now(UTC).isoformat()
        ensure_no_free_text(record, dataset)
        path = write_report(record, args.out, "retrieval")
        print(f"Informe de recuperación: {path}")
        return ex.EXIT_OK
    finally:
        if world is not None:
            world.close()
            if not args.keep_databases:
                server.drop(world.database)
        server.close()


def t135_metadata(record: dict[str, Any]) -> dict[str, Any]:
    """Metadatos exigidos por T135 de 001 y equivalencia de rutas documentada."""
    config = record["config"]
    return {
        "embedding_model": config["embedding_model"],
        "embedding_dimensions": config["embedding_dimensions"],
        "chunker_version": config["chunker_version"],
        "dataset_sha256": record["dataset"]["sha256"],
        "git_commit": record["system"]["git_commit"],
        "path_equivalence": {
            "evals/retrieval/corpus.json": "evals/datasets/synthetic-v1/corpus.json",
            "evals/retrieval/queries.jsonl": (
                "evals/datasets/synthetic-v1/queries.json + cases.jsonl"
            ),
            "evals/retrieval/run_retrieval_eval.py": "python -m evals.retrieval.run",
        },
    }


if __name__ == "__main__":
    sys.exit(main())
