# Evidencias del grupo I1-A (T001–T006)

**Fecha**: 2026-12-02 · No sustituyen al checkpoint del incremento 1 (T014, `evidence/inc1/`).
Los informes de cada suite se conservan en directorios separados (`REPORTS_DIR`).

## Contenido

| Ruta | Contenido |
|---|---|
| `../inc1-python314-compat.md` | T001: compatibilidad de Streamlit con Python 3.14 y versiones resueltas |
| `offline/` | Suite offline completa del backend (incluye 001): `junit.xml`, `traceability.json` |
| `frontend/` | Suite del frontend: `junit.xml`, `traceability-frontend.json` |
| `tdd-red/` | Fase roja (los tests fallan antes de la implementación): migración 0002, T006 y frontend |

## Comandos ejecutados (Docker Compose)

```powershell
# Suite offline del backend (001 + nuevos): 895 passed, 6 deselected (provider), 0 failed
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc1-a/offline `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-a/offline/junit.xml" test pytest -m "not provider" -q
# Frontend: 2 passed
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc1-a/frontend `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-a/frontend/junit.xml" ui-test pytest -q
# Calidad estática
docker compose --profile test run --rm test sh -c "ruff check . ; ruff format --check . ; mypy"
docker compose --profile test run --rm ui-test ruff check .
docker compose --profile test run --rm ui-test ruff format --check .
docker compose --profile test run --rm ui-test mypy
```

Resultados: `ruff check` y `ruff format --check` sin incidencias (backend 165 ficheros, frontend 7);
`mypy` strict sin errores (backend 72 ficheros fuente, frontend 5). La suite offline contiene 56
tests nuevos y 839 de 001, todos en verde (0 fallos, 0 omitidos).

## T005 — Cambios en pruebas existentes de 001 (D-15; riesgo R10)

La FK `ticket_resolutions.confirmed_by_user_id → users(id)` de la migración 0002 hizo fallar
`test_valid_imported_and_confirmed_resolutions_coexist` (la resolución confirmada sembrada
referenciaba un usuario inexistente). Se resolvió solo en la preparación de datos:

| Fichero | Cambio | Motivo |
|---|---|---|
| `backend/tests/support/builders.py` | Añade `seed_user` y `ensure_user`; `seed_confirmed_resolution` llama a `ensure_user` para su `confirmed_by_user_id` | Cada resolución confirmada necesita un usuario real; el id se conserva (1 por defecto), de modo que las aserciones existentes no cambian |
| `backend/tests/integration/test_provenance_guard.py` | En `test_only_a_confirmed_resolution_with_user_and_instant_is_accepted`, siembra el usuario 7 antes del `INSERT` | El `INSERT` directo con `confirmed_by_user_id=7` requiere ese usuario; **ninguna aserción modificada** |

Sin cambios: `backend/tests/support/human_data.py` (`seed_human_data` ya pasa por
`seed_confirmed_resolution`, que crea o reutiliza los usuarios 1…N) y
`backend/tests/integration/test_migrations.py` (el caso con `confirmed_by_user_id=7` sobre una
resolución importada se rechaza por el `CHECK` antes de evaluar la FK, y el resto usa el helper).
Los tests nuevos de los helpers están en `backend/tests/integration/test_seed_user.py`.
