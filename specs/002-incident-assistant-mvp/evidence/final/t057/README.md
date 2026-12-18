# T057 — Guardas de alcance completas (I4-D1)

Entorno: proyecto desechable `fixture-i2d2-prov` (`POSTGRES_HOST_PORT=55433`); sin llamadas a OpenAI.

| Comprobación | Exit | Resultado | Evidencia |
|---|---|---|---|
| pytest focalizado backend (`test_scope_guards.py`) | 0 | 20 passed | `junit-backend-focused.xml` |
| pytest focalizado frontend (`test_scope_guards.py`) | 0 | 7 passed | `junit-frontend-focused.xml` |
| ruff check / format --check / mypy backend | 0 / 0 / 0 | limpios | `ruff-*-backend.log`, `mypy-backend.log` |
| ruff check / format --check / mypy frontend | 0 / 0 / 0 | limpios | `ruff-*-frontend.log`, `mypy-frontend.log` |
| backend `tests/unit` + `tests/integration` | 1 | 2159 passed, 1 failed | `junit-backend-full.xml` |
| frontend completa | 0 | 159 passed | `junit-frontend-full.xml` |

Fallo de la suite completa de backend: `test_confirmed_resolution_service.py::test_unchanged_indexable_text_needs_no_provider_call`.
Es **preexistente**: falla igual en HEAD sin los cambios de T057 (`junit-baseline-head.xml`, `pytest-baseline-head.log`, donde
además falló `test_middleware.py::test_each_request_logs_...`), y pasa ejecutado en solitario (dependiente del orden por captura de logs).

Cambio de producción (autorizado, opción A): `AnalysisNotFound` movida de `orchestration/queries.py` a `domain/errors.py`
para que `approvals.service` no importe `orchestration`.
`bootstrap` es la raíz de composición y el único módulo fuera de `ingestion`/`cli` que instancia `ingestion.repositories.*`.
