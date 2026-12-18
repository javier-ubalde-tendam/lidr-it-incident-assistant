# T059 — Suite completa y evidencias técnicas (I4-E1)

Fecha: 2026-12-18. Proyecto desechable `fixture-i2d2-prov` (puerto 55433), imagen reconstruida (`build.log`).
Fase 1 sin `OPENAI_API_KEY` (`run-phase1.sh`). Informes originales también en `reports/final/`.

## Comandos, exit real y resultado

| Comando | Exit real | Resultado | Ruta |
|---|---|---|---|
| `pytest -m "not provider"` (offline-1) | 0 | 2245 passed, 39 deselected | `offline-1/` |
| `pytest -m "not provider"` (offline-2) | 0 | 2245 passed, 39 deselected | `offline-2/` |
| `pytest` frontend | 0 | 159 passed | `frontend/` |
| `ruff check` backend / frontend | 0 / 0 | limpios | `lint/ruff-check-*.log` |
| `ruff format --check` backend / frontend | 0 / 0 | limpios | `lint/ruff-format-*.log` |
| `mypy` backend / frontend | 0 / 0 | limpios | `lint/mypy-*.log` |
| `compare_offline.py offline-1 offline-2` | 0 | idénticos: 2245 nodeid, mismo resultado, 240 requisitos con el mismo mapa | `compare-offline.txt` |
| `pytest -m provider -v` (override `reports/inc4-c1/provider.override.yml`) | 0 | 39 passed, 2245 deselected, 119 s | `provider/` |
| `coverage_check.py` | 0 | 96 de 102 acreditados; 6 sin test automatizado (evaluación/manual/documental) | `coverage.md`, `coverage-table.md` |

## Fase 2 (proveedor real)
Fecha 2026-12-18 (21:52 UTC). Modelo solicitado y devuelto: `gpt-6-luna` (Triage e Investigador); embeddings `text-embedding-3-small@1536`.
13 análisis, 76 llamadas LLM, 185 214 tokens de entrada y 8 238 de salida, coste estimado 0,0092 USD; 43 llamadas de embeddings (2 807 tokens, sin precio
configurado). Ninguna evaluación de retrieval repetida. Incluye T030, T031, T045 y `test_provider_search.py` (001/T116). Detalle: `provider/provider-consumption.json`.

## Fallo encontrado y corrección autorizada
La primera ejecución offline (`prev-run1-middleware-failed/`, 2244 passed + 1 failed, ambas veces) falló en
`tests/unit/api/test_middleware.py::test_each_request_logs_...`: `"42" not in output` coincidía con la marca de tiempo (`21:42`, `.422`).
Corregido el test (autorizado): se excluyen `timestamp` y `duration_ms` antes de la aserción (`backend/tests/unit/api/test_middleware.py`).
Las ejecuciones de esta carpeta son las repetidas tras los cambios. El fallo preexistente de T057 (`test_unchanged_indexable_text_needs_no_provider_call`) no apareció en ninguna.

Esta ejecución es la evidencia aportable a **T141 de 001**, que sigue pendiente en 001.

## Etiquetado y repetición (autorizado)
Con 21 huecos de cobertura (`prev-run2-before-tagging/`), se añadieron solo marcadores `@pytest.mark.req` (9 ficheros de `backend/tests`, ver `coverage.md`) y se repitieron offline-1, offline-2, frontend y lint
(todas verdes, tabla anterior). La suite `provider` no se repitió: ningún test de `tests/provider/` cambió.
`run-phase1.sh` genera offline, frontend y lint; `coverage_check.py` y `compare_offline.py` generan la cobertura y la comparación.
