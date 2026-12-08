"""CLI `scripts/sync_index.py`: recuperación de indexaciones pendientes (contracts/cli-admin.md §2).

`--pending [--limit N]` reutiliza `EmbeddingService.sync_pending(job_id=None, limit=N)` de 001:
genera las unidades pendientes, fallidas o inexistentes de tickets elegibles (p. ej. tras registrar
una resolución confirmada con el proveedor de embeddings no disponible, FR-036). Si no hay nada
pendiente no se invoca el proveedor. No es una importación: no crea `ingestion_jobs`.

Imprime un resumen JSON con `tickets_indexed`, `units_indexed`, `failures` y `pending_remaining`
(solo recuentos; nunca textos ni claves). Códigos de salida: 0 sin pendientes restantes; 3 quedan
pendientes, hubo fallos del proveedor, el proveedor está desactivado o la base de datos no está
disponible; 2 uso incorrecto o configuración no válida.
"""

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from typing import Any, NoReturn

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.embeddings.models import EmbeddingSyncOutcome
from incident_assistant.logging_setup import configure_logging, unexpected_error_fields

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_PENDING = 3


class UsageParser(argparse.ArgumentParser):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(**kwargs)

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("debe ser un entero positivo") from None
    if number < 1:
        raise argparse.ArgumentTypeError("debe ser un entero positivo")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = UsageParser(
        prog="sync_index.py", description="Recupera las indexaciones pendientes o fallidas."
    )
    parser.add_argument(
        "--pending",
        action="store_true",
        help="Indexa los tickets elegibles con unidades pendientes, fallidas o inexistentes.",
    )
    parser.add_argument(
        "--limit", type=_positive_int, help="Número máximo de tickets a procesar (con --pending)."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Nivel de log DEBUG.")
    return parser


def _summary(outcome: EmbeddingSyncOutcome, pending_remaining: int) -> dict[str, int]:
    return {
        "tickets_indexed": outcome.tickets_indexed,
        "units_indexed": outcome.units_indexed,
        "failures": len(outcome.failures),
        "pending_remaining": pending_remaining,
    }


def _run(deps: AppDependencies, limit: int | None) -> int:
    embeddings = deps.embedding_service
    if embeddings.count_pending() == 0:
        print(json.dumps(_summary(EmbeddingSyncOutcome(), 0)))
        return EXIT_OK
    if not embeddings.enabled:
        print(json.dumps(_summary(EmbeddingSyncOutcome(), embeddings.count_pending())))
        print(
            "Proveedor de embeddings desactivado (EMBEDDING_PROVIDER=none): quedan pendientes.",
            file=sys.stderr,
        )
        return EXIT_PENDING
    outcome = embeddings.sync_pending(job_id=None, limit=limit)
    remaining = embeddings.count_pending()
    print(json.dumps(_summary(outcome, remaining)))
    if outcome.halted_code is not None:
        print(f"Indexación detenida: {outcome.halted_code}.", file=sys.stderr)
    return EXIT_OK if remaining == 0 and not outcome.failures else EXIT_PENDING


def _build_dependencies(verbose: bool) -> AppDependencies:
    settings = Settings()  # type: ignore[call-arg]
    configure_logging("DEBUG" if verbose else settings.log_level, settings.log_format)
    return build_dependencies(settings)


def main(argv: Sequence[str] | None = None, deps: AppDependencies | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE
    if not args.pending:
        parser.print_usage(sys.stderr)
        print("sync_index.py: error: indica --pending", file=sys.stderr)
        return EXIT_USAGE
    owns_dependencies = deps is None
    try:
        if deps is None:
            deps = _build_dependencies(args.verbose)
    except ValidationError as error:
        names = ", ".join(sorted({str(item["loc"][0]) for item in error.errors()}))
        print(f"Configuración no válida (revisa: {names}).", file=sys.stderr)
        return EXIT_USAGE
    except ConfigurationError:
        print("Configuración no válida.", file=sys.stderr)
        return EXIT_USAGE
    try:
        return _run(deps, args.limit)
    except SQLAlchemyError as error:
        logger.error("sync_index_database_failure", extra=unexpected_error_fields(error))
        print("Base de datos no disponible.", file=sys.stderr)
        return EXIT_PENDING
    finally:
        if owns_dependencies:
            deps.close()
