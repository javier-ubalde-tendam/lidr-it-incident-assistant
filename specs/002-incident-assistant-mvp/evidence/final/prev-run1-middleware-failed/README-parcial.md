# T059 — Suite completa y evidencias técnicas (I4-E1) — ESTADO PARCIAL

Fecha: 2026-12-18. Proyecto desechable `fixture-i2d2-prov` (`POSTGRES_HOST_PORT=55433`), imagen reconstruida (`build.log`), sin `OPENAI_API_KEY`.
Script: `run-phase1.sh`. Los informes originales están también en `reports/final/`.

## Fase 1 — offline

| Comando | Exit real | Resultado | Ruta |
|---|---|---|---|
| `pytest -m "not provider"` (offline-1) | 1 | 2244 passed, **1 failed**, 39 deselected | `offline-1/` |
| `pytest -m "not provider"` (offline-2) | 1 | 2244 passed, **1 failed**, 39 deselected | `offline-2/` |
| `pytest` frontend | 0 | 159 passed | `frontend/` |
| `ruff check` backend / frontend | 0 / 0 | limpios | `lint/ruff-check-*.log` |
| `ruff format --check` backend / frontend | 0 / 0 | limpios | `lint/ruff-format-*.log` |
| `mypy` backend / frontend | 0 / 0 | limpios | `lint/mypy-*.log` |
| `compare_offline.py offline-1 offline-2` | 0 | idénticos: 2245 nodeid, mismo resultado, 240 requisitos con el mismo mapa | `compare-offline.txt` |

### Fallo observado (no oculto)
`tests/unit/api/test_middleware.py::test_each_request_logs_method_route_template_status_and_duration` falla en ambas ejecuciones.
Causa: la aserción `"42" not in output` (test.py:69) coincide con la marca de tiempo del log (`21:42:04` / `.422`), es decir, depende de la hora, no del código. En T057 también falló en el baseline HEAD.
El fallo preexistente de T057 (`test_unchanged_indexable_text_needs_no_provider_call`, dependiente del orden) **no apareció** en estas ejecuciones.
No se ha modificado ningún test ni código (sin autorización).

## Fase 2 (proveedor real) y Fase 3 (cobertura): NO ejecutadas
T059 permanece sin marcar.
