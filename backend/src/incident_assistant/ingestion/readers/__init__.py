from incident_assistant.ingestion.readers.base import (
    BatchInput,
    BatchReader,
    RawBatch,
    RawRecord,
    ReadRequest,
    describe_inputs,
    resolve_format,
)
from incident_assistant.ingestion.readers.csv_reader import CsvBatchReader
from incident_assistant.ingestion.readers.json_reader import JsonBatchReader


def select_reader(request: ReadRequest) -> BatchReader:
    """Lector según el formato efectivo del lote (`auto` ⇒ extensión del fichero principal)."""
    return JsonBatchReader() if resolve_format(request) == "json" else CsvBatchReader()


__all__ = [
    "BatchInput",
    "BatchReader",
    "CsvBatchReader",
    "JsonBatchReader",
    "RawBatch",
    "RawRecord",
    "ReadRequest",
    "describe_inputs",
    "resolve_format",
    "select_reader",
]
