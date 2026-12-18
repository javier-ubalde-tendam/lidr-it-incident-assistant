"""`python -m evals.assistant.compare`: comparación de dos ejecuciones (T052; evaluation.md §4).

Produce `comparison-<timestamp>.json` y `.md` con, por métrica, `baseline`, `run` y `delta` (con
numeradores y denominadores), y los casos cuyo resultado cambió. Distingue:

- `regression` (FR-046.5, SC-012c): misma configuración y dataset tras un cambio del sistema.
- `configuration` (D-01): mismo dataset y metodología con otra configuración (modelo, razonamiento).

Anota las diferencias de dataset, metodología, configuración, sistema y modelos devueltos. Si el
dataset, la metodología o el tipo de evaluación difieren —o una `regression` tiene otra
configuración— la comparación se marca **no comparable** y no se calculan deltas: nunca se presenta
como una regresión comparable. No emite veredictos de calidad.
"""

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_USAGE = 2
METRIC_KEYS = frozenset({"value", "numerator", "denominator"})
SCALAR_SKIP = frozenset({"invariant", "n", "k"})
CASE_FIELDS = ("status", "reason")


def _flatten(prefix: str, node: Any, out: dict[str, Any]) -> None:
    if isinstance(node, Mapping):
        if set(node) >= METRIC_KEYS:
            out[prefix] = {k: node.get(k) for k in ("value", "numerator", "denominator")}
            return
        for key, value in node.items():
            if key in SCALAR_SKIP:
                continue
            _flatten(f"{prefix}.{key}" if prefix else str(key), value, out)
    elif isinstance(node, bool):
        return
    elif isinstance(node, int | float) or node is None:
        out[prefix] = node


def flatten_metrics(record: Mapping[str, Any]) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    _flatten("", record.get("metrics") or {}, flat)
    _flatten("counts", record.get("counts") or {}, flat)
    return flat


def _number(entry: Any) -> float | None:
    value = entry.get("value") if isinstance(entry, Mapping) else entry
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def metric_deltas(baseline: Mapping[str, Any], run: Mapping[str, Any]) -> dict[str, Any]:
    base, new = flatten_metrics(baseline), flatten_metrics(run)
    result: dict[str, Any] = {}
    for key in sorted(set(base) | set(new)):
        b, r = base.get(key), new.get(key)
        bn, rn = _number(b), _number(r)
        delta = None if bn is None or rn is None else round(rn - bn, 6)
        result[key] = {"baseline": b, "run": r, "delta": delta}
    return result


def _differences(prefix: str, a: Any, b: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        for key in sorted(set(a) | set(b)):
            _differences(f"{prefix}.{key}", a.get(key), b.get(key), out)
    elif a != b:
        out.append({"field": prefix, "baseline": a, "run": b})


def _diff(field: str, baseline: Mapping[str, Any], run: Mapping[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    _differences(field, baseline.get(field) or {}, run.get(field) or {}, found)
    return found


def changed_cases(baseline: Mapping[str, Any], run: Mapping[str, Any]) -> list[dict[str, Any]]:
    before = {c["case_id"]: c for c in baseline.get("cases") or []}
    after = {c["case_id"]: c for c in run.get("cases") or []}
    changes: list[dict[str, Any]] = []
    for case_id in sorted(set(before) | set(after)):
        b, r = before.get(case_id, {}), after.get(case_id, {})
        fields: dict[str, tuple[Any, Any]] = {}
        for key in (*CASE_FIELDS, "errors"):
            fields[key] = (b.get(key), r.get(key))
        for key in sorted(set(b.get("predicted") or {}) | set(r.get("predicted") or {})):
            fields[f"predicted.{key}"] = (
                (b.get("predicted") or {}).get(key),
                (r.get("predicted") or {}).get(key),
            )
        for field in sorted(fields):
            old, new = fields[field]
            if old != new:
                changes.append({"case_id": case_id, "field": field, "baseline": old, "run": new})
    return changes


JUDGE_PROMPT_FIELD = "config.judge.prompt_version"


def _models_returned(config_diffs: list[dict[str, Any]]) -> tuple[list[Any], list[Any]]:
    returned = [d for d in config_diffs if d["field"].endswith(".models_returned")]
    others = [d for d in config_diffs if not d["field"].endswith(".models_returned")]
    return returned, others


def compare(
    baseline: Mapping[str, Any], run: Mapping[str, Any], *, kind: str | None = None
) -> dict[str, Any]:
    comparison_kind = kind or (
        run.get("comparison_kind") if run.get("comparison_kind") != "baseline" else "regression"
    )
    blocking: list[str] = []
    if baseline.get("kind") != run.get("kind"):
        blocking.append("kind_differs")
    dataset_diffs = _diff("dataset", baseline, run)
    if any(d["field"] != "dataset.labels_human_reviewed" for d in dataset_diffs):
        blocking.append("dataset_differs")
    methodology_diffs = _diff("methodology", baseline, run)
    if methodology_diffs:
        blocking.append("methodology_differs")
    returned, configuration = _models_returned(_diff("config", baseline, run))
    # T055: un cambio solo del prompt del juez se declara, pero no impide comparar ni es un
    # cambio del sistema evaluado (los agentes no cambian).
    judge_prompt = [d for d in configuration if d["field"] == JUDGE_PROMPT_FIELD]
    configuration = [d for d in configuration if d["field"] != JUDGE_PROMPT_FIELD]
    if comparison_kind == "regression" and configuration:
        blocking.append("configuration_differs_for_regression")
    system_diffs = _diff("system", baseline, run)
    notes = list(returned)
    notes.extend(
        {
            **d,
            "note": "prompt del juez distinto: la fundamentación mide el efecto del juez, "
            "no del sistema",
        }
        for d in judge_prompt
    )
    if any(d["field"] == "dataset.labels_human_reviewed" for d in dataset_diffs):
        notes.append(
            next(d for d in dataset_diffs if d["field"] == "dataset.labels_human_reviewed")
        )
    if not baseline.get("dataset", {}).get("labels_human_reviewed") or not run.get(
        "dataset", {}
    ).get("labels_human_reviewed"):
        notes.append(
            {
                "field": "dataset.labels_human_reviewed",
                "note": "etiquetas sin revisión humana en alguna ejecución",
            }
        )
    comparable = not blocking
    system_changed = bool(system_diffs) or any(
        d["field"].startswith("config.prompt_versions") for d in configuration
    )
    return {
        "comparison_kind": comparison_kind,
        "baseline": _identity(baseline),
        "run": _identity(run),
        "comparable": comparable,
        "blocking_differences": blocking,
        "dataset_differences": dataset_diffs,
        "methodology_differences": methodology_diffs,
        "configuration_differences": configuration,
        "system_differences": system_diffs,
        "comparability_notes": notes,
        "satisfies_sc_012c": comparable and comparison_kind == "regression" and system_changed,
        "metrics": metric_deltas(baseline, run) if comparable else None,
        "changed_cases": changed_cases(baseline, run) if comparable else None,
        "methodology_note": "Desviaciones por métrica y por caso sin veredicto de calidad "
        "(evaluation.md §4). Una comparación de configuración nunca acredita SC-012c.",
    }


def _identity(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "run_id": record.get("run_id"),
        "kind": record.get("kind"),
        "comparison_kind": record.get("comparison_kind"),
        "started_at": record.get("started_at"),
        "git_commit": (record.get("system") or {}).get("git_commit"),
    }


def _fmt(entry: Any) -> str:
    if isinstance(entry, Mapping):
        value = entry.get("value")
        shown = "—" if value is None else str(value)
        if entry.get("denominator") is not None:
            return f"{shown} ({entry.get('numerator')}/{entry.get('denominator')})"
        return shown
    return "—" if entry is None else str(entry)


def render_markdown(result: Mapping[str, Any]) -> str:
    lines = [
        f"# Comparación de ejecuciones ({result['comparison_kind']})",
        "",
        f"- Referencia: `{result['baseline']['run_id']}` · Ejecución: `{result['run']['run_id']}`",
        f"- Comparable: **{'sí' if result['comparable'] else 'no'}**",
    ]
    if result["blocking_differences"]:
        lines.append(
            "- Diferencias que impiden comparar: "
            + ", ".join(f"`{d}`" for d in result["blocking_differences"])
        )
    lines.append(f"- Acredita SC-012c: {'sí' if result['satisfies_sc_012c'] else 'no'}")
    for title, key in (
        ("Configuración", "configuration_differences"),
        ("Sistema", "system_differences"),
        ("Notas de comparabilidad", "comparability_notes"),
    ):
        if result.get(key):
            lines += ["", f"## {title}", ""]
            lines += [
                f"- `{d['field']}`: {d.get('baseline', '')} → {d.get('run', d.get('note', ''))}"
                + (f" — {d['note']}" if "note" in d and "run" in d else "")
                for d in result[key]
            ]
    if result["metrics"] is not None:
        lines += [
            "",
            "## Métricas",
            "",
            "| Métrica | Referencia | Ejecución | Δ |",
            "|---|---|---|---|",
        ]
        for name, entry in result["metrics"].items():
            delta = "—" if entry["delta"] is None else f"{entry['delta']:+g}"
            lines.append(
                f"| `{name}` | {_fmt(entry['baseline'])} | {_fmt(entry['run'])} | {delta} |"
            )
    if result["changed_cases"]:
        lines += [
            "",
            "## Casos que cambian",
            "",
            "| Caso | Campo | Referencia | Ejecución |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| `{c['case_id']}` | `{c['field']}` | {c['baseline']} | {c['run']} |"
            for c in result["changed_cases"]
        ]
    lines += ["", result["methodology_note"], ""]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.assistant.compare",
        description="Compara dos registros de evaluación (deltas por métrica y por caso; sin "
        "veredictos). No llama a proveedores.",
    )
    parser.add_argument("--baseline", type=Path, required=True, help="Registro de referencia.")
    parser.add_argument("--run", type=Path, required=True, help="Registro comparado.")
    parser.add_argument("--out", type=Path, required=True, help="Directorio de salida.")
    parser.add_argument(
        "--kind",
        choices=("regression", "configuration"),
        default=None,
        help="Tipo de comparación (por defecto, el registrado en --run).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    run = json.loads(args.run.read_text(encoding="utf-8"))
    result = compare(baseline, run, kind=args.kind)
    result["generated_at"] = datetime.now(UTC).isoformat()
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    json_path = args.out / f"comparison-{stamp}.json"
    json_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    json_path.with_suffix(".md").write_text(render_markdown(result), encoding="utf-8", newline="\n")
    print(f"Comparación: {json_path}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
