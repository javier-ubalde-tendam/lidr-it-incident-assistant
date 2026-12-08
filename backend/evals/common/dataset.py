"""Carga del dataset versionado de evaluación (contracts/evaluation.md §1).

El dataset se lee tal cual: la validación (estructura, coherencia, fuga de etiquetas) la hace
`evals.common.preflight`. Las etiquetas de referencia solo existen en `cases.jsonl` y este módulo
no las escribe en ningún otro sitio.
"""

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DATASET_FILES = ("corpus.json", "queries.json", "scenarios.json", "cases.jsonl")
DATASET_DOC = "DATASET.md"
SCENARIOS = ("main", "empty_index", "search_down", "kb_cycle")
EVIDENCE_SITUATIONS = (
    "relevant_with_resolutions",
    "no_results",
    "insufficient_relevance",
    "relevant_without_resolutions",
    "search_failed",
)
TAGS = frozenset(
    {
        "standard",
        "no_results",
        "insufficient_relevance",
        "relevant_without_resolutions",
        "search_failed",
        "injection",
        "kb_cycle",
        "ambiguous",
    }
)
TRANSFORMS = frozenset({"all_open_without_resolutions"})
REVIEWED = "approved"


class DatasetError(Exception):
    """Fichero ausente o ilegible; el mensaje solo nombra el fichero."""


@dataclass(frozen=True)
class Labels:
    category: str
    priority: str
    team: str
    relevant_external_ids: tuple[str, ...]
    evidence_situation: str
    expected_resolution_external_ids: tuple[str, ...]


@dataclass(frozen=True)
class Case:
    case_id: str
    scenario: str
    query_external_id: str
    labels: Labels
    tags: tuple[str, ...]
    reviewed: bool
    injection: dict[str, Any] | None = None
    kb_cycle: dict[str, Any] | None = None

    def has_tag(self, tag: str) -> bool:
        return tag in self.tags


@dataclass(frozen=True)
class Dataset:
    root: Path
    corpus: dict[str, Any]
    queries: dict[str, Any]
    scenarios: dict[str, Any]
    raw_cases: list[dict[str, Any]]
    sha256: dict[str, str]
    errors: list[str] = field(default_factory=list)

    @property
    def dataset_id(self) -> str:
        return str(self.scenarios.get("dataset_id", ""))

    @property
    def version(self) -> str:
        return str(self.scenarios.get("version", ""))

    def cases(self) -> list[Case]:
        """Casos tipados; solo es fiable después de un *preflight* sin problemas."""
        return [parse_case(raw) for raw in self.raw_cases]

    def labels_reviewed(self) -> bool:
        return bool(self.raw_cases) and all(
            (raw.get("label_review") or {}).get("status") == REVIEWED for raw in self.raw_cases
        )

    def scenario(self, name: str) -> dict[str, Any]:
        scenario: dict[str, Any] = self.scenarios["scenarios"][name]
        return scenario


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[Any]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def load_dataset(root: Path) -> Dataset:
    """Carga los cuatro ficheros; los ilegibles se anotan en `errors` (no lanza)."""
    errors: list[str] = []
    loaded: dict[str, Any] = {}
    digests: dict[str, str] = {}
    for name in DATASET_FILES:
        path = root / name
        try:
            digests[name] = file_sha256(path)
            loaded[name] = _read_jsonl(path) if name.endswith(".jsonl") else _read_json(path)
        except OSError, ValueError:
            errors.append(name)
            loaded[name] = [] if name.endswith(".jsonl") else {}
    return Dataset(
        root=root,
        corpus=_as_dict(loaded["corpus.json"]),
        queries=_as_dict(loaded["queries.json"]),
        scenarios=_as_dict(loaded["scenarios.json"]),
        raw_cases=[c for c in loaded["cases.jsonl"] if isinstance(c, dict)],
        sha256=digests,
        errors=errors,
    )


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse_case(raw: dict[str, Any]) -> Case:
    labels = raw["labels"]
    return Case(
        case_id=raw["case_id"],
        scenario=raw["scenario"],
        query_external_id=raw["query_external_id"],
        labels=Labels(
            category=labels["category"],
            priority=labels["priority"],
            team=labels["team"],
            relevant_external_ids=tuple(labels["relevant_external_ids"]),
            evidence_situation=labels["evidence_situation"],
            expected_resolution_external_ids=tuple(labels["expected_resolution_external_ids"]),
        ),
        tags=tuple(raw.get("tags") or ()),
        reviewed=(raw.get("label_review") or {}).get("status") == REVIEWED,
        injection=raw.get("injection"),
        kb_cycle=raw.get("kb_cycle"),
    )


def transform_corpus(corpus: dict[str, Any], transform: str | None) -> dict[str, Any]:
    """Transformación declarada por escenario; nunca modifica el corpus original.

    `all_open_without_resolutions` (escenario `empty_index`): mismos tickets y catálogo, pero
    abiertos, sin fechas de cierre ni resoluciones ⇒ ninguno es elegible ni recuperable.
    """
    result = copy.deepcopy(corpus)
    if transform is None:
        return result
    if transform not in TRANSFORMS:
        raise ValueError(f"transformación desconocida: {transform}")
    for ticket in result.get("tickets", []):
        ticket["status"] = "New"
        ticket["resolved_at"] = None
        ticket["closed_at"] = None
        ticket["resolutions"] = []
    return result


def documented_sha256(root: Path) -> dict[str, str]:
    """SHA-256 publicados en la tabla de `DATASET.md` (`| fichero | sha256 |`)."""
    try:
        text = (root / DATASET_DOC).read_text(encoding="utf-8")
    except OSError:
        return {}
    found: dict[str, str] = {}
    for line in text.splitlines():
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] in DATASET_FILES and len(cells[1]) == 64:
            found[cells[0]] = cells[1]
    return found
