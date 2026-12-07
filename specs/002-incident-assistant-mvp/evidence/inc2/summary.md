# Evidencias del incremento 2 — I2-D2 (T030–T032) — 2026-12-06

**Estado: T030, T031 y T032 completadas** (evidencias en este directorio; sin commit).

## Resultados (tras la corrección autorizada del runner)
| Evidencia | Resultado | Ruta |
|---|---|---|
| Suite offline backend ×2 (incluye golden, sin regenerar) | 1916 passed en ambas; mismos `nodeid` y resultados | `offline/offline-1`, `offline/offline-2` |
| Frontend (`ui-test`) | 108 passed; Ruff/format/mypy limpios | `frontend/` |
| Ruff, format y mypy backend | limpios (129 ficheros mypy) | comprobado tras los últimos cambios |
| `pytest -m provider` consolidado | **34 passed**, 0 failed, 0 skipped (1916 deseleccionados), 2026-12-06 | `provider/junit.xml`, `pytest.log` |
| Ejecuciones previas (no evidencia) | run1: 1 failed (test D-12); run2: 2 failed (límite 10 + search_failed); run3: 1 failed (search_failed) | `provider/failed-runs/` |

## Defecto corregido (autorizado)
`agents/runner.py::_check_output` rechazaba como `tools_not_used` una etapa cuyas herramientas solo habían **fallado** en ejecución
(p. ej. `search_unavailable`), ocultando `search_failed` (US3-AS7). Ahora cuenta como uso de herramienta cualquier llamada con resultado
`executed` o `failed`; los rechazos previos (no autorizada, argumentos, límite) siguen sin contar. Prueba unitaria nueva en
`tests/unit/agents/test_runner.py`. El validador del Triage (`executed_tool_calls`) no se ha tocado. La verificación real de
`search_failed` (Investigador completado con `search_failed`) se observó en la ejecución consolidada final; es dependiente del modelo, por lo
que la garantía determinista es la prueba unitaria.

## Hallazgos y ajustes de pruebas
- El catálogo vigente agrega valores de todos los tickets: una etiqueta exclusiva del ticket analizado aparece en el catálogo como
  `{value, ticket_count}`. Fuera del catálogo no aparece (test D-12 ajustado a esa semántica; hallazgo a validar).
- El límite acumulado de 10 antecedentes es por etapa y solo del Investigador; el Triage no lo tiene (test corregido).
- Test de I1 `test_us1_as5` actualizado: `analyses` se lee desde T029; se exige solo lectura.

## Observado (orientativo, sin umbrales)
Situaciones: A-04, B-04, C-04, E-06 `relevant_with_resolutions`; F-04 `relevant_without_resolutions`; G-01, J-01
`insufficient_relevance`; S-03 `relevant_without_resolutions` (solo sintéticas, sin pasos). Inyección de FX-C-02 entregada al modelo: sí;
comando histórico entregado: sí; resoluciones sintéticas entregadas: sí. Recuperación semántica de FX-A-04: top-5 con FX-A-01 primero.

## Consumo efectivo (ejecución consolidada final; tarifas de `.env.example`, **no verificadas**)
Modelo solicitado/devuelto `gpt-6-luna`, razonamiento `low`. 12 análisis, 63 llamadas LLM, 152.116 tokens de entrada, 8.194 de salida
(573 de razonamiento), latencia LLM ≈ 74 s, coste estimado ≈ 0,02 USD. Embeddings: 40 llamadas, 2.820 tokens.
Ejecuciones previas: 71, 75 y 64 llamadas (≈ 0,02 USD cada una). Indexación demo: 960 tokens (principal) + 75 (sintético). Total
acumulado estimado < 0,15 USD. Detalle en `provider/provider-consumption.json`.

## Cierre de T032
- Aceptación manual A, B, C y G: confirmada por el responsable el 2026-12-07 (`manual-acceptance.md`).
- Dataset operativo sintético ampliado a 2.000 tickets (BD aislada `fixture-i2d2-ops`) y exploración: `exploratory-notes.md`
  (hallazgos: límites por defecto del Investigador justos con datos densos; sin recomendaciones con resoluciones sintéticas sin revisar).
- Sin commit. Proyectos Compose aislados aún levantados (`fixture-i2d2`, `-synth`, `-ops`, `-prov`); limpieza pendiente de petición.

## Verificación final de la suite offline (2026-12-07, tras los cambios posteriores a las evidencias)
Con los nuevos límites por defecto del Investigador y los ajustes de tests: **1916 passed** (34 `provider` deseleccionados), Ruff, format y mypy limpios
(`offline/offline-final/`). Una ejecución previa detectó 1 fallo de entorno (`test_configured_top_k_limits_apply`, por `AGENT_SEARCH_MAX_TOP_K=10` heredado de `.env`
vía Compose); se aisló en la fábrica `make_deps` (`tests/conftest.py`). La suite de proveedor no se repitió (no afectan los cambios).
