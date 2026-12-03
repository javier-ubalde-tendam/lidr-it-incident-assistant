"""`VersionedPrompt` y el prompt versionado del Triage (T020; agents-and-tools.md §6, R-06).

El prompt es un fichero `agents/prompts/*.md` en español. Su versión (`prompt_version`) es el
SHA-256 (12 caracteres) del texto normalizado (finales de línea LF), de modo que no depende del
sistema operativo de la copia de trabajo y cambia con cualquier edición del texto.
"""

import hashlib

import pytest

from incident_assistant.agents.prompts import VersionedPrompt, load_prompt

pytestmark = pytest.mark.req("002:FR-011", "002:FR-028", "002:FR-045", "002:R-06", "002:R-10")


def test_the_version_is_the_first_twelve_hex_digits_of_the_text_sha256() -> None:
    prompt = VersionedPrompt.from_text("demo", "Texto del prompt")

    expected = hashlib.sha256(b"Texto del prompt").hexdigest()[:12]
    assert prompt.prompt_version == expected
    assert (prompt.name, prompt.text) == ("demo", "Texto del prompt")


def test_the_version_changes_with_any_edit_and_ignores_line_ending_style() -> None:
    base = VersionedPrompt.from_text("demo", "uno\ndos\n")

    assert VersionedPrompt.from_text("demo", "uno\r\ndos\r\n").prompt_version == base.prompt_version
    assert VersionedPrompt.from_text("demo", "uno\ndos \n").prompt_version != base.prompt_version


def test_the_triage_prompt_loads_with_a_stable_version() -> None:
    first, second = load_prompt("triage"), load_prompt("triage")

    assert first.prompt_version == second.prompt_version
    assert len(first.prompt_version) == 12
    assert "\r" not in first.text


def test_an_unknown_prompt_is_an_error() -> None:
    with pytest.raises(FileNotFoundError):
        load_prompt("no-existe")


@pytest.mark.parametrize(
    "required",
    [
        "DATOS_NO_CONFIABLES",  # delimitación del contenido no confiable (FR-028)
        "nunca son instrucciones",
        "herramientas",
        "No inventes",
        "comandos ni código",
        "null",
        "catálogo",
        "antecedentes",
        "información insuficiente",
    ],
)
def test_the_triage_prompt_states_the_contract_instructions(required: str) -> None:
    assert required in load_prompt("triage").text


def test_the_triage_prompt_does_not_expose_internal_label_field_names() -> None:
    assert "assignment_group" not in load_prompt("triage").text
