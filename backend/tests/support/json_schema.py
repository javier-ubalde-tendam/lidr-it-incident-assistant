"""Validador mínimo de JSON Schema (draft 2020-12) para los contratos del repositorio.

Cubre solo el subconjunto que usan los esquemas de `specs/*/contracts/` (sin dependencias nuevas):
`$ref` local, `type`, `const`, `enum`, `required`, `properties`, `additionalProperties: false`,
`items`, `minimum`, `maxLength`, `pattern`, `oneOf`, `anyOf`. `format` se ignora.
"""

import re
from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
    "null": (type(None),),
}


def _matches_type(value: Any, name: str) -> bool:
    if isinstance(value, bool) and name in ("integer", "number"):
        return False
    return isinstance(value, _TYPES[name])


def validate_schema(instance: Any, schema: dict[str, Any]) -> list[str]:
    """Errores de validación como `ruta: motivo`; lista vacía si la instancia es válida."""
    return _validate(instance, schema, schema, "$")


def _resolve(ref: str, root: dict[str, Any]) -> dict[str, Any]:
    node: Any = root
    for part in ref.removeprefix("#/").split("/"):
        node = node[part]
    return node  # type: ignore[no-any-return]


def _validate(instance: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> list[str]:
    if "$ref" in schema:
        return _validate(instance, _resolve(schema["$ref"], root), root, path)
    errors: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(instance, name) for name in names):
            return [f"{path}: tipo {type(instance).__name__} no admitido ({names})"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: se esperaba {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: valor fuera de {schema['enum']}")
    if (
        isinstance(instance, (int, float))
        and not isinstance(instance, bool)
        and "minimum" in schema
        and instance < schema["minimum"]
    ):
        errors.append(f"{path}: menor que {schema['minimum']}")
    if isinstance(instance, str):
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: supera maxLength")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: no cumple el patrón")
    if "oneOf" in schema:
        valid = [s for s in schema["oneOf"] if not _validate(instance, s, root, path)]
        if len(valid) != 1:
            errors.append(f"{path}: debe cumplir exactamente una alternativa de oneOf")
    if "anyOf" in schema and all(_validate(instance, s, root, path) for s in schema["anyOf"]):
        errors.append(f"{path}: no cumple ninguna alternativa de anyOf")
    if isinstance(instance, dict):
        errors += _validate_object(instance, schema, root, path)
    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors += _validate(item, schema["items"], root, f"{path}[{index}]")
    return errors


def _validate_object(
    instance: dict[str, Any], schema: dict[str, Any], root: dict[str, Any], path: str
) -> list[str]:
    errors = [
        f"{path}: falta {name}" for name in schema.get("required", []) if name not in instance
    ]
    properties = schema.get("properties", {})
    for name, value in instance.items():
        if name in properties:
            errors += _validate(value, properties[name], root, f"{path}.{name}")
        elif schema.get("additionalProperties") is False:
            errors.append(f"{path}: propiedad no permitida {name}")
    return errors
