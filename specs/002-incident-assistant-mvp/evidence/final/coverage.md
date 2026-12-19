# T059 — Cobertura de requisitos de 002 (Fase 3)

Fecha: 2026-12-18. Generado con `coverage_check.py` a partir de `offline-1/` (repetida tras etiquetar), `provider/` y `frontend/` (`traceability*.json`).
La suite `provider` se ejecutó una sola vez antes del etiquetado; ningún fichero de `tests/provider/` cambió después.
Criterio: ≥ 1 test `req` con resultado `passed`. `skipped`, `not_run` y `failed` no acreditan (la columna «no acreditan» cuenta los `not_run` de la suite
que no ejecutó ese test, p. ej. los tests `provider` en la suite offline). IDs leídos de las definiciones de `spec.md`: 49 FR, 14 SC y 39 escenarios US.

**Regla de etiquetas.** Cuentan las etiquetas `002:<ID>`. Las sin prefijo son ambiguas con 001 y solo se aceptan en `tests/acceptance/test_us4_hitl.py`
(su docstring la declara de 002). Etiquetado añadido en esta tarea (autorizado; solo `@pytest.mark.req`, ninguna lógica de test): escenarios US1-AS1/2/3/4/6 y
US5-AS1/2/3/5/6/8, `002:SC-011`, `002:US6-AS2`, `002:US6-AS3`, `002:SC-012a`, `002:FR-049` (`test_the_backend_has_no_servicenow_integration_nor_external_urls`).

## Resultado: 96 de 102 identificadores acreditados por tests `passed`; 6 sin test automatizado

| ID | Situación real | Referencia |
|---|---|---|
| FR-047 | Criterio documental (matriz académica, D-14). **Pendiente** de T061. | T061 |
| SC-001 | Criterio manual. **Acreditado con salvedades** por T060 (evidencia manual: `t060-guion.md`, `demo-cases.md`): recorrido 1–9 en `t060` en una sola sesión y solo con la interfaz; 10 análisis `completed`, línea base 6,11–14,55 s (mediana 10,73 s); paso 9 solo con la prueba dirigida de SYN-00085 (observaciones #6 y #7); ejecutado sobre base ya usada por los escenarios A–G, no recién importada; sin capturas registradas. | T060 |
| SC-014 | Criterio manual. **No acreditado**: la prueba con una persona que solo dispone del README no se realizó (`t060-sc014-checklist.md` preparada, sin ejecutar) por decisión expresa del responsable (2026-12-19), que cerró T060 sin ella; no se da por cumplido. | T060 |
| SC-012 | (a) acreditado: `002:SC-012a` (9 tests passed) y `compare-offline.txt` (dos ejecuciones idénticas). (b) línea base real ejecutada: `../evals/` (T053, sintética, no RA-08). (c) regresión: `tasks.md` marca T055 `[X]` y existe `../evals-v2/t055/`; **no se acredita aquí**, queda pendiente de que T061 la confirme. | `../evals/`, `../evals-v2/t055/` |
| US6-AS4 | Evaluación real, no test automatizado: informes de T053. | `../evals/` |
| US6-AS5 | Regresión de calidad: ver SC-012(c); **pendiente**, sin declararse cumplida. | `../evals-v2/t055/` |

Aceptación manual E/F de US5 (I4-A): `../inc4-a/manual-acceptance.md` (confirmada por el responsable; E.3 parcial por decisión expresa). No sustituye a un test.

**Nota T141 (001):** esta ejecución completa (offline x2, frontend y `-m provider`, incluido `test_provider_search.py` de 001/T116) es la evidencia aportable a T141 de 001,
que sigue **pendiente en 001**; 002 no lo marca. T135 tampoco: el retrieval se evaluó una sola vez (T053).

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
| FR-049 | 1 | {'offline': 1} | — |

### SC (14)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| SC-001 | 0 | — | evidencia manual T060 (`t060-guion.md`), con salvedades |
| SC-002 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-003 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-004 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-005 | 13 | {'provider': 13} | {'not_run': 13} |
| SC-006 | 13 | {'provider': 13} | {'not_run': 13} |
| SC-007 | 2 | {'offline': 2} | {'not_run': 2} |
| SC-008 | 5 | {'provider': 5} | {'not_run': 5} |
| SC-009 | 15 | {'offline': 15} | {'not_run': 15} |
| SC-010 | 42 | {'offline': 27, 'provider': 15} | {'not_run': 42} |
| SC-011 | 131 | {'offline': 131} | — |
| SC-012 | 0 | — | — |
| SC-013 | 15 | {'provider': 15} | {'not_run': 15} |
| SC-014 | 0 | — | no acreditado (prueba no realizada por decisión del responsable) |

### SC-012 (subapartado a, informativo) (1)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| SC-012a | 9 | {'offline': 9} | — |

### Escenarios US (39)

| ID | tests passed | por suite | no acreditan |
|---|---|---|---|
| US1-AS1 | 1 | {'offline': 1} | — |
| US1-AS2 | 1 | {'offline': 1} | — |
| US1-AS3 | 1 | {'offline': 1} | — |
| US1-AS4 | 1 | {'offline': 1} | — |
| US1-AS5 | 19 | {'offline': 19} | {'not_run': 19} |
| US1-AS6 | 1 | {'offline': 1} | — |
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
| US5-AS1 | 1 | {'offline': 1} | — |
| US5-AS2 | 7 | {'offline': 7} | — |
| US5-AS3 | 1 | {'offline': 1} | — |
| US5-AS4 | 5 | {'provider': 5} | {'not_run': 5} |
| US5-AS5 | 1 | {'offline': 1} | — |
| US5-AS6 | 1 | {'offline': 1} | — |
| US5-AS7 | 5 | {'provider': 5} | {'not_run': 5} |
| US5-AS8 | 1 | {'offline': 1} | — |
| US6-AS1 | 16 | {'offline': 1, 'provider': 15} | {'not_run': 16} |
| US6-AS2 | 45 | {'offline': 45} | — |
| US6-AS3 | 10 | {'offline': 10} | — |
| US6-AS4 | 0 | — | — |
| US6-AS5 | 0 | — | — |
| US6-AS6 | 15 | {'provider': 15} | {'not_run': 15} |

**Sin test `req` en passed (6):** FR-047, SC-001, SC-012, SC-014, US6-AS4, US6-AS5
