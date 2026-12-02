from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "incident_ui"


@pytest.mark.unit
@pytest.mark.req("002:FR-038")
def test_the_app_skeleton_renders_without_errors() -> None:
    app = AppTest.from_file(str(SOURCE_DIR / "app.py")).run()

    assert not app.exception
    assert [title.value for title in app.title] == ["Asistente de incidencias IT"]


@pytest.mark.unit
@pytest.mark.req("002:FR-038")
def test_the_frontend_never_imports_the_backend() -> None:
    offenders = [
        path.name
        for path in SOURCE_DIR.rglob("*.py")
        if "incident_assistant" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []
