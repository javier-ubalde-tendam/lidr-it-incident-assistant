"""CLI `scripts/import_tickets.py`: importación administrativa de lotes.

Contrato: contracts/cli-import-tickets.md. Operación administrativa independiente
(Constitution III; FR-005): invoca servicios directamente y no es una tool de agente ni un endpoint
REST. Códigos de salida: 0 completada, 1 fallida, 2 error de uso, 3 completada con registros
rechazados o fallos de indexación. (Los códigos 4 y 130 llegan en el bloque G.) `--dry-run` usa los
códigos 0, 1, 2 y 3; `--no-index` persiste sin indexar ni construir el proveedor.
"""

import argparse
import codecs
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli.render import render
from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.logging_setup import configure_logging, unexpected_error_fields

logger = logging.getLogger(__name__)

EXIT_USAGE = 2
EXIT_FAILED = 1
JSON_SUFFIX = ".json"


@dataclass(frozen=True)
class ImportArgs:
    request: ImportRequest
    output: str
    report_file: Path | None
    verbose: bool


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("debe ser un entero positivo") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("debe ser un entero positivo")
    return number


def _single_character(value: str) -> str:
    if len(value) != 1:
        raise argparse.ArgumentTypeError("debe ser un único carácter")
    return value


def _known_encoding(value: str) -> str:
    try:
        codecs.lookup(value)
    except LookupError:
        raise argparse.ArgumentTypeError("codificación desconocida") from None
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_tickets.py",
        description="Importa un lote de incidencias (CSV o JSON) de forma idempotente.",
    )
    parser.add_argument("--file", type=Path, help="Fichero principal: lote JSON o CSV de tickets.")
    parser.add_argument("--history-file", type=Path, help="CSV de historial (solo modo CSV).")
    parser.add_argument(
        "--resolutions-file", type=Path, help="CSV de resoluciones (solo modo CSV)."
    )
    parser.add_argument("--format", choices=("auto", "csv", "json"), default="auto")
    parser.add_argument(
        "--source-system", help="Sistema de origen de los registros que no lo indiquen."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida y calcula el informe sin escribir nada ni llamar al proveedor.",
    )
    parser.add_argument(
        "--no-index",
        action="store_true",
        help="Persiste sin indexar: las unidades quedan pendientes y no se llama al proveedor.",
    )
    parser.add_argument("--encoding", type=_known_encoding, default="utf-8-sig")
    parser.add_argument("--delimiter", type=_single_character, default=",")
    parser.add_argument("--max-records", type=_positive_int, help="Límite de tickets del lote.")
    parser.add_argument("--output", choices=("text", "json"), default="text")
    parser.add_argument("--report-file", type=Path, help="Escribe además el informe JSON aquí.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Nivel de log DEBUG.")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> ImportArgs:
    """Valida los argumentos; los errores de uso terminan con `SystemExit(2)` (argparse)."""
    parser = build_parser()
    namespace = parser.parse_args(argv)
    if not (namespace.file or namespace.history_file or namespace.resolutions_file):
        parser.error("indica al menos uno de --file, --history-file o --resolutions-file")
    is_json = namespace.format == "json" or (
        namespace.format == "auto"
        and namespace.file is not None
        and namespace.file.suffix.lower() == JSON_SUFFIX
    )
    if is_json and (namespace.history_file or namespace.resolutions_file):
        parser.error("--history-file y --resolutions-file solo se admiten con lotes CSV")
    request = ImportRequest(
        tickets_file=namespace.file,
        history_file=namespace.history_file,
        resolutions_file=namespace.resolutions_file,
        file_format=namespace.format,
        source_system=namespace.source_system,
        encoding=namespace.encoding,
        delimiter=namespace.delimiter,
        max_records=namespace.max_records,
        dry_run=namespace.dry_run,
        index=not namespace.no_index,
    )
    return ImportArgs(request, namespace.output, namespace.report_file, namespace.verbose)


def _build_dependencies(verbose: bool) -> AppDependencies:
    settings = Settings()  # type: ignore[call-arg]
    configure_logging("DEBUG" if verbose else settings.log_level, settings.log_format)
    return build_dependencies(settings)


def main(argv: Sequence[str] | None = None, deps: AppDependencies | None = None) -> int:
    try:
        args = parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE
    owns_dependencies = deps is None
    try:
        if deps is None:
            deps = _build_dependencies(args.verbose)
    except ValidationError as error:
        names = ", ".join(sorted({str(item["loc"][0]) for item in error.errors()}))
        print(f"Configuración no válida (revisa: {names}).", file=sys.stderr)
        return EXIT_FAILED
    except ConfigurationError:
        print("Configuración no válida.", file=sys.stderr)
        return EXIT_FAILED
    try:
        report = deps.ingestion_service.run(args.request)
    except Exception as error:
        logger.error("import_unexpected_error", extra=unexpected_error_fields(error))
        print(f"Error inesperado durante la importación ({type(error).__name__}).", file=sys.stderr)
        return EXIT_FAILED
    finally:
        if owns_dependencies:
            deps.close()
    print(render(report, args.output))
    if args.report_file is not None:
        try:
            args.report_file.write_text(render(report, "json"), encoding="utf-8")
        except OSError:
            print("No se ha podido escribir el informe en --report-file.", file=sys.stderr)
    return report.exit_code
