"""Revisión humana reproducible del juez de fundamentación (T051; D-08; evaluation.md §2).

- Muestra **aleatoria estratificada** por agente × situación de evidencia, con **semilla
  registrada**; tamaño = máx(⌈20 %⌉ de las afirmaciones juzgadas, 30), o todas si hay menos de 30.
  Reparto proporcional por estrato (restos mayores) y orden canónico por `claim_id` antes de
  muestrear: la misma semilla y población dan la misma muestra.
- Plantilla `reports/evals/human-review-<run_id>.json` con IDs (sin textos) y **sin** el veredicto
  del juez, para no sesgar al revisor.
- `show`: consulta reproducible de la afirmación y sus evidencias en la BD aislada conservada (solo
  por consola; nunca se escribe en informes).
- `agreement`: porcentaje de acuerdo y κ de Cohen entre juez y revisor sobre las anotadas.

"""

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text

from evals.assistant.judge import collect_claims
from evals.assistant.observations import extract_observation
from evals.common.database import EvalDatabaseServer, ScenarioWorld, scenario_settings
from evals.common.dataset import load_dataset
from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.tickets.views import UserRef

MIN_SAMPLE = 30
SAMPLE_FRACTION = 0.2
VERDICTS = ("supported", "not_supported")


@dataclass(frozen=True)
class PopulationClaim:
    claim_id: str
    case_id: str
    agent: str
    situation: str

    @property
    def stratum(self) -> str:
        return f"{self.agent}|{self.situation}"


def sample_size(judged: int) -> int:
    if judged < MIN_SAMPLE:
        return judged
    return max(math.ceil(SAMPLE_FRACTION * judged), MIN_SAMPLE)


def _allocation(strata: Mapping[str, int], size: int) -> dict[str, int]:
    total = sum(strata.values())
    quotas = {k: size * n / total for k, n in strata.items()}
    allocated = {k: math.floor(q) for k, q in quotas.items()}
    remaining = size - sum(allocated.values())
    for key in sorted(quotas, key=lambda k: (-(quotas[k] - allocated[k]), k))[:remaining]:
        allocated[key] += 1
    return allocated


def stratified_sample(claims: Sequence[PopulationClaim], seed: int) -> list[PopulationClaim]:
    ordered = sorted(claims, key=lambda c: (c.case_id, c.claim_id))
    size = sample_size(len(ordered))
    if size >= len(ordered):
        return ordered
    groups: dict[str, list[PopulationClaim]] = defaultdict(list)
    for claim in ordered:
        groups[claim.stratum].append(claim)
    allocation = _allocation({k: len(v) for k, v in groups.items()}, size)
    rng = random.Random(seed)
    chosen: list[PopulationClaim] = []
    for key in sorted(groups):
        chosen.extend(rng.sample(groups[key], allocation[key]))
    return sorted(chosen, key=lambda c: (c.case_id, c.claim_id))


def build_template(
    run_id: str, sample: Sequence[PopulationClaim], *, seed: int, population_size: int
) -> dict[str, Any]:
    strata: dict[str, int] = defaultdict(int)
    for claim in sample:
        strata[claim.stratum] += 1
    return {
        "run_id": run_id,
        "method": "stratified_random",
        "strata_by": ["agent", "evidence_situation"],
        "seed": seed,
        "population": population_size,
        "size": len(sample),
        "size_rule": "max(ceil(20% de las afirmaciones juzgadas), 30); todas si < 30",
        "strata": dict(sorted(strata.items())),
        "reviewer": None,
        "reviewed_at": None,
        "instructions": "Para cada claim_id, consulta la afirmación y sus evidencias con "
        "`python -m evals.assistant.human_review show` y anota human_verdict con "
        "'supported' o 'not_supported' según la rúbrica de prompts/judge.md.",
        "claims": [
            {
                "claim_id": c.claim_id,
                "case_id": c.case_id,
                "agent": c.agent,
                "situation": c.situation,
                "human_verdict": None,
            }
            for c in sample
        ],
    }


def write_template(template: Mapping[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"human-review-{template['run_id']}.json"
    if path.exists():
        raise FileExistsError("la plantilla ya existe: no se sobrescriben anotaciones")
    path.write_text(
        json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def cohen_kappa(judge: Sequence[str], human: Sequence[str]) -> float | None:
    """κ de Cohen para dos evaluadores; `None` si el acuerdo esperado es 1 (indefinido)."""
    n = len(judge)
    if n == 0 or n != len(human):
        return None
    observed = sum(1 for a, b in zip(judge, human, strict=True) if a == b) / n
    expected = sum((judge.count(v) / n) * (human.count(v) / n) for v in VERDICTS)
    if math.isclose(expected, 1.0):
        return None
    return (observed - expected) / (1 - expected)


def agreement(
    template: Mapping[str, Any], judge_verdicts: Mapping[tuple[str, str], str | None]
) -> dict[str, Any]:
    pairs: list[tuple[str, str]] = []
    excluded = {"not_annotated": 0, "judge_without_verdict": 0}
    for claim in template.get("claims") or []:
        human = claim.get("human_verdict")
        # `claim_id` se repite entre escenarios (cada BD numera sus análisis desde 1): la clave
        # de una afirmación es (case_id, claim_id).
        judge = judge_verdicts.get((str(claim.get("case_id")), str(claim.get("claim_id"))))
        if human not in VERDICTS:
            excluded["not_annotated"] += 1
        elif judge not in VERDICTS:
            excluded["judge_without_verdict"] += 1
        else:
            pairs.append((str(judge), str(human)))
    compared = len(pairs)
    kappa = cohen_kappa([j for j, _ in pairs], [h for _, h in pairs]) if pairs else None
    return {
        "run_id": template.get("run_id"),
        "method": template.get("method"),
        "seed": template.get("seed"),
        "size": template.get("size"),
        "reviewer": template.get("reviewer"),
        "reviewed_at": template.get("reviewed_at"),
        "compared": compared,
        "excluded": excluded,
        "percent_agreement": round(sum(1 for j, h in pairs if j == h) / compared, 4)
        if compared
        else None,
        "cohen_kappa": None if kappa is None else round(kappa, 4),
        "kappa_note": None
        if kappa is not None or not compared
        else "κ indefinido: acuerdo esperado igual a 1 (una sola clase)",
    }


# --- CLI -------------------------------------------------------------------------------------


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _judge_verdicts(report: Mapping[str, Any]) -> dict[tuple[str, str], str | None]:
    judge = (report.get("metrics") or {}).get("groundedness") or {}
    claims = (report.get("judge") or {}).get("claims") or judge.get("claims") or []
    return {(str(c.get("case_id")), str(c["claim_id"])): c.get("verdict") for c in claims}


def resolve_case_row(
    report: Mapping[str, Any], claim_id: str, case_id: str | None = None
) -> tuple[Mapping[str, Any] | None, str | None]:
    """Caso del `claim_id`; `analysis_id` se repite entre BD de escenarios, así que se desambigua
    por `--case`, por el `case_id` registrado de la afirmación del juez o por unicidad."""
    analysis_id = int(claim_id.split(":", 1)[0])
    rows = [c for c in report.get("cases") or [] if c.get("analysis_id") == analysis_id]
    if case_id is None:
        judged = (report.get("judge") or {}).get("claims") or []
        owners = sorted({str(c.get("case_id")) for c in judged if c.get("claim_id") == claim_id})
        if len(owners) > 1:
            return None, f"claim_id ambiguo entre escenarios; indica --case ({', '.join(owners)})."
        case_id = owners[0] if owners else None
    if case_id is not None:
        rows = [c for c in rows if c.get("case_id") == case_id]
    if len(rows) == 1:
        return rows[0], None
    if not rows:
        return None, "Análisis o BD aislada no disponibles (¿se eliminó la BD de la ejecución?)."
    names = ", ".join(str(c.get("case_id")) for c in rows)
    return None, f"claim_id ambiguo entre escenarios; indica --case ({names})."


def show(report: Mapping[str, Any], claim_id: str, case_id: str | None = None) -> int:
    """Muestra por consola la afirmación y sus evidencias desde la BD aislada conservada."""
    analysis_id = int(claim_id.split(":", 1)[0])
    row, problem = resolve_case_row(report, claim_id, case_id)
    database = (report.get("databases") or {}).get(row["scenario"]) if row else None
    if row is None or not database:
        print(problem or "Análisis o BD aislada no disponibles.")
        return 1
    dataset = load_dataset(Path(str(report.get("dataset_path"))))
    case = next(c for c in dataset.cases() if c.case_id == row["case_id"])
    base = Settings()  # type: ignore[call-arg]
    server = EvalDatabaseServer(base)
    url = server.url(database)
    server.close()
    settings = scenario_settings(base, url).model_copy(
        update={"embedding_provider": "none", "llm_provider": "none"}
    )
    deps = build_dependencies(settings)
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            ids = {
                r[0]: int(r[1])
                for r in connection.execute(text("SELECT external_id, id FROM tickets"))
            }
        world = ScenarioWorld(row["scenario"], database, url, engine, deps, UserRef(0, ""), ids, {})
        observation = extract_observation(world, case, analysis_id)
        claim = next(
            (c for c in collect_claims(world, observation) if c.claim_id == claim_id), None
        )
        if claim is None:
            print("Afirmación no encontrada en el análisis.")
            return 1
        print(f"Afirmación {claim.claim_id} ({claim.agent}, {claim.situation}):\n{claim.text}\n")
        for number, evidence in enumerate(claim.evidence, start=1):
            print(f"--- Evidencia citada {number} ---\n{evidence}\n")
        return 0
    finally:
        deps.close()
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.assistant.human_review",
        description="Revisión humana reproducible del juez: consulta de afirmaciones y cálculo "
        "de acuerdo (porcentaje y κ de Cohen).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    show_cmd = sub.add_parser("show", help="Muestra una afirmación y sus evidencias (consola).")
    show_cmd.add_argument("--report", type=Path, required=True, help="assistant-<ts>.json")
    show_cmd.add_argument("--claim", required=True, help="claim_id de la plantilla.")
    show_cmd.add_argument(
        "--case", default=None, help="case_id (opcional; desambigua si el análisis se repite)."
    )
    agree = sub.add_parser("agreement", help="Calcula el acuerdo juez-revisor.")
    agree.add_argument("--report", type=Path, required=True, help="assistant-<ts>.json")
    agree.add_argument("--review", type=Path, required=True, help="human-review-<run_id>.json")
    agree.add_argument("--out", type=Path, required=True, help="Directorio del resumen.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else 2
    report = _load(args.report)
    if args.command == "show":
        return show(report, args.claim, args.case)
    result = agreement(_load(args.review), _judge_verdicts(report))
    result["computed_at"] = datetime.now(UTC).isoformat()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"human-review-{result['run_id']}-agreement.json"
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
