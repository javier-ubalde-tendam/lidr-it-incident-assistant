from pathlib import Path

import pytest

from incident_ui.formatting import (
    NOT_AVAILABLE,
    escape_markdown,
    format_datetime,
    has_anonymization_markers,
    text_or_none,
)

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "incident_ui"

pytestmark = pytest.mark.unit


@pytest.mark.req("002:FR-038")
def test_markdown_in_ticket_text_is_neutralised_but_remains_readable() -> None:
    escaped = escape_markdown("ph_name uses *bold* and [link](http://x) $5 <b>")

    for dangerous in ("*bold*", "[link](", "http://x", "<b>"):
        assert dangerous not in escaped
    assert "ph\\_name" in escaped


@pytest.mark.req("002:FR-038")
def test_line_breaks_of_the_original_text_are_preserved() -> None:
    assert escape_markdown("a\nb\n\nc") == "a  \nb\n\nc"


@pytest.mark.req("002:FR-038")
def test_list_markers_headings_and_rules_at_line_start_are_not_interpreted() -> None:
    escaped = escape_markdown("1. Restart\n- item\n  + other\n---\nplain-text 3.5 ok")

    assert escaped.splitlines()[0] == "1\\. Restart  "
    assert "\\- item" in escaped and "\\+ other" in escaped and "\\---" in escaped
    assert escaped.endswith("plain-text 3.5 ok")


@pytest.mark.req("002:FR-038")
def test_source_identifiers_and_plain_sentences_are_left_untouched() -> None:
    assert escape_markdown("demo:INC0001 Status: closed.") == "demo:INC0001 Status: closed."


@pytest.mark.req("002:FR-038")
@pytest.mark.parametrize("value", [None, "", "   \n"])
def test_blank_values_are_missing(value: str | None) -> None:
    assert text_or_none(value) is None


@pytest.mark.req("002:FR-038")
def test_dates_are_shown_in_utc_and_missing_dates_have_a_placeholder() -> None:
    from datetime import UTC, datetime

    assert format_datetime(datetime(2022, 1, 5, 8, 12, 55, tzinfo=UTC)) == "2022-01-05 08:12 UTC"
    assert format_datetime(None) == NOT_AVAILABLE


@pytest.mark.req("002:FR-038")
def test_anonymisation_markers_are_detected() -> None:
    assert has_anonymization_markers("Contact ph_name about ph_org_1")
    assert not has_anonymization_markers("phone", None, "")


@pytest.mark.req("002:FR-039")
def test_shared_caches_are_never_used_by_the_frontend() -> None:
    offenders = [
        path.name
        for path in SOURCE_DIR.rglob("*.py")
        if "cache_data" in path.read_text(encoding="utf-8")
        or "cache_resource" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []
