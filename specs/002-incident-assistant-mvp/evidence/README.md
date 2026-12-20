# Índice de evidencias — 002 Asistente de incidencias IT (MVP)

Actualizado el 2026-12-19 (T061) y el 2026-12-20 (T062). Las rutas son relativas a `specs/002-incident-assistant-mvp/evidence/`. Ningún requisito se da por cumplido por existir un fichero aquí: ver la matriz ejecutada en
[`docs/academic-requirements.md` §6.1](../../../docs/academic-requirements.md) y la cobertura en [`final/coverage.md`](./final/coverage.md). Todos los datos de evaluación y de recorrido son **sintéticos** y no acreditan RA-08; RA-08 se acredita con el dataset real Mendeley en [`ra-08/`](./ra-08/README.md) (T062).

## 1. Evidencias offline (sin proveedores, PostgreSQL real)

| Carpeta | Tarea | Contenido |
|---|---|---|
| `inc1/` (`offline/`, `frontend/`, `acceptance-us1/`, `scope-guards/`, `manual-acceptance.md`, `resumen.md`) | T014 | Checkpoint del incremento 1 |
| `inc1-a/`, `inc1-b/` | I1 | Evidencias intermedias del incremento 1 |
| `inc2/`, `inc2-a/`…`inc2-d1/` (`offline/`, `frontend/`, `summary.md`, `manual-acceptance.md`) | T032 | Checkpoint del incremento 2 (suite offline ×2, regresión dorada) |
| `inc3/` (`offline/`, `frontend/`, `lint/`, `manual-acceptance.md`) | T038 | Checkpoint del incremento 3 |
| `inc4-a/` (`offline/`, `frontend/`, `lint/`, `manual-acceptance.md`), `inc4-b/` | I4-A, I4-B | Resoluciones confirmadas, CLI y evaluaciones (sin proveedores) |
| `final/offline-1/`, `final/offline-2/`, `final/compare-offline.txt` | T059 | Suite offline completa ×2: 2245 passed en ambas, resultados funcionales idénticos |

## 2. Evidencias de frontend

| Carpeta | Contenido |
|---|---|
| `final/frontend/` | T059: 159 passed |
| `inc1/frontend/`, `inc2/frontend/`, `inc3/frontend/`, `inc4-a/frontend/` | Checkpoints por incremento |

## 3. Evidencias con proveedores reales (consumen API; opt-in)

| Carpeta | Contenido |
|---|---|
| `final/provider/` | T059: `-m provider` completo, 39 passed, `gpt-6-luna` y `text-embedding-3-small@1536`, ≈ 0,009 USD (`provider-consumption.json`) |
| `inc2/provider/` | Checkpoint del incremento 2: 34 passed (T030, T031) |
| `inc4-a/t045-focused.md` | T045: ejecución focalizada (desarrollo); la evidencia formal de T045 es `final/provider/` (5 tests de `test_provider_kb_cycle.py`, todos passed) |

## 4. Evaluaciones de IA

| Carpeta | Tarea | Contenido |
|---|---|---|
| `evals/` | T053 | Línea base `synthetic-v1` (retrieval y asistente; `README.md`, `estimate.md`) |
| `evals-v2/` | T053 (v2), T054, T056 | Línea base `synthetic-v2`, revisión humana del juez y comparación de configuración; selección de modelo en `evals-v2/model-selection.md` (`gpt-6-luna` en ambos agentes) |
| `evals-v2/t055/` | T055 | Regresión con juez con procedencia: fundamentación 78/84 (0,93) frente a 59/92 (0,64); **SC-012c no declarado cumplido** (cambio de prompt del juez, revisión humana sin anotar) |
| `evals-v2/t056/` | T056 | Comparativa luna frente a terra (`comparison_kind = configuration`; no es regresión) |

## 5. Evidencias manuales y documentales

| Fichero | Tarea | Contenido |
|---|---|---|
| `final/t060-guion.md` | T060 | Guion y resultados del recorrido A–H y 1–9 en `t060`; tabla de duraciones (SC-001); observaciones #1–#7 |
| `final/t060-coste-y-arranque.md` | T060 | Aviso de ejecución, coste estimado y comandos de arranque |
| `final/demo-cases.md` | T060 | Selección de casos sintéticos y carga del entorno `t060` |
| `final/t060-sc014-checklist.md` | T060 | Checklist de SC-014, **sin ejecutar** |
| `final/README.md`, `final/coverage.md`, `final/coverage-table.md` | T059 | Informe de la suite completa y cobertura (96 de 102 acreditados) |
| `final/t057/` | T057 | Guardas de alcance |
| `../../../README.md`, `../../../docs/architecture.md` | T058 | Documentación autorizada (D-14) |
| `ra-08/` | T062 | Dataset real Mendeley: procedencia y licencia, informes de importación, estado del índice (`db-state.txt`) y análisis 19–21 con proveedores reales (`analyses.txt`) |

## 6. Estado de SC y pendientes

| Elemento | Estado |
|---|---|
| SC-001 | Acreditado con salvedades (T060): 10 análisis `completed`, 6,11–14,55 s, mediana 10,73 s; paso 9 solo con prueba dirigida; sin capturas |
| SC-014 | **No acreditado**: no realizada por decisión del responsable |
| SC-012c / US6-AS5 | **Pendiente** |
| FR-047, US6-AS4, SC-012 | Sin test automatizado (evaluación o documental) según `final/coverage.md` |
| RA-08 | **Acreditado con salvedades** (T062, [`ra-08/`](./ra-08/README.md)) |
| T135 y T141 de 001 | Cerradas por equivalencia (D-C1, 2026-12-20): T053 y T059 |
