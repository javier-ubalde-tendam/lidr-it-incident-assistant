"""Pasos comunes de las CLIs de evaluación: argumentos, *preflight* y autorización explícita.

Sin `--authorize-provider-run` ninguna CLI crea bases de datos ni construye proveedores: solo
ejecuta el *preflight* estructural y muestra el plan (modo `plan`). Con la autorización se exigen
además las condiciones formales (etiquetas y texto KB revisados por una persona, clave presente, sin
`OPENAI_BASE_URL` de proceso) y que el servidor PostgreSQL no aloje un entorno persistente.
"""

import argparse
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from evals.common.dataset import Dataset, load_dataset
from evals.common.preflight import (
    Problem,
    check_dataset,
    check_environment,
    check_formal_authorization,
    composition,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_PREFLIGHT = 3
COMPARISON_KINDS = ("baseline", "regression", "configuration")


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dataset", type=Path, required=True, help="Directorio del dataset.")
    parser.add_argument("--out", type=Path, required=True, help="Directorio de los informes.")
    parser.add_argument(
        "--comparison-kind",
        choices=COMPARISON_KINDS,
        default="baseline",
        help="Tipo de ejecución registrado (baseline, regression o configuration).",
    )
    parser.add_argument(
        "--git-commit",
        default=None,
        help="Commit del código evaluado (p. ej. `git rev-parse HEAD`); sin él se registra "
        "como no disponible.",
    )
    parser.add_argument(
        "--authorize-provider-run",
        action="store_true",
        help="Autorización explícita del responsable: ejecuta con proveedores reales (coste). "
        "Sin ella solo se valida el dataset y se muestra el plan.",
    )


def parse(parser: argparse.ArgumentParser, argv: Sequence[str] | None) -> argparse.Namespace | int:
    try:
        return parser.parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE


def report_problems(stage: str, problems: Sequence[Problem]) -> None:
    print(
        json.dumps(
            {"status": "aborted", "stage": stage, "problems": [asdict(p) for p in problems]},
            ensure_ascii=False,
            indent=2,
        )
    )


def structural_preflight(dataset_dir: Path) -> tuple[Dataset, list[Problem]]:
    dataset = load_dataset(dataset_dir)
    return dataset, check_dataset(dataset)


def formal_problems(dataset: Dataset, environ: Mapping[str, str] | None = None) -> list[Problem]:
    return check_formal_authorization(dataset, os.environ if environ is None else environ)


def environment_problems(app_engine: Any) -> list[Problem]:
    try:
        return check_environment(app_engine)
    finally:
        app_engine.dispose()


def print_plan(kind: str, dataset: Dataset, plan: Mapping[str, Any]) -> None:
    print(
        json.dumps(
            {
                "status": "plan",
                "kind": kind,
                "dataset": {"id": dataset.dataset_id, "version": dataset.version},
                "composition": composition(dataset),
                "labels_human_reviewed": dataset.labels_reviewed(),
                "provider_calls": 0,
                "note": "Sin --authorize-provider-run no se crean bases ni se llama a proveedores.",
                **plan,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
