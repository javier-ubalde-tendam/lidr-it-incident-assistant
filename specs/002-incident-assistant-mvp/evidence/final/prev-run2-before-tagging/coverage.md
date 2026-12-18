# T059 — Cobertura de requisitos de 002 (Fase 3)

Fecha: 2026-12-18. Generado con `coverage_check.py` a partir de `offline-1/`, `provider/` y `frontend/` (`traceability*.json`).
Criterio: ≥ 1 test `req` con resultado `passed`. `skipped`, `not_run` y `failed` no acreditan (la columna «no acreditan» cuenta
los `not_run` de la suite que no ejecutó ese test, p. ej. los tests `provider` en la suite offline). Los IDs se leen de las definiciones de `spec.md`
(49 FR, 14 SC, 39 escenarios US).

**Regla de etiquetas.** Solo cuentan las etiquetas `002:<ID>`. Las etiquetas sin prefijo (`US4-AS1`, `SC-007`…) son ambiguas con 001 y solo se aceptan en
`tests/acceptance/test_us4_hitl.py`, cuyo docstring la declara de 002. Resto de etiquetas sin prefijo: no acreditan.

## Resultado: 21 huecos de 102 identificadores (81 acreditados por tests automatizados)

| Hueco | Situación real | Referencia |
|---|---|---|
| US1-AS1, AS2, AS3, AS4, AS6 | Existe `tests/acceptance/test_us1_auth_query.py` (pasa), pero solo etiqueta FR (`002:FR-001/005/006/007`), no el escenario. **No se da por acreditado**; es un hueco de etiquetado, no se inventa ningún test. | `offline-1/` |
| US5-AS1, AS2, AS3, AS5, AS6, AS8 | Igual: `test_us5_confirmed_resolutions.py` (pasa) etiqueta FR/SC, no los escenarios. US5-AS4 y AS7 sí se acreditan con T045 (provider). | `offline-1/`, `provider/` |
| SC-011 | Etiqueta sin prefijo en `test_analysis_repository.py` (passed): no acredita por la regla. | — |
| SC-012 (a/b/c) | (a) `SC-012a` sin prefijo en `tests/unit/regression/test_analysis_golden.py` (passed) y comparación offline-1/offline-2 idéntica (`compare-offline.txt`); (b) línea base real: `../evals/` (T053); (c) regresión: `tasks.md` marca T055 `[X]` y existe `../evals-v2/t055/`, pero **no se acredita aquí**: queda pendiente de que T061 la confirme. | `compare-offline.txt`, `../evals/`, `../evals-v2/t055/` |
| FR-047 | Criterio documental (matriz académica, D-14): T061, pendiente. Etiqueta sin prefijo en `test_eval_database.py`, no acredita. | T061 |
| FR-049 | Sin tag `req`. Guardas de alcance de T057 (`test_scope_guards.py`, 20 passed backend / 7 frontend) sin etiqueta. | `t057/README.md` |
| SC-001, SC-014 | Criterios manuales de T060 (recorrido y README): **pendientes**. | T060 |
| US6-AS2 | Sin tag `002:`; relacionado con SC-011 (hueco anterior). | — |
| US6-AS3 | Determinismo offline: `compare-offline.txt` (2245 tests idénticos) y SC-012a (sin prefijo). | `compare-offline.txt` |
| US6-AS4 | Evaluación real, no test automatizado: informes de T053. | `../evals/` |
| US6-AS5 | Regresión: ver SC-012(c); pendiente T061. | `../evals-v2/t055/` |

Aceptación manual E/F de US5 (I4-A): `../inc4-a/manual-acceptance.md` (confirmada por el responsable; E.3/US5-AS7 parcial por decisión expresa), no sustituye a un test.

**Nota T141 (001):** esta ejecución completa (offline x2, frontend y `-m provider`, incluido `test_provider_search.py` de 001/T116) es la evidencia aportable a T141 de 001, que sigue **pendiente en 001**; 002 no lo marca. T135 tampoco: el retrieval se evaluó una sola vez en T053.

## Detalle por identificador

### FR (49)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| FR-001 | 159 | {'offline': 141, 'frontend': 18} | {'not_run': 141} |
| FR-002 | 46 | {'offline': 46} | {'not_run': 46} |
| FR-003 | 42 | {'offline': 42} | {'not_run': 42} |
| FR-004 | 1 | {'offline': 1} | {'not_run': 1} |
| FR-005 | 71 | {'offline': 57, 'frontend': 14} | {'not_run': 57} |
| FR-006 | 64 | {'offline': 50, 'frontend': 14} | {'not_run': 50} |
| FR-007 | 69 | {'offline': 69} | {'not_run': 69} |
| FR-008 | 94 | {'offline': 94} | {'not_run': 94} |
| FR-009 | 213 | {'offline': 213} | {'not_run': 213} |
| FR-010 | 113 | {'offline': 113} | {'not_run': 113} |
| FR-011 | 110 | {'offline': 110} | {'not_run': 110} |
| FR-012 | 104 | {'offline': 104} | {'not_run': 104} |
| FR-013 | 235 | {'offline': 220, 'provider': 15} | {'not_run': 235} |
| FR-014 | 190 | {'offline': 190} | {'not_run': 190} |
| FR-015 | 147 | {'offline': 146, 'frontend': 1} | {'not_run': 146} |
| FR-016 | 54 | {'offline': 54} | {'not_run': 54} |
| FR-017 | 53 | {'offline': 53} | {'not_run': 53} |
| FR-018 | 92 | {'offline': 92} | {'not_run': 92} |
| FR-019 | 68 | {'offline': 53, 'provider': 15} | {'not_run': 68} |
| FR-020 | 100 | {'offline': 85, 'provider': 15} | {'not_run': 100} |
| FR-021 | 176 | {'offline': 161, 'provider': 15} | {'not_run': 176} |
| FR-022 | 90 | {'offline': 75, 'provider': 15} | {'not_run': 90} |
| FR-023 | 200 | {'offline': 200} | {'not_run': 200} |
| FR-024 | 96 | {'offline': 83, 'provider': 13} | {'not_run': 96} |
| FR-025 | 138 | {'offline': 125, 'provider': 13} | {'not_run': 138} |
| FR-026 | 5 | {'provider': 5} | {'not_run': 5} |
| FR-027 | 107 | {'offline': 92, 'provider': 15} | {'not_run': 107} |
| FR-028 | 77 | {'offline': 64, 'provider': 13} | {'not_run': 77} |
| FR-029 | 138 | {'offline': 123, 'provider': 15} | {'not_run': 138} |
| FR-030 | 109 | {'offline': 86, 'frontend': 23} | {'not_run': 86} |
| FR-031 | 62 | {'offline': 62} | {'not_run': 62} |
| FR-032 | 85 | {'offline': 62, 'frontend': 23} | {'not_run': 62} |
| FR-033 | 93 | {'offline': 72, 'frontend': 21} | {'not_run': 72} |
| FR-034 | 72 | {'offline': 72} | {'not_run': 72} |
| FR-035 | 93 | {'offline': 72, 'frontend': 21} | {'not_run': 72} |
| FR-036 | 84 | {'offline': 79, 'provider': 5} | {'not_run': 84} |
| FR-037 | 60 | {'offline': 39, 'frontend': 21} | {'not_run': 39} |
| FR-038 | 89 | {'frontend': 89} | — |
| FR-039 | 43 | {'frontend': 43} | — |
| FR-040 | 92 | {'frontend': 92} | — |
| FR-041 | 130 | {'offline': 130} | {'not_run': 130} |
| FR-042 | 102 | {'offline': 96, 'frontend': 6} | {'not_run': 96} |
| FR-043 | 251 | {'offline': 251} | {'not_run': 251} |
| FR-044 | 178 | {'offline': 178} | {'not_run': 178} |
| FR-045 | 95 | {'offline': 95} | {'not_run': 95} |
| FR-046 | 9 | {'offline': 9} | {'not_run': 9} |
| FR-047 | 0 | — | — |
| FR-048 | 29 | {'offline': 29} | {'not_run': 29} |
| FR-049 | 0 | — | — |

### SC (14)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| SC-001 | 0 | — | — |
| SC-002 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-003 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-004 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-005 | 13 | {'provider': 13} | {'not_run': 13} |
| SC-006 | 13 | {'provider': 13} | {'not_run': 13} |
| SC-007 | 2 | {'offline': 2} | {'not_run': 2} |
| SC-008 | 5 | {'provider': 5} | {'not_run': 5} |
| SC-009 | 15 | {'offline': 15} | {'not_run': 15} |
| SC-010 | 42 | {'offline': 27, 'provider': 15} | {'not_run': 42} |
| SC-011 | 0 | — | — |
| SC-012 | 0 | — | — |
| SC-013 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-014 | 0 | — | — |

### Escenarios US (39)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| US1-AS1 | 0 | — | — |
| US1-AS2 | 0 | — | — |
| US1-AS3 | 0 | — | — |
| US1-AS4 | 0 | — | — |
| US1-AS5 | 19 | {'offline': 19} | {'not_run': 19} |
| US1-AS6 | 0 | — | — |
| US2-AS1 | 15 | {'provider': 15} | {'not_run': 15} |
| US2-AS2 | 15 | {'provider': 15} | {'not_run': 15} |
| US2-AS3 | 15 | {'provider': 15} | {'not_run': 15} |
| US2-AS4 | 15 | {'provider': 15} | {'not_run': 15} |
| US2-AS5 | 15 | {'provider': 15} | {'not_run': 15} |
| US2-AS6 | 15 | {'provider': 15} | {'not_run': 15} |
| US3-AS1 | 15 | {'provider': 15} | {'not_run': 15} |
| US3-AS2 | 15 | {'provider': 15} | {'not_run': 15} |
| US3-AS3 | 15 | {'provider': 15} | {'not_run': 15} |
| US3-AS4 | 13 | {'provider': 13} | {'not_run': 13} |
| US3-AS5 | 13 | {'provider': 13} | {'not_run': 13} |
| US3-AS6 | 13 | {'provider': 13} | {'not_run': 13} |
| US3-AS7 | 13 | {'provider': 13} | {'not_run': 13} |
| US4-AS1 | 1 | {'offline': 1} | {'not_run': 1} |
| US4-AS2 | 1 | {'offline': 1} | {'not_run': 1} |
| US4-AS3 | 1 | {'offline': 1} | {'not_run': 1} |
| US4-AS4 | 1 | {'offline': 1} | {'not_run': 1} |
| US4-AS5 | 3 | {'offline': 3} | {'not_run': 3} |
| US4-AS6 | 1 | {'offline': 1} | {'not_run': 1} |
| US5-AS1 | 0 | — | — |
| US5-AS2 | 0 | — | — |
| US5-AS3 | 0 | — | — |
| US5-AS4 | 5 | {'provider': 5} | {'not_run': 5} |
| US5-AS5 | 0 | — | — |
| US5-AS6 | 0 | — | — |
| US5-AS7 | 5 | {'provider': 5} | {'not_run': 5} |
| US5-AS8 | 0 | — | — |
| US6-AS1 | 16 | {'offline': 1, 'provider': 15} | {'not_run': 16} |
| US6-AS2 | 0 | — | — |
| US6-AS3 | 0 | — | — |
| US6-AS4 | 0 | — | — |
| US6-AS5 | 0 | — | — |
| US6-AS6 | 15 | {'provider': 15} | {'not_run': 15} |

**Sin test `req` en passed (21):** FR-047, FR-049, SC-001, SC-011, SC-012, SC-014, US1-AS1, US1-AS2, US1-AS3, US1-AS4, US1-AS6, US5-AS1, US5-AS2, US5-AS3, US5-AS5, US5-AS6, US5-AS8, US6-AS2, US6-AS3, US6-AS4, US6-AS5
