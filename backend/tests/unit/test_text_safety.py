import pytest

from incident_assistant.text_safety import escape_control_characters


@pytest.mark.req("FR-020", "FR-021")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("INC-1\nERROR falso", "INC-1\\x0aERROR falso"),
        ("a\r\tb", "a\\x0d\\x09b"),
        ("\x1b[2J", "\\x1b[2J"),
        ("\x00\x07\x7f\x85", "\\x00\\x07\\x7f\\x85"),
        ("línea\u2028otra\u2029", "línea\\u2028otra\\u2029"),
    ],
)
def test_control_characters_are_replaced_by_visible_escapes(raw: str, expected: str) -> None:
    assert escape_control_characters(raw) == expected


@pytest.mark.req("FR-020")
def test_printable_text_including_accents_and_symbols_is_unchanged() -> None:
    text = "demo:INC-0001 · Descripción ñ €—日本語 ${x} 'q'"

    assert escape_control_characters(text) == text
