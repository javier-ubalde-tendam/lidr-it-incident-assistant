# Evidencias del grupo I2-A (T015, T016, T017, T023)

**Fecha**: 2026-12-03 · No sustituyen al checkpoint del incremento 2. Los informes de cada ejecución
se conservan por separado (`REPORTS_DIR`) y también en `reports/inc2-a/` (ignorado por Git). Todas las
ejecuciones se hicieron con Docker Compose; el código de salida real se contrastó con JUnit.

## Contenido

| Ruta | Contenido |
|---|---|
| `tdd-red/` | Fase roja: `junit-t015-red.xml` (error de recogida: faltaban los modelos) y `junit-t023-red.xml` (11 tests fallan: no existe `get_resolution_version`) |
| `focused/` | Pruebas focalizadas de T015–T017 y T023 (261 tests): `junit.xml`, `traceability.json` |
| `regression/` | Regresión focalizada de 001 (1 097 tests: todo `tests/unit`, migraciones, resoluciones, recuperación, indexación, guardas de alcance/escritura/procedencia, API y aceptación US1/US3/US4): `junit.xml`, `traceability.json`. **No** sustituye a la regresión completa del checkpoint |
| `static-checks.log` | `ruff check .`, `ruff format --check .` y `mypy` (strict) de todo el backend |
| `migration-0003-on-dev-copy.json` | `upgrade 0003` → `downgrade 0002` → `upgrade 0003` sobre una **copia** de la BD de desarrollo: recuentos y huellas de contenido de los datos de Mendeley idénticos; tablas nuevas vacías |
| `t023-on-dev-copy.json` | T023 sobre la copia: 303/303 versiones exactas recuperadas con procedencia sintética inequívoca |
| `counts-before.txt`, `counts-after.txt` | Recuentos de la BD de desarrollo antes y después del grupo (idénticos, revisión `0002`) |
| `verify_0003_on_copy.py`, `verify_t023_on_copy.py` | Scripts ejecutados (solo lectura/BD copiada; no imprimen credenciales ni datos de tickets) |

## Comandos ejecutados

```powershell
# Focalizadas (exit 0; JUnit: 261 tests, 0 fallos, 0 errores, 0 omitidos)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2-a/focused `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc2-a/focused/junit.xml" test pytest `
  tests/integration/test_migration_0003.py tests/integration/test_migration_0002.py tests/unit/llm `
  tests/unit/test_config_llm.py tests/unit/test_offline_api_guard.py `
  tests/unit/test_compose_environment.py tests/unit/orchestration `
  tests/integration/test_statement_timeout.py tests/integration/test_agent_embedding_unreachable.py `
  tests/unit/embeddings/test_agent_embedding_factory.py tests/integration/test_resolution_version_lookup.py -q
# Regresión focalizada de 001 (exit 0; JUnit: 1 097 tests, 0 fallos)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2-a/regression `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc2-a/regression/junit.xml" test pytest tests/unit <integración/aceptación de 001> -q
# Calidad estática (exit 0)
docker compose --profile test run --rm test ruff check . ; ruff format --check . ; mypy
# Compose sin resolver valores (exit 0)
docker compose --profile test config --quiet
```

## Cambios en pruebas existentes de 001

Solo `backend/tests/integration/test_migration_0002.py`: `test_0002_is_the_head_and_follows_0001`
afirmaba `head_revision() == "0002"`, que deja de ser cierto al existir 0003 por diseño. Se sustituye
por `test_0002_follows_0001` (la revisión 0002 sigue a la 0001, vía `ScriptDirectory`); el resto del
fichero queda intacto. `backend/tests/conftest.py` solo **añade** la fixture *autouse*
`offline_api_guard` y la constante `CLOSED_PORT_BASE_URL` (T016); no se modifican fixtures ni
aserciones existentes.

## Decisiones y desviaciones (aprobadas por el responsable el 2026-12-03)

Aprobadas: 1 (nombres de variables), 2 (defecto de `AGENT_SEARCH_MAX_TOP_K`), la adaptación del test
de la migración 0002, 6 (procedencia vía `ResolutionView`) y la limitación de la fase roja (4).
**Aplazamiento aprobado**: `tests/support/fake_llm_provider.py` (citado en T016) no se creó en I2-A por
no tener consumidor; queda registrado como trabajo pendiente en T021 (y anotado en T016) de `tasks.md`.

1. **Nombres de variables**: se usan los del contrato `configuration.md`
   (`TRIAGE_LLM_REASONING_EFFORT`, `INVESTIGATOR_LLM_REASONING_EFFORT`); el prompt del grupo citaba
   `TRIAGE_REASONING_EFFORT`/`INVESTIGATOR_REASONING_EFFORT`.
2. **`AGENT_SEARCH_MAX_TOP_K`** (defecto 10) debe cumplir `+ 1 ≤ SEARCH_MAX_TOP_K`. Un test de 001
   (`test_retrieval_query_handling`) usa `SEARCH_MAX_TOP_K=3`, que con un defecto fijo de 10 dejaría de
   arrancar. Si la variable **no** se fija, su defecto se ajusta a `SEARCH_MAX_TOP_K - 1`; si se fija
   explícitamente, se valida estrictamente (contrato).
3. **Sin cableado en `bootstrap`**: `build_llm_provider` y `build_agent_embedding_provider` existen y
   son perezosos, pero no se añaden a `AppDependencies` (lo harán T021/T026 con el orquestador).
4. **Fase roja**: capturada para T015 y T023. Para T016 y T017 los tests se escribieron antes que el
   código, pero no se guardó una ejecución roja separada.
5. **Migración 0003 no aplicada a la BD de desarrollo** (revisión `0002`): el servicio `migrate` la
   aplicará (aditiva, sin tocar tablas existentes) en el próximo `docker compose up`. Hasta
   reconstruir las imágenes, `api`/`migrate` actuales solo conocen 0002.
6. **Procedencia sintética recuperable sin cambios de modelo**: `ResolutionView` expone
   `provenance=imported` + `validation_status=not_validated_by_technician`, y tanto `ResolutionView`
   como `ResolutionVersionView` exponen `source_validation_status=synthetic_unreviewed`. La versión
   exacta no incluye la procedencia de la resolución (el contrato §3.2 no la añade): se obtiene del
   `ResolutionView` por `resolution_id` (`get_ticket_resolutions`).
7. **T014** está completada (`[X]`): el responsable aceptó manualmente los escenarios A y G el
   2026-12-03 (véase `../inc1/manual-acceptance.md`).
