"""Utilidades de los tests unitarios del arnés de evaluación (sin BD ni proveedores)."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

DATASET_DIR = Path(__file__).resolve().parents[3] / "evals" / "datasets" / "synthetic-v1"


class DatasetCopy:
    """Copia temporal de synthetic-v1 que los tests pueden alterar regla a regla."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def read(self, name: str) -> Any:
        path = self.root / name
        if name.endswith(".jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            return [json.loads(line) for line in lines if line.strip()]
        return json.loads(path.read_text(encoding="utf-8"))

    def write(self, name: str, data: Any) -> None:
        path = self.root / name
        if name.endswith(".jsonl"):
            text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in data)
        else:
            text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")

    def edit(self, name: str, change: Callable[[Any], None]) -> None:
        data = self.read(name)
        change(data)
        self.write(name, data)

    def unreview(self) -> None:
        """Devuelve la copia al estado previo a T047: etiquetas y texto KB sin revisar."""
        pending = {"status": "pending", "reviewed_by": None, "reviewed_at": None}

        def cases(items: list[dict[str, Any]]) -> None:
            for item in items:
                item["label_review"] = dict(pending)

        def draft(scenarios: dict[str, Any]) -> None:
            scenarios["scenarios"]["kb_cycle"]["writes"][0]["draft_review"] = dict(pending)

        self.edit("cases.jsonl", cases)
        self.edit("scenarios.json", draft)


@pytest.fixture
def dataset_copy(tmp_path: Path) -> DatasetCopy:
    target = tmp_path / "synthetic-v1"
    shutil.copytree(DATASET_DIR, target)
    return DatasetCopy(target)
