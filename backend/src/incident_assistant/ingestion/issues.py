"""Incidencias de importación: catálogo de códigos y plantillas de mensaje (FR-016, FR-017, FR-020).

Los mensajes son plantillas fijas por código y nunca interpolan valores del registro; el detalle
opcional solo admite constantes del propio sistema (p. ej. la categoría de un secreto).
"""

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class Entity(StrEnum):
    FILE = "file"
    TICKET = "ticket"
    HISTORY = "history"
    RESOLUTION = "resolution"
    INDEXING = "indexing"


class FileRole(StrEnum):
    BATCH = "batch"
    TICKETS = "tickets"
    HISTORY = "history"
    RESOLUTIONS = "resolutions"


MESSAGES: dict[str, str] = {
    # Errores estructurales (fatales)
    "file_not_found": "El fichero indicado no existe.",
    "file_unreadable": "No se puede leer el fichero.",
    "unsupported_format": "Formato de fichero no soportado (se admiten .csv y .json).",
    "empty_file": "El lote no contiene registros.",
    "invalid_encoding": "La codificación del fichero no es válida para la codificación indicada.",
    "malformed_csv": "El CSV está mal formado.",
    "malformed_json": "El JSON no es válido o su estructura es incorrecta.",
    "missing_required_columns": "Faltan columnas obligatorias en la cabecera.",
    "unsupported_schema_version": "schema_version ausente o no soportada (se admite 1.0).",
    "batch_too_large": "El lote supera el número máximo de tickets admitido.",
    "file_too_large": "El fichero supera el tamaño máximo admitido.",
    "database_error": "Error de base de datos.",
    "unexpected_error": "Error inesperado durante la importación.",
    # Rechazos por registro
    "missing_required_field": "Campo obligatorio ausente o vacío.",
    "invalid_type": "Tipo de valor no válido.",
    "invalid_datetime": "Fecha no válida (se admite ISO-8601 o YYYY-MM-DD HH:MM:SS).",
    "field_too_long": "El valor supera la longitud máxima admitida.",
    "invalid_source_system": "Sistema de origen no válido.",
    "source_system_missing": "No se ha indicado el sistema de origen.",
    "unknown_status": "Estado de origen no reconocido.",
    "invalid_entry_type": "Tipo de entrada no válido (comment o work_note).",
    "duplicate_ticket_key": "Clave de ticket duplicada en el lote.",
    "duplicate_child_key": "Identificador duplicado con contenido distinto en el lote.",
    "orphan_child_record": "El ticket referenciado no existe en el lote ni en el almacén.",
    "parent_ticket_rejected": "Registro rechazado porque su ticket ha sido rechazado.",
    "persistence_error": "Error al persistir el ticket; no se ha escrito ningún dato suyo.",
    # Indexación (el ticket queda persistido; la unidad se completa en una ejecución posterior)
    "embedding_provider_unavailable": (
        "El proveedor de embeddings no está disponible; la indexación queda pendiente."
    ),
    "embedding_provider_error": (
        "El proveedor de embeddings ha rechazado la petición; la unidad queda fallida."
    ),
    "embedding_provider_not_configured": (
        "El proveedor de embeddings no está configurado; define sus credenciales, "
        "EMBEDDING_PROVIDER=none o usa --no-index."
    ),
    # Advertencias
    "indexable_text_empty_after_protection": (
        "El texto indexable queda vacío tras la protección de datos; la unidad no se indexa."
    ),
    "secret_masked": "Secreto enmascarado (categoría: {detail}).",
    "unknown_field": "Campo desconocido ignorado.",
    "duplicate_history_collapsed": "Entrada de historial repetida colapsada en una.",
}


@dataclass(frozen=True)
class ImportIssue:
    severity: Severity
    code: str
    entity: Entity
    message: str
    file_role: FileRole | None = None
    position: int | None = None
    source_key: str | None = None
    field: str | None = None


def _issue(
    severity: Severity,
    code: str,
    entity: Entity,
    *,
    file_role: FileRole | None,
    position: int | None,
    source_key: str | None,
    field: str | None,
    detail: str = "",
) -> ImportIssue:
    return ImportIssue(
        severity=severity,
        code=code,
        entity=entity,
        message=MESSAGES[code].format(detail=detail),
        file_role=file_role,
        position=position,
        source_key=source_key,
        field=field,
    )


def error_issue(
    code: str,
    entity: Entity,
    *,
    file_role: FileRole | None = None,
    position: int | None = None,
    source_key: str | None = None,
    field: str | None = None,
) -> ImportIssue:
    return _issue(
        Severity.ERROR,
        code,
        entity,
        file_role=file_role,
        position=position,
        source_key=source_key,
        field=field,
    )


def warning_issue(
    code: str,
    entity: Entity,
    *,
    file_role: FileRole | None = None,
    position: int | None = None,
    source_key: str | None = None,
    field: str | None = None,
    detail: str = "",
) -> ImportIssue:
    return _issue(
        Severity.WARNING,
        code,
        entity,
        file_role=file_role,
        position=position,
        source_key=source_key,
        field=field,
        detail=detail,
    )


class StructuralError(Exception):
    """Error estructural del lote: la ejecución falla completa y sin cambios (FR-017b)."""

    def __init__(
        self, code: str, *, file_role: FileRole | None = None, field: str | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.file_role = file_role
        self.field = field

    def to_issue(self) -> ImportIssue:
        return error_issue(self.code, Entity.FILE, file_role=self.file_role, field=self.field)
