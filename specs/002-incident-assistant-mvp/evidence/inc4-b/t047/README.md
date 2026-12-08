# Evidencia T047 — revisión humana de etiquetas (2026-12-08)

- **Revisor**: Javier Ubalde (responsable del proyecto). **Fecha**: 2026-12-08.
- **Resultado**: 31 casos aprobados sin cambios; texto de la resolución confirmada del ciclo KB adoptado sin
  cambios (FR-037). Registrado en `cases.jsonl` (`label_review`), `scenarios.json` (`draft_review`),
  `DATASET.md` (resumen y SHA-256 recalculados) y `REVIEW-LABELS.md` (decisiones).

| Fichero | Resultado |
|---|---|
| `preflight-structural.json` | `ok`, exit 0, `labels_human_reviewed: true` |
| `preflight-formal.json` | exit 3 solo por `openai_api_key_missing` (contenedor sin clave): ya no hay `labels_not_reviewed` ni `kb_draft_not_reviewed` |
| `assistant-plan.json` | modo plan, exit 0, 0 llamadas, `labels_human_reviewed: true` |
| `evals-pytest.log` (1.ª ejecución) | 1 failed / 122 passed: `test_kb_cycle_write_requires_a_human_reviewed_draft` usaba el dataset real como «sin revisar»; adaptado para comprobar el bloqueo sobre una copia sin revisar y el registro con el dataset real ya aprobado |
| `evals-run2-pytest.log`, `evals-run2/` | 123 passed, exit 0 |
| `unit-regression-run2-pytest.log`, `unit-regression-run2/` | `tests/unit` + `tests/integration/evals`: 1494 passed, exit 0 |
| `lint-run2.log` | `ruff check .`, `ruff format --check .`, `mypy` (158 ficheros, incluye `evals`): exit 0 |
| `leftover-databases.txt` | 0 bases `ia_*` residuales |

Tests adaptados al nuevo estado (el bloqueo por falta de revisión se sigue comprobando sobre copias sin
revisar): `test_preflight.py`, `test_registry.py`, `test_eval_cli_offline.py`, `test_eval_database.py`.
