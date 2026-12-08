"""`python -m evals.assistant.run`: evaluación extremo a extremo del asistente (T050; §2–§3).

Por escenario (`main`, `empty_index`, `search_down`, `kb_cycle`): BD aislada `ia_eval_*`, migración,
importación con la CLI de 001, usuario de evaluación y `AnalysisOrchestrator.analyze` real por caso.
`kb_cycle` registra antes la resolución confirmada en X con `ResolutionService.register_confirmed`
(I4-A). Las métricas se calculan desde los análisis y trazas **persistidos**. Con el juez (por
defecto) se juzgan las causas y pasos mostrados y se genera la plantilla de revisión humana.

Sin `--authorize-provider-run` solo se valida el dataset y se muestra el plan (0 llamadas).
"""

import argparse
import random
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from evals.assistant import judge as judge_module
from evals.assistant.human_review import (
    PopulationClaim,
    build_template,
    stratified_sample,
    write_template,
)
from evals.assistant.metrics import case_rows, compute_metrics
from evals.assistant.observations import CaseObservation, error_observation, extract_observation
from evals.common import execution as ex
from evals.common.database import (
    DraftNotReviewed,
    EvalDatabaseServer,
    ScenarioWorld,
    apply_writes,
    database_head,
    prepare_scenario,
)
from evals.common.dataset import SCENARIOS, Case, Dataset
from evals.common.preflight import Problem
from evals.common.registry import (
    build_registry,
    ensure_no_free_text,
    record_models_returned,
    write_report,
)
from incident_assistant.config import Settings
from incident_assistant.orchestration.audit import StaleExecution

KIND = "assistant_eval"


def cases_by_scenario(dataset: Dataset) -> dict[str, list[Case]]:
    grouped: dict[str, list[Case]] = {scenario: [] for scenario in SCENARIOS}
    for case in dataset.cases():
        grouped[case.scenario].append(case)
    return grouped


def analyze_case(world: ScenarioWorld, case: Case) -> CaseObservation:
    orchestrator = world.deps.analysis_orchestrator
    if orchestrator is None:
        return error_observation(case, "llm_not_configured")
    try:
        detail = orchestrator.analyze(world.ticket_id(case.query_external_id), world.user)
    except StaleExecution as stale:
        analysis_id = getattr(stale, "analysis_id", None)
        if analysis_id is None:
            return error_observation(case, "StaleExecution")
        return extract_observation(world, case, int(analysis_id))
    except Exception as error:  # cualquier excepción cuenta como error del caso (no se excluye)
        return error_observation(case, type(error).__name__)
    return extract_observation(world, case, detail.analysis_id)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.assistant.run",
        description="Evaluación del asistente por escenarios aislados con proveedores reales "
        "(AnalysisOrchestrator real); métricas desde análisis y trazas persistidos.",
    )
    ex.add_common_arguments(parser)
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="No ejecuta el juez de fundamentación (la métrica queda no medida).",
    )
    parser.add_argument(
        "--review-seed",
        type=int,
        default=None,
        help="Semilla de la muestra de revisión humana (por defecto, aleatoria y registrada).",
    )
    parser.add_argument(
        "--drop-databases",
        action="store_true",
        help="Elimina las BD ia_eval_* al terminar (impide la revisión humana).",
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
    grouped = cases_by_scenario(dataset)
    if not args.authorize_provider_run:
        ex.print_plan(
            KIND,
            dataset,
            {
                "scenarios": {name: [c.case_id for c in cases] for name, cases in grouped.items()},
                "judge": not args.no_judge,
                "databases": "se conservan para la revisión humana salvo --drop-databases",
            },
        )
        return ex.EXIT_OK
    problems = ex.formal_problems(dataset)
    if problems:
        ex.report_problems("formal", problems)
        return ex.EXIT_PREFLIGHT
    return run(dataset, grouped, args)


def run(dataset: Dataset, grouped: dict[str, list[Case]], args: argparse.Namespace) -> int:
    settings = Settings()  # type: ignore[call-arg]
    server = EvalDatabaseServer(settings)
    run_id = uuid.uuid4().hex
    databases: dict[str, str | None] = {}
    try:
        problems = ex.environment_problems(server.app_engine())
        if problems:
            ex.report_problems("environment", problems)
            return ex.EXIT_PREFLIGHT
        started = datetime.now(UTC)
        observations: dict[str, CaseObservation] = {}
        judged: list[judge_module.JudgeResult] = []
        writes: list[dict[str, Any]] = []
        migration_head: str | None = None
        eval_user: str | None = None
        for scenario in SCENARIOS:
            cases = grouped[scenario]
            if not cases:
                continue
            world = prepare_scenario(
                server,
                dataset,
                scenario,
                settings,
                run_id=run_id,
                username=f"evaluacion.{run_id[:8]}",
            )
            databases[scenario] = world.database
            try:
                if world.problems:
                    ex.report_problems(f"database:{scenario}", world.problems)
                    return ex.EXIT_PREFLIGHT
                migration_head = database_head(world.engine)
                eval_user = world.user.display_name
                try:
                    writes += apply_writes(world, dataset)
                except DraftNotReviewed:
                    ex.report_problems("formal", [Problem("kb_draft_not_reviewed", scenario)])
                    return ex.EXIT_PREFLIGHT
                for case in cases:
                    observations[case.case_id] = analyze_case(world, case)
                if not args.no_judge and world.deps.llm_provider is not None:
                    claims = [
                        c
                        for case in cases
                        for c in judge_module.collect_claims(world, observations[case.case_id])
                    ]
                    judged += judge_module.judge_all(world.deps.llm_provider, claims, settings)
            finally:
                world.close()
        all_cases = [c for scenario in SCENARIOS for c in grouped[scenario]]
        judge_summary = None if args.no_judge else judge_module.summarize(judged)
        record = build_registry(
            KIND,
            dataset,
            settings,
            comparison_kind=args.comparison_kind,
            started_at=started,
            git_commit=args.git_commit,
            migration_head=migration_head,
            eval_user=eval_user,
            judge=None if args.no_judge else judge_module.judge_block(settings),
        )
        record["run_id"] = run_id
        record["dataset_path"] = str(args.dataset)
        record["databases"] = {} if args.drop_databases else databases
        record["scenario_writes"] = writes
        record.update(
            compute_metrics(
                all_cases, observations, top_k=settings.search_default_top_k, judge=judge_summary
            )
        )
        record_models_returned(
            record, [(s.agent, s.model_returned) for o in observations.values() for s in o.stages]
        )
        record["cases"] = case_rows(all_cases, observations)
        if judge_summary is not None:
            record["judge"] = {
                k: judge_summary[k]
                for k in ("claims", "models_returned", "tokens", "failure_codes")
            }
            review = human_review_template(run_id, judge_summary, args.review_seed)
            if review is not None:
                review_path = write_template(review, args.out)
                record["metrics"]["groundedness"]["human_review"] = {
                    "template": review_path.name,
                    "method": review["method"],
                    "seed": review["seed"],
                    "size": review["size"],
                    "population": review["population"],
                    "status": "pending_annotation",
                    "percent_agreement": None,
                    "cohen_kappa": None,
                }
        record["finished_at"] = datetime.now(UTC).isoformat()
        ensure_no_free_text(record, dataset)
        path = write_report(record, args.out, "assistant")
        print(f"Registro de evaluación: {path}")
        return ex.EXIT_OK
    finally:
        if args.drop_databases:
            for name in databases.values():
                if name:
                    server.drop(name)
        server.close()


def human_review_template(
    run_id: str, judge_summary: dict[str, Any], seed: int | None
) -> dict[str, Any] | None:
    population = [
        PopulationClaim(c["claim_id"], c["case_id"], c["agent"], c["situation"])
        for c in judge_summary["claims"]
        if c["status"] == "judged"
    ]
    if not population:
        return None
    chosen_seed = seed if seed is not None else random.SystemRandom().randrange(1, 2**31)
    sample = stratified_sample(population, chosen_seed)
    return build_template(run_id, sample, seed=chosen_seed, population_size=len(population))


if __name__ == "__main__":
    sys.exit(main())
