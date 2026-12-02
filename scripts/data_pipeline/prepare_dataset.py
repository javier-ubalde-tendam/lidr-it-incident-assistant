"""CLI común de preparación de datasets al modelo canónico de la feature 001.

Ejemplo:
    python scripts/data_pipeline/prepare_dataset.py --adapter mendeley \
        --input data/raw/mendeley --output data/canonical/mendeley/pilot-v1 --limit 30
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from adapters import ADAPTERS, get_adapter
from common.limits import MAX_TICKETS_PER_BATCH
from common.pipeline import PrepareOptions, run
from common.resolutions import ReviewedResolutionsError

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("debe ser un entero positivo") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("debe ser un entero positivo")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prepare_dataset.py",
        description="Transforma un dataset de tickets a lotes JSON canónicos (schema_version 1.0).",
    )
    parser.add_argument("--adapter", required=True, choices=sorted(ADAPTERS))
    parser.add_argument(
        "--input", required=True, type=Path, help="Directorio de origen (solo lectura)."
    )
    parser.add_argument(
        "--output", type=Path, help="Directorio de salida (obligatorio salvo --analyze)."
    )
    parser.add_argument("--limit", type=_positive_int, help="Máximo de tickets a seleccionar.")
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=500,
        help=f"Tickets por lote (1..{MAX_TICKETS_PER_BATCH}).",
    )
    parser.add_argument("--seed", type=int, default=1, help="Semilla de la selección con --limit.")
    parser.add_argument(
        "--dataset-version",
        help="Versión declarada (por defecto, nombre del directorio de salida).",
    )
    parser.add_argument(
        "--analyze", action="store_true", help="Analiza el origen sin generar lotes."
    )
    parser.add_argument("--overwrite", action="store_true", help="Reemplaza resultados existentes.")
    parser.add_argument(
        "--reviewed-resolutions",
        type=Path,
        help="JSON con resoluciones revisadas manualmente (ver README).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.analyze and args.output is None:
        parser.error("--output es obligatorio salvo con --analyze")
    if args.batch_size > MAX_TICKETS_PER_BATCH:
        parser.error(f"--batch-size no puede superar {MAX_TICKETS_PER_BATCH}")
    options = PrepareOptions(
        input_dir=args.input,
        output_dir=args.output,
        limit=args.limit,
        batch_size=args.batch_size,
        seed=args.seed,
        dataset_version=args.dataset_version,
        analyze_only=args.analyze,
        overwrite=args.overwrite,
        reviewed_resolutions=args.reviewed_resolutions,
    )
    try:
        document = run(get_adapter(args.adapter), options)
    except (OSError, ValueError, ReviewedResolutionsError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return EXIT_FAILED
    if args.analyze:
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
        print(json.dumps(document, ensure_ascii=False, indent=2))
    else:
        tickets = document["tickets"]
        print(
            f"Lotes generados en {args.output}: {len(document['batches'])} | "
            f"tickets leidos {tickets['read']} | transformados {tickets['transformed']} | "
            f"excluidos {tickets['excluded']}"
        )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
