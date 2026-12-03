"""Esquemas JSON estrictos para herramientas y salidas estructuradas (agents-and-tools.md §1, §3).

El modo estricto del proveedor exige que todas las propiedades sean obligatorias y que ningún objeto
admita propiedades adicionales, y no garantiza las restricciones de rango (`maxLength`, `maximum`…):
se eliminan del esquema enviado y se revalidan con Pydantic al recibir la salida o los argumentos.
"""

from typing import Any

from pydantic import BaseModel

UNSUPPORTED_KEYWORDS = frozenset(
    {
        "title",
        "default",
        "examples",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "uniqueItems",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "pattern",
        "format",
    }
)
_SCHEMA_MAPS = ("properties", "$defs")
_SCHEMA_LISTS = ("anyOf", "oneOf", "allOf")


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Esquema JSON de `model` apto para el modo estricto; el modelo no se modifica."""
    schema = model.model_json_schema()
    return _strict(schema)


def _strict(node: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in node.items():
        if key in UNSUPPORTED_KEYWORDS:
            continue
        if key in _SCHEMA_MAPS:
            result[key] = {name: _strict(child) for name, child in value.items()}
        elif key in _SCHEMA_LISTS:
            result[key] = [_strict(child) for child in value]
        elif key == "items" and isinstance(value, dict):
            result[key] = _strict(value)
        else:
            result[key] = value
    if "properties" in result:
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    if "const" in result:  # el modo estricto admite `enum`: un valor único se expresa así
        result["enum"] = [result.pop("const")]
    return result
