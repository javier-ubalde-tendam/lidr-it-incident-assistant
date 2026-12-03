"""Esquema JSON estricto de herramientas y salidas (T018; contracts/agents-and-tools.md §1, §3).

Todas las propiedades son obligatorias, ningún objeto admite propiedades adicionales y se eliminan
las palabras clave que el modo estricto del proveedor no garantiza (los rangos se revalidan con
Pydantic al recibir los argumentos o la salida).
"""

from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.llm.schema import strict_json_schema

pytestmark = pytest.mark.req("002:FR-013", "002:FR-044", "MVP-12")

FORBIDDEN_KEYWORDS = {
    "title",
    "default",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "pattern",
    "format",
}


class Inner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=20)
    kind: Literal["a", "b"]


class Outer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=3, ge=1, le=10)
    note: str | None = Field(default=None, max_length=50)
    inner: Inner
    items: list[Inner] = Field(max_length=5)
    title: str


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


def walk(node: Any) -> list[dict[str, Any]]:
    """Todos los nodos de esquema (no los mapas `properties`/`$defs` en sí)."""
    nodes: list[dict[str, Any]] = []
    if isinstance(node, dict):
        nodes.append(node)
        for key, value in node.items():
            if key in ("properties", "$defs"):
                for child in value.values():
                    nodes.extend(walk(child))
            elif isinstance(value, dict | list):
                nodes.extend(walk(value))
    elif isinstance(node, list):
        for child in node:
            nodes.extend(walk(child))
    return nodes


def test_every_object_requires_all_its_properties_and_forbids_extras() -> None:
    schema = strict_json_schema(Outer)

    objects = [node for node in walk(schema) if "properties" in node]
    assert len(objects) == 2
    for node in objects:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


def test_a_model_without_properties_is_a_strict_empty_object() -> None:
    schema = strict_json_schema(NoArguments)

    assert schema["type"] == "object"
    assert schema["properties"] == {}
    assert schema["required"] == []
    assert schema["additionalProperties"] is False


def test_unsupported_keywords_are_removed_but_a_property_named_like_one_is_kept() -> None:
    schema = strict_json_schema(Outer)

    keywords = {key for node in walk(schema) for key in node}
    assert not keywords & FORBIDDEN_KEYWORDS
    assert "title" in schema["properties"]
    assert "title" in schema["required"]


def test_enums_nullable_types_and_references_survive() -> None:
    schema = strict_json_schema(Outer)

    inner = schema["$defs"]["Inner"]
    assert inner["properties"]["kind"]["enum"] == ["a", "b"]
    assert {"type": "null"} in schema["properties"]["note"]["anyOf"]
    assert schema["properties"]["inner"]["$ref"] == "#/$defs/Inner"


def test_the_source_model_is_not_modified() -> None:
    strict_json_schema(Outer)

    assert "default" in Outer.model_json_schema()["properties"]["count"]


def test_a_single_value_literal_becomes_an_enum_for_the_strict_mode() -> None:
    class Single(BaseModel):
        model_config = ConfigDict(extra="forbid")

        only: Literal["unico"]

    assert strict_json_schema(Single)["properties"]["only"] == {"enum": ["unico"], "type": "string"}
