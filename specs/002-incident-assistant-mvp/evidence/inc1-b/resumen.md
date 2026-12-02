# Evidencias del grupo I1-B (T007–T011)

**Fecha**: 2026-12-02 · No sustituyen al checkpoint del incremento 1 (T014, `evidence/inc1/`), que
repetirá la suite offline completa. Los informes de cada ejecución se conservan por separado
(`REPORTS_DIR`) y también en `reports/inc1-b/` (ignorado por Git).

## Contenido

| Ruta | Contenido |
|---|---|
| `../inc1-scrypt-cost.md` | T007: memoria y latencia de un login con scrypt (R12) |
| `scrypt-cost-measure.py` | Script de medición ejecutado (credenciales ficticias, BD temporal) |
| `tdd-red/` | Fase roja: los 11 módulos de test nuevos fallan en la recogida antes de implementar |
| `focused/` | Pruebas focalizadas de T007–T010 (155 tests): `junit.xml`, `traceability.json` |
| `acceptance-us1/` | Aceptación de US1, T011 (7 tests): `junit.xml`, `traceability.json` |
| `regression-subset/` | Subconjunto de 001 adyacente a lo modificado (242 tests); **no** sustituye a la regresión completa de T014 |

## Comandos ejecutados (Docker Compose; el código de salida real se contrastó con JUnit)

```powershell
# Focalizadas (exit 0; JUnit: 155 tests, 0 fallos, 0 errores, 0 omitidos)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc1-b/focused `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-b/focused/junit.xml" test pytest `
  tests/unit/auth tests/unit/cli/test_manage_users_args.py tests/unit/test_api_surface.py `
  tests/integration/test_auth_service.py tests/integration/test_manage_users.py `
  tests/integration/test_catalog_service.py tests/integration/test_ticket_query_service.py `
  tests/integration/test_scope_guards.py tests/integration/api -q
# Aceptación US1 (exit 0; JUnit: 7 tests, 0 fallos)
docker compose --profile test run --rm -e REPORTS_DIR=/reports/inc1-b/acceptance-us1 `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-b/acceptance-us1/junit.xml" test pytest `
  tests/acceptance/test_us1_auth_query.py -q
# Calidad estática, limitada a los ficheros del grupo (exit 0)
docker compose --profile test run --rm test sh -c "ruff check <ficheros> && ruff format --check <ficheros> && mypy"
```

`ruff check` y `ruff format --check`: 44 ficheros del grupo sin incidencias; `mypy` strict: 93
ficheros fuente sin errores. Subconjunto de 001 (exit 0, JUnit 242 tests, 0 fallos): `tests/unit/api`,
logging y configuración, CLIs, `test_migrations`, `test_migration_0002`, `test_report_and_logs_sanitized`,
`test_seed_user`, `test_support_harness`, `test_provenance_guard`, `test_lazy_provider`, aceptación US1
y US4 de 001.

Comprobación adicional (no persistida como test): humo extremo a extremo en el contenedor `test` con
una BD temporal, `scripts/manage_users.py` (alta, duplicado ⇒ 1, contraseña corta ⇒ 1, `--password`
⇒ 2 sin eco, `list`) y `uvicorn --no-access-log` (health 200, 401 sin token, login erróneo/correcto,
consulta, logout, 404 uniforme); los logs del servidor no contenían token, contraseñas ni la consulta `q`.

## Cambios en pruebas existentes de 001

Solo `backend/tests/unit/test_api_surface.py`, expresamente autorizado por D-11 (T010): se sustituye
la aserción de rutas («solo `/health`, ninguna ruta con `search` o `resolution`») por la lista blanca
exacta método + ruta del incremento 1 (`tests/support/route_whitelist.py`); el test de servicios de
recuperación y resoluciones separados queda intacto. Ninguna otra prueba ni *helper* de 001 cambia.

## Decisión de implementación a validar

`GET /tickets/{id}` devuelve el `history` de las 50 entradas más recientes **más reciente primero**
(el contrato no fija el orden de presentación).
