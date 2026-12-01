import re
from datetime import UTC, datetime

import pytest

from incident_assistant.cli.render import render_text
from incident_assistant.ingestion.issues import Entity, FileRole, error_issue
from incident_assistant.ingestion.planner import PlanCounts
from incident_assistant.ingestion.readers.base import BatchInput
from incident_assistant.ingestion.report import build_report
from incident_assistant.ingestion.validation import EntityCounts

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")


@pytest.mark.req("FR-020", "FR-021", "AC-06")
def test_text_report_escapes_control_characters_of_untrusted_identifiers() -> None:
    issue = error_issue(
        "unknown_status",
        Entity.TICKET,
        file_role=FileRole.TICKETS,
        position=2,
        source_key="demo:INC-1\x1b[2J\nERROR falso",
        field="sta\ttus",
    )
    report = build_report(
        job_id=None,
        mode="dry_run",
        started_at=NOW,
        finished_at=NOW,
        app_version="0.1.0",
        source_system_param=None,
        inputs=[BatchInput(FileRole.TICKETS, "lote\x1b[31m.csv", "csv", None, None)],
        read=EntityCounts(1, 0, 0),
        rejected=EntityCounts(1, 0, 0),
        plan_counts=PlanCounts(),
        issues=[issue],
    )

    text = render_text(report)

    assert not CONTROL.search(text)
    assert not any(line.startswith("ERROR falso") for line in text.splitlines())
    assert "demo:INC-1\\x1b[2J\\x0aERROR falso" in text
    assert "lote\\x1b[31m.csv" in text
    assert "modo=dry_run" in text
