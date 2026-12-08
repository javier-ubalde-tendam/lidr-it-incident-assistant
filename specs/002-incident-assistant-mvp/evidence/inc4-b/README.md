# Evidencias I4-B (T046–T052) — 2026-12-08

**Alcance**: dataset `synthetic-v1` y framework de evaluación de IA, verificados **sin proveedores**
(ninguna llamada a OpenAI: `offline_api_guard`, sin `OPENAI_API_KEY`). Estas pruebas usan datos y
dobles deterministas: **no son evidencia de calidad de IA**. La línea base real es T053 (I4-C).

| Carpeta | Contenido | Resultado |
|---|---|---|
| `t046-t048/` | `test_preflight.py`, `test_registry.py` (unitarios) y `test_eval_database.py` (integración, PostgreSQL real, sin indexar) | 39 passed, exit 0 |
| `t049/` | `test_retrieval_metrics.py` | 7 passed, exit 0 |
| `t050/` | `test_assistant_metrics.py` y `test_eval_observations.py` (integración con `seed_full_analysis`) | 21 passed, exit 0 |
| `t051/` | `test_judge_parsing.py`, `test_human_review.py` | 25 passed, exit 0 |
| `t052/` | `test_compare.py` | 10 passed, exit 0 |
| `cli-tests/` | `test_eval_cli_offline.py` (ayuda, modo plan, bloqueo formal) | 18 passed, exit 0 |
| `unit-regression/` | `tests/unit` completo + `tests/integration/evals` | 1491 passed, exit 0 |
| `lint/backend.log` | `ruff check .`, `ruff format --check .`, `mypy` (paquete) y `mypy evals` | sin incidencias, exit 0 |
| `lint/backend-mypy-config.log` | Tras añadir `evals` a `[tool.mypy] packages` en `pyproject.toml`: `ruff check .`, `ruff format --check .`, `mypy` estándar (158 ficheros, incluye `evals`) | sin incidencias, exit 0 |
| `cli/` | `--help` de las 6 CLIs (exit 0); *preflight* estructural (`ok`, exit 0) y formal (exit 3: 31 `labels_not_reviewed`, `kb_draft_not_reviewed`, `openai_api_key_missing`); modo plan de `retrieval.run`/`assistant.run` (exit 0, 0 llamadas); `assistant.run --authorize-provider-run` bloqueado en el *preflight* formal (exit 3); 0 bases `ia_*` residuales | conforme |
| `red/` | Fase roja de T048, T049, T051 y T052 (`ModuleNotFoundError` antes de implementar) | exit 2 |

Reproducción: `sh reports/inc4-b/run-verification.sh` desde la raíz (PowerShell: `bash`/Git Bash).

**Desviaciones**: la fase roja de T050 no se registró por separado (los tests se escribieron antes que
`metrics.py`, pero se ejecutaron por primera vez ya con la implementación). La regresión ejecutada es la
capa unitaria completa más las pruebas de integración nuevas; la suite offline completa se reserva para
el checkpoint (T059).
