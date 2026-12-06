# Evidencias I2-D1 (T028 y T029)

Fecha: 2026-12-06. Sin llamadas externas a OpenAI; sin cambios en datos de desarrollo ni en la BD
de desarrollo (la migración 0003 sigue sin aplicarse a ella).

## Resultados

| Comprobación | Resultado | Informe |
|---|---|---|
| T028 focalizada (API de análisis + fallo real de proveedor + superficie de rutas) | 20 passed | reports/inc2-d1/t028/junit.xml |
| Regresión backend de componentes afectados | 338 passed | reports/inc2-d1/regression-backend/junit.xml |
| Frontend completo (AppTest; 26 pruebas nuevas de T029) | 108 passed | reports/inc2-d1/frontend/junit.xml |
| Comprobaciones finales (API, repositorio de análisis, unit api/orquestación, superficie de rutas) | 303 passed | reports/inc2-d1/final-checks/junit.xml |
| Ruff backend y frontend / mypy (129 y 13 ficheros) | limpios | - |

La regresión completa queda reservada para T032.

## Comprobaciones finales de aprobación

1. **api-rest.md**: documentados `origin` (fuentes de resolución), `changed_parts`
   (`latest_analysis`, `AnalysisSummary`, `AnalysisDetail`) y la protección de la traza por valor.
2. **201 ante `StaleExecution`**: documentado en §5. Se verificó y **corrigió un incumplimiento**:
   la API devolvía el análisis *más reciente* del ticket, que podía ser otro (p. ej. uno nuevo en
   curso). Ahora el orquestador adjunta a la excepción el `analysis_id` perdido y la API describe
   exactamente ese análisis (creado y cerrado `failed`/`interrupted`).
   Prueba: `tests/unit/api/test_analyze_stale_execution.py` (con un análisis posterior `running`).
3. **Recuperación no cierra ejecuciones activas**: confirmado. `_recover` solo cierra `running`
   con `requested_at` anterior a `ANALYSIS_TIMEOUT + ANALYSIS_STALE_GRACE`. Ya lo cubría
   `test_analysis_repository.py` (`..._that_is_not_stale_is_never_recovered`, barrido selectivo);
   se añadió la prueba del arranque de la API
   (`test_startup_recovery_never_closes_an_active_analysis`).
4. **Trazas y valores sensibles**: se verificó y **corrigió un incumplimiento**: solo se filtraban
   claves; un valor sensible almacenado bajo una clave permitida (p. ej. `query_source`,
   `error_code`, `model_returned`, `section`) habría salido. Ahora `safe_value` publica solo números,
   booleanos o códigos cortos sin espacios (`[A-Za-z0-9_.:-]{1,64}`, con sufijo `@dígitos` para
   `openai:text-embedding-3-small@1536`); el resto es `null`. Prueba:
   `test_trace_protects_sensitive_values_not_only_keys` (correo, DNI ficticio y clave ficticia).
5. **Solo el último análisis en Streamlit**: cumple. T029 exige mostrar el análisis y recuperar
   con `?latest=true`; spec US2-AS6 y FR-006 piden «el análisis más reciente sin volver a ejecutarlo»
   y que uno nuevo no altere los anteriores (la API los conserva y los lista). El histórico en la UI
   no está en T029; queda como posible ampliación futura.
