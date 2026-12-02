import json
import os
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

FRONTEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = FRONTEND_DIR.parent
TRACEABILITY_FILE = "traceability-frontend.json"


def _reports_dir() -> Path:
    configured = os.environ.get("REPORTS_DIR")
    if configured:
        return Path(configured)
    container_dir = Path("/reports")
    return container_dir if container_dir.is_dir() else REPO_ROOT / "reports"


class TraceabilityPlugin:
    """Informe requisito → tests → resultado (Constitution VII), con el formato del backend."""

    def __init__(self) -> None:
        self._requirements: dict[str, list[str]] = {}
        self._outcomes: dict[str, str] = {}

    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        for item in items:
            ids = [str(arg) for mark in item.iter_markers("req") for arg in mark.args]
            self._requirements[item.nodeid] = ids

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            self._outcomes[report.nodeid] = "failed"
        elif report.when == "call" or (report.when == "setup" and report.skipped):
            self._outcomes[report.nodeid] = "skipped" if report.skipped else "passed"

    def build_report(self) -> dict[str, object]:
        by_requirement: dict[str, list[dict[str, str]]] = defaultdict(list)
        without_requirement: list[str] = []
        for nodeid, ids in self._requirements.items():
            outcome = self._outcomes.get(nodeid, "not_run")
            if not ids:
                without_requirement.append(nodeid)
            for requirement in ids:
                by_requirement[requirement].append({"test": nodeid, "outcome": outcome})
        return {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "requirements": {key: by_requirement[key] for key in sorted(by_requirement)},
            "tests_without_requirement": sorted(without_requirement),
        }

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if session.config.option.collectonly:
            return
        directory = _reports_dir()
        directory.mkdir(parents=True, exist_ok=True)
        (directory / TRACEABILITY_FILE).write_text(
            json.dumps(self.build_report(), indent=2, ensure_ascii=False), encoding="utf-8"
        )


def pytest_configure(config: pytest.Config) -> None:
    config.pluginmanager.register(TraceabilityPlugin(), "traceability")
