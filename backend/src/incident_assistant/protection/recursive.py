"""Protección recursiva de los textos que se envían al proveedor de lenguaje (FR-027; R-11).

Recorre diccionarios y listas y aplica `DataProtector.anonymize_for_external` a **todo** valor de
texto (no a las claves, que son nombres de campos propios). Los demás tipos no se modifican. Es
idempotente porque los marcadores no se vuelven a detectar. Limitación P-06 sin cambios: los nombres
de personas no se anonimizan.
"""

from typing import Any

from incident_assistant.protection.protector import DataProtector


def protect_texts(protector: DataProtector, value: Any) -> Any:
    if isinstance(value, str):
        return protector.anonymize_for_external(value).text
    if isinstance(value, dict):
        return {key: protect_texts(protector, item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [protect_texts(protector, item) for item in value]
    return value
