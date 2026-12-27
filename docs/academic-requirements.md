# Requisitos académicos — Proyecto Final LIDR AI Engineering

> **Proyecto:** Asistente inteligente para resolución de incidencias IT  
> **Estado:** documento de referencia para SDD; la matriz ejecutada (§6.1) y las condiciones de finalización (§7) reflejan la evidencia a 2026-12-20.  
> **Fuentes:** enunciado facilitado por LIDR, «Ejercicio final», y decisiones específicas del MVP recogidas en `product-vision.md` y `architecture.md`.  
> **Regla de interpretación:** distinguir lo **obligatorio en el enunciado**, lo **evaluado o tratado en el programa** y lo **decidido para este MVP**. Una decisión del proyecto no debe atribuirse como obligación textual de LIDR.

## 1. Objetivo

Construir y demostrar un sistema de IA funcional aplicado a la gestión de incidencias IT, capaz de combinar un backend FastAPI, un pipeline RAG, agentes con herramientas, evaluación objetiva y un mecanismo de demostración reproducible. El sistema se diseñará de modo que pueda evolucionar hacia un piloto empresarial integrado con ServiceNow, sin exigir dicha integración en la entrega académica.

Las especificaciones y planes generados con GitHub Spec Kit deben referenciar explícitamente los requisitos identificados aquí. Ningún requisito se considerará cumplido por la mera existencia de una clase, un prompt o un diagrama: se necesita una **evidencia ejecutable o verificable**.

## 2. Entregables obligatorios del enunciado

| ID | Entregable obligatorio | Condiciones mínimas y evidencia esperada |
|---|---|---|
| **RA-01** | **README.md** | Problema y dominio; arquitectura y decisiones justificadas; CAG/RAG/agentes/evaluación; ejecución, demostración, limitaciones y próximos pasos. |
| **RA-02** | **Servicio IA en FastAPI** | Endpoints funcionales, ejecución reproducible y pruebas básicas. |
| **RA-03** | **Pipeline RAG** | Ingesta, chunking, embeddings, persistencia y retrieval sobre datos del dominio. Debe alimentar respuestas del sistema con evidencias identificables. |
| **RA-04** | **Capa de agentes** | Al menos **un agente** con **function calling real** y orquestación. El MVP ha elegido **dos** agentes y que **ambos** utilicen function calling real (decisión del proyecto, MVP-06); el enunciado no exige exactamente dos. |
| **RA-05** | **Evals documentadas** | Dataset de prueba, métricas objetivas, ejecución reproducible y **al menos un caso de regresión**. |
| **RA-06** | **Demostración accesible** | El enunciado admite URL pública funcional **o vídeo de 2–3 minutos**. **Este proyecto elige vídeo** del sistema funcionando localmente en Docker Compose. El vídeo no es responsabilidad de este sistema, se hará por medios externos haciendo uso real del sistema. |
| **RA-07** | **Repositorio de entrega** | Repositorio Git accesible; si es privado, acceso para el TA; rama final con formato `finalproject-[iniciales]`. |
| **RA-08** | **Datos reales del dominio** | El enunciado insiste en disponer de datos reales para construir el RAG. Debe documentarse el origen y la autorización de uso. Datos sintéticos pueden complementar las pruebas, pero no sustituir por sí solos esta exigencia. |

**Artefactos recomendados, no obligatorios por separado según la tabla de entregables:** frontend usable (con Streamlit, a sustituir a futuro por otro framework al evolucionar a un sistema productivo). En este MVP **Streamlit sí es una decisión de diseño**.

## 3. Competencias y criterios evaluados por el programa

Estas capacidades aparecen en el recorrido formativo, en el propósito del proyecto y/o en su rúbrica. Se implementarán para mostrar integración coherente, aunque no figuren todas como artefactos independientes de entrega.

| ID | Capacidad | Aplicación y prueba previstas |
|---|---|---|
| **AC-01** | **CAG y contexto** | Construcción explícita del contexto del ticket: descripción, historial relevante, instrucciones, límites y resultados intermedios. **Sin chat conversacional**. Prueba de que cada análisis recibe el contexto correcto y acotado. |
| **AC-02** | **Guardrails** | Esquemas de salida, validaciones de fuentes, tratamiento de evidencia insuficiente, límites de herramientas y manejo de errores. Pruebas de casos inválidos. |
| **AC-03** | **Human-in-the-Loop** | El técnico puede aprobar, modificar o rechazar la asignación propuesta; el backend persiste la decisión con el usuario autenticado. Categoría y prioridad son sugerencias informativas, sin modificación automática. No se modifica ServiceNow durante el MVP. |
| **AC-04** | **Orquestación** | Workflow que coordina los agentes de Triage e Investigador y sus herramientas, con trazas de ejecución. |
| **AC-05** | **Observabilidad y costes** | Logs estructurados, trazas de agentes y tools, latencia, errores, tokens y coste estimado cuando el proveedor facilite datos. |
| **AC-06** | **Criterio técnico y seguridad** | Arquitectura explicada, limitaciones reconocidas, secretos fuera del repositorio y no ejecución autónoma de comandos o modificaciones de tickets. |

El temario presenta CAG → RAG → agentes, guardrails, contexto y memoria, multiagentes, HITL, evals y aspectos de producción como parte del aprendizaje; eso **no obliga a construir un chat**, un sistema multiagente complejo ni una infraestructura de producción corporativa completa.

## 4. Restricciones aprobadas específicamente para el MVP

Estas son **decisiones del proyecto**, no citas literales de la rúbrica.

| ID | Restricción de alcance | Comportamiento exigido |
|---|---|---|
| **MVP-01** | Streamlit y acciones fijas | Interfaz con selección de ticket y botones/acciones predefinidas; **sin chat libre ni memoria de conversaciones entre turnos**. |
| **MVP-02** | Python + FastAPI | Backend separado de UI, agentes y persistencia. |
| **MVP-03** | PostgreSQL + pgvector | **Una sola instancia PostgreSQL**; tablas relacionales y extensión para almacenamiento/búsqueda vectorial. |
| **MVP-04** | Índice vectorial acotado | Generar embeddings **solo** de la **descripción** y del **resumen** de incidencias históricas. No indexar documentación técnica, soluciones ni diagnósticos. |
| **MVP-05** | Recuperación de soluciones | Tras recuperar tickets similares por embedding, consultar **por ID** su diagnóstico, solución y notas autorizadas en tablas relacionales, indicando la procedencia y el estado de validación de cada resolución (importada o confirmada por técnico). |
| **MVP-06** | Dos agentes | Triage (resumen, categorización y asignación propuesta) e Investigador (casos similares y pasos de resolución). **Ambos** utilizan function calling real. |
| **MVP-07** | Orquestador controlado | Workflow de backend con pasos y límites claros; agentes invocan herramientas autorizadas. |
| **MVP-08** | HITL | Aprobación, modificación o rechazo **de la asignación propuesta**, registrada en PostgreSQL; categoría y prioridad son informativas. No se ejecuta la asignación en ServiceNow. |
| **MVP-09** | Datos iniciales | Importación de CSV/JSON y fuentes reales del dominio legalmente utilizables. Conector ServiceNow diferido. |
| **MVP-10** | Ejecución y entrega | Docker Compose operativo que permita grabar el vídeo demostrativo de 2–3 minutos (la grabación es un entregable externo al sistema); no es necesaria una URL pública. |
| **MVP-11** | Sin acciones peligrosas | No generación/ejecución autónoma de código o comandos, ni escrituras a ServiceNow. |
| **MVP-12** | Proveedores LLM | Interfaz de abstracción para proveedor y modelo; no es necesario integrar simultáneamente varios proveedores en el MVP. |
| **MVP-13** | Registro y reutilización de resoluciones técnicas | El técnico humano registra una solución **realmente aplicada** y confirmada; se persiste en PostgreSQL con ticket, autor y fecha. Debe recuperarse por ID para ayudar a resolver incidencias futuras. No se vectoriza la solución ni se actualiza ServiceNow. |
| **MVP-14** | Herramienta de carga de tickets | El repositorio debe incluir un **script CLI reutilizable** para carga inicial y posteriores lotes de tickets, utilizable en Docker Compose, con validación, upsert idempotente, indexación limitada y reporte de resultados. |
| **MVP-15** | Autenticación local | Autenticación sencilla con usuarios de demostración, gestionada y validada por el backend; la identidad autenticada consta como autor de decisiones HITL y resoluciones. Sin SSO corporativo; credenciales fuera del repositorio. |

### Fuera de alcance del MVP

- Chat conversacional con texto libre e historial de conversación.
- Embeddings de manuales, artículos de conocimiento, diagnósticos o soluciones.
- Sincronización de ServiceNow y escritura de cambios de vuelta al ITSM.
- Correlación avanzada de incidencias, alertas, RCA automatizado y post-mortems.
- Ejecución de comandos, modificación de código o intervención autónoma en sistemas productivos.
- Despliegue público, SSO corporativo completo, alta disponibilidad o microservicios.

### Base de conocimiento de resoluciones — criterios de aceptación propios del MVP

Este flujo es una **decisión funcional del proyecto (MVP-13)**, no un entregable independiente impuesto por LIDR. Complementa RAG, agentes y el uso de datos del dominio.

| ID | Criterio observable | Evidencia verificable |
|---|---|---|
| **KB-01** | El técnico humano puede registrar desde Streamlit la solución efectivamente aplicada a una incidencia identificada. | Formulario y petición FastAPI validados. |
| **KB-02** | La resolución queda persistida en PostgreSQL con `ticket_id`, texto de solución, autor, fecha y origen humano; diagnóstico/pasos son opcionales. | Consulta relacional y prueba de persistencia. |
| **KB-03** | Una sugerencia del agente o texto generado por IA **no se publica** como resolución confirmada automáticamente. | Prueba de separación entre propuestas y resoluciones confirmadas. |
| **KB-04** | La incidencia resuelta pasa a ser reutilizable en búsquedas futuras. El índice contiene **solo** descripción y resumen, no solución ni diagnóstico. | Inspección de chunks e indexación; prueba de reindexación solo si faltan o cambian textos permitidos. |
| **KB-05** | Una nueva incidencia puede encontrar el ticket resuelto por RAG y recuperar su resolución confirmada por ID desde PostgreSQL. | Prueba de extremo a extremo y cita de ID de ticket. |
| **KB-06** | El registro es auditable; no actualiza ServiceNow durante el MVP y las correcciones posteriores deben conservar trazabilidad. | Test de autoría/fecha y ausencia de escrituras externas. |

### Importación de tickets — criterios de aceptación propios del MVP

Este flujo es una **decisión del proyecto (MVP-14)** que concreta la ingesta exigida por RA-03; LIDR no obliga a utilizar un nombre de script ni una interfaz CLI específica.

| ID | Criterio observable | Evidencia verificable |
|---|---|---|
| **IMP-01** | Existe un comando/script del repositorio (nombre de referencia: `scripts/import_tickets.py`) ejecutable en el entorno Docker Compose para cargar un lote CSV o JSON sin usar Streamlit. | Ejecución documentada en README, incluyendo modo de prueba (`--dry-run`). |
| **IMP-02** | El mismo mecanismo sirve para **carga inicial** y **nuevos lotes** de tickets, sin procedimientos distintos. | Importar un archivo inicial y otro incremental. |
| **IMP-03** | Cada ticket se identifica por una clave de origen estable; la repetición de una carga realiza **upsert idempotente** y no duplica tickets ni chunks. | Reimportar dos veces el mismo archivo y comprobar recuentos. |
| **IMP-04** | Se validan formato, campos obligatorios y datos sensibles; los registros inválidos generan errores identificables y no corrompen la carga. | Dataset mixto válido/inválido y reporte de fallos. |
| **IMP-05** | Se generan/actualizan embeddings **solo** de `description` y `summary` de tickets históricos elegibles cuando faltan o cambia ese texto. Los tickets nuevos abiertos pueden cargarse en SQL sin indexarse como antecedentes. | Prueba de indexación selectiva y ausencia de embeddings de soluciones. |
| **IMP-06** | La importación conserva resoluciones y decisiones humanas confirmadas previamente; nunca interpreta una sugerencia de IA importada como resolución humana confirmada. | Prueba de actualización que no sobrescribe la KB local. |
| **IMP-07** | El proceso informa de creados, actualizados, omitidos, indexados y errores, dejando trazabilidad de la ejecución. | Salida CLI y registro en `ingestion_jobs` o equivalente. |

**Pendiente de `specify/plan`:** cerrar esquema CSV/JSON, criterio de «ticket histórico elegible», formato del reporte, límites del lote y política de fallos parciales. El importador **no** sincroniza ServiceNow ni ejecuta comandos de reparación.

**Atención:** la validación humana de una solución realmente aplicada es **distinta** del HITL que aprueba o modifica la **asignación propuesta**. Ambas deben quedar separadas y ser comprobables.

## 5. Evaluación oficial y evidencias

| Dimensión de la rúbrica | Peso | Evidencia a preparar |
|---|---:|---|
| Arquitectura | **25 %** | Diagrama; justificación del flujo CAG → RAG → agentes; decisiones documentadas. |
| Funcionalidad | **25 %** | Demostración completa de consulta, análisis, búsqueda y aprobación humana. |
| Calidad de IA | **20 %** | Prompts, guardrails, evals y casos de regresión. |
| Producción | **20 %** | Docker Compose reproducible, vídeo, manejo de errores y costes. |
| Documentación | **10 %** | README entendible, instalación, decisiones, limitaciones y próximos pasos. |

### Evaluaciones mínimas propuestas

- **Clasificación:** conjunto de tickets con categoría esperada y accuracy o macro-F1 según distribución.
- **Asignación:** comparación del equipo sugerido con una referencia humana; registrar errores y casos ambiguos.
- **RAG:** consultas con tickets relevantes conocidos; Recall@K y/o Precision@K, incluyendo que el ticket actual no se recomiende a sí mismo.
- **KB de resoluciones:** comprobar que una solución confirmada nueva queda almacenada y que una incidencia posterior recupera la solución por ID del ticket hallado semánticamente; excluir propuestas de IA y distinguir resoluciones importadas de resoluciones confirmadas por técnicos.
- **Respuestas:** verificar que las referencias citadas existen y que los pasos sugeridos están respaldados por la evidencia recuperada.
- **Agentes/tools:** registrar invocaciones reales, argumentos válidos y comportamiento ante herramientas fallidas.
- **Regresión:** incorporar al menos un caso cuya salida esperada esté fijada y comprobar que no se rompe tras cambios.
- **Operación:** latencia del análisis, errores y consumo/coste aproximado cuando haya datos disponibles.

Las métricas deberán tener una línea base y resultados publicados; **no inventar umbrales de aprobación** sin datos que los justifiquen.

## 6. Matriz de trazabilidad inicial

| ID | Componente de referencia | Prueba/evidencia | Estado inicial |
|---|---|---|---|
| RA-01 | README | Revisión documental | Pendiente |
| RA-02 | API FastAPI | Tests HTTP y demostración | Pendiente |
| RA-03 | IngestionService, EmbeddingService, RetrievalService, pgvector | Ingesta y retrieval real | Pendiente |
| MVP-14 / IMP-01 a IMP-07 | `scripts/import_tickets.py`, IngestionService, ingestion_jobs | Dos lotes, reimportación idempotente, validación e indexación selectiva | Pendiente |
| RA-04 | Orquestador, agente Triage, agente Investigador, tools | Traza de function calling | Pendiente |
| RA-05 | Suite `evals/` | Dataset, métricas y regresión | Pendiente |
| RA-06 | Docker Compose operativo (grabación externa al sistema) | Vídeo 2–3 minutos del sistema real | Pendiente |
| RA-07 | Git | Rama y accesos correctos | Pendiente |
| RA-08 | Dataset | Procedencia/autorización documentadas | Pendiente |
| AC-01 | ContextService | Prueba de contexto acotado | Pendiente |
| AC-02 | ValidationService | Tests de errores y guardrails | Pendiente |
| AC-03 | ApprovalService | Aprobar/modificar/rechazar | Pendiente |
| AC-04 | AgentOrchestrator | Traza de coordinación | Pendiente |
| AC-05 | Audit/observabilidad | Logs, tiempos y coste | Pendiente |
| MVP-13 / KB-01 a KB-06 | ResolutionService, PostgreSQL, Streamlit y RetrievalService | Registro de solución humana y recuperación posterior vía RAG + SQL | Pendiente |
| MVP-15 | Autenticación local en FastAPI | Acceso con usuario de demostración y autoría registrada | Pendiente |

Durante SDD, añadir a esta matriz las referencias concretas de **spec → plan → tasks → tests → evidencia**, sin declarar un requisito «cumplido» antes de ejecutarlo y comprobarlo.

### 6.1 Trazabilidad ejecutada de la feature 002 (T061, 2026-12-19)

Spec → plan → tasks → tests → evidencia, **solo con evidencia ejecutada** (T014, T032, T038, T045, T053, T054, T055, T056, T059, T060 y T062). Rutas relativas a `specs/002-incident-assistant-mvp/`. Índice completo de evidencias: [evidence/README.md](../specs/002-incident-assistant-mvp/evidence/README.md). La cobertura automatizada se detalla en `evidence/final/coverage.md` (96 de 102 FR/SC/US acreditados con ≥ 1 test `passed`). Los datos de las evaluaciones y del recorrido son **sintéticos**: no acreditan RA-08, que se acredita con el dataset real Mendeley (T062).

| ID | Spec (requisitos) | Tasks | Tests / evaluación / evidencia manual | Estado (2026-12-19) |
|---|---|---|---|---|
| RA-01 | FR-003, FR-048; SC-014 | T003, T008, T058, T060 | `README.md` raíz (revisión documental); recorrido en `t060` (`evidence/final/t060-guion.md`); prueba SC-014 **no realizada** (`t060-sc014-checklist.md`, sin ejecutar) | **Parcial**: README completo sin acreditar con una persona externa |
| RA-02 | FR-001, FR-005, FR-008, FR-030, FR-033, FR-041; SC-001 | T010, T028, T035, T042, T057, T060 | Tests HTTP offline y de aceptación (`evidence/final/offline-1/`, `coverage.md`); recorrido A–H en `t060` | **Evidencia ejecutada**; SC-001 con salvedades (paso 9 solo con prueba dirigida; base ya usada por A–G; sin capturas) |
| RA-03 | FR-020–FR-024, FR-026; SC-004, SC-005, SC-008 | T018, T023–T025, T030, T031, T045, T050 | `-m provider` (`evidence/final/provider/`, 39 passed, `gpt-6-luna`, embeddings `text-embedding-3-small`); ciclo KB (`inc4-a/t045-focused.md` y `test_provider_kb_cycle.py`, 5 passed) | **Evidencia ejecutada**: T141 de 001 cerrada por equivalencia con T059 (`evidence/final/provider/`, `test_provider_search.py` passed); RAG sobre datos reales acreditado en T062 (`evidence/ra-08/`: 355 tickets Mendeley indexados y análisis 19–21 con antecedentes reales) |
| RA-04 / MVP-06 | FR-008, FR-013–FR-016, FR-020, FR-021; SC-002 | T018, T019, T021, T024, T030, T057 | Function calling real en `evidence/final/provider/` y `inc2/provider/`; evaluación (`evals-v2/`: function calling 84/86 en la línea base v2) | **Evidencia ejecutada** |
| RA-05 | FR-045–FR-047; SC-012 | T027, T046–T056, T059, T061 | Línea base `evals/` (v1) y `evals-v2/` (v2); revisión humana del juez (T054: acuerdo 70 %, κ 0,2197); comparativa luna/terra (`evals-v2/t056/`, `model-selection.md`); **caso de regresión fijado** T027 (`backend/tests/unit/regression/test_analysis_golden.py`, 9 tests passed en `evidence/final/offline-1/` y `offline-2/`, SC-012a); comparación de regresión T055 ejecutada (`evals-v2/t055/`) | **Evidencia ejecutada con salvedades** (decisión del responsable, 2026-12-20): el caso de regresión que exige RA-05 es T027; SC-012c, criterio más estricto del proyecto (regresión de calidad de IA con proveedores reales), sigue **pendiente** (T055 solo cambió el prompt del juez y su revisión humana no está anotada); sin línea base con datos reales (las evaluaciones son sintéticas; RA-08 se acredita aparte en T062); evaluación de retrieval de 001 (T135) cerrada por equivalencia con T053; FR-047 sin cobertura automatizada |
| RA-06 / MVP-10 | FR-048; SC-001, SC-014 | T003, T008, T058, T060 | Docker Compose operativo (`evidence/final/offline-1/`, `t060-guion.md`); [vídeo de demostración](https://youtu.be/7fYRmwdgc3Y) (3:00, guion `docs/guion-video.md`) | **Evidencia ejecutada**: vídeo entregado; SC-014 no realizada |
| RA-07 | — | — | — | **No evaluado en esta feature** (ramas y accesos del repositorio) |
| RA-08 / MVP-09 | FR-027, FR-047 | T062 | Dataset real Mendeley *Help Desk Tickets* (DOI 10.17632/btm76zndnt.3, CC BY 4.0; procedencia en `docs/ingestion-pipeline.md` §6.1 y atribución en `README.md` §10); ingesta con la CLI de 001 e indexación (`evidence/ra-08/import/`, `db-state.txt`: 355 tickets, 355 chunks con embeddings); análisis 19–21 con proveedores reales y código actual (`evidence/ra-08/analyses.txt`: 3 `completed`, 17 antecedentes, todos reales; function calling en ambos agentes) | **Evidencia ejecutada con salvedades**: resoluciones de Mendeley sintéticas `synthetic_unreviewed` (el asistente no propone pasos con ellas); solo el 0,5 % del dataset tiene texto (355 de 66.691), todos cerrados, en inglés y enmascarados; catálogo mezclado con el sintético; las evaluaciones T053–T056 siguen siendo sintéticas y no son una línea base con datos reales (FR-047); sin ciclo KB con datos reales (paso 4 de T062 descartado por el responsable) |
| AC-01 | FR-011 | T020, T026, T031 | `coverage.md` (tests `passed`), `evidence/final/provider/` | **Evidencia ejecutada** |
| AC-02 | FR-009, FR-010, FR-015, FR-017, FR-022, FR-024, FR-028, FR-043; SC-003, SC-005, SC-006, SC-011 | T025, T030, T031, T057 | Guardrails y evidencia insuficiente: `coverage.md`, `evidence/final/provider/` | **Evidencia ejecutada** |
| AC-03 / MVP-08 | FR-019, FR-030–FR-032; SC-007 | T033–T037 | Tests (`coverage.md`); recorrido D en `t060` (aprobar, modificar y rechazar con autor y hora; tickets sin cambios) | **Evidencia ejecutada** |
| AC-04 / MVP-07 | FR-008–FR-010, FR-012 | T015, T017, T021, T026, T028, T030 | `coverage.md`, trazas de ejecución (`t060-guion.md`, escenario B) | **Evidencia ejecutada** |
| AC-05 | FR-029, FR-042, FR-043; SC-013 | T015, T021, T026, T028, T030 | `coverage.md`; trazas y latencias de `t060` | **Evidencia ejecutada** (trazabilidad de jobs de 001 parcial: el bloque G restante queda fuera de alcance, D-C1) |
| AC-06 / MVP-11 | FR-015, FR-025, FR-027, FR-049; SC-006, SC-010 | T019, T020, T025, T026, T030, T057 | `coverage.md`; guardas de alcance (`evidence/final/t057/`) | **Evidencia ejecutada** |
| MVP-01 / MVP-02 | FR-038–FR-041 | T012, T013, T029, T036, T043, T057, T060 | Tests de frontend (`evidence/final/frontend/`, 159 passed); guardas de alcance; recorrido en `t060` | **Evidencia ejecutada** |
| MVP-04 | FR-019, FR-026; SC-008 | T030, T040, T044, T045 | `test_provider_kb_cycle.py` en la suite de proveedor | **Evidencia ejecutada** en el flujo de análisis; T141 de 001 cerrada por equivalencia con T059 |
| MVP-05 | FR-006, FR-020, FR-023 | T009, T010, T011, T013, T018, T023–T025, T028, T030, T031, T050 | `coverage.md` | **Evidencia ejecutada** |
| MVP-12 | FR-044 | T016 | `coverage.md` | **Evidencia ejecutada** |
| MVP-13 / KB-01–KB-06 | FR-033–FR-037; SC-008, SC-009 | T023, T039–T045 | Tests offline y de proveedor; registro y corrección de resolución en `t060` (escenario E); la cita de la resolución confirmada en un ticket posterior solo se observó con una prueba dirigida (`t060-guion.md`, observaciones #6 y #7) | **Evidencia ejecutada con salvedades** |
| MVP-15 | FR-001–FR-004 | T004–T008, T010–T012 | Tests; identificación, desactivación y reactivación en `t060` (escenarios A y G) | **Evidencia ejecutada** |
| MVP-14 / IMP-01–IMP-07 | (feature 001) | (001) | Reimportación idempotente sobre `t060` (escenario F: 0 creados, 0 actualizados, resoluciones y decisiones intactas) | Evidencia puntual de 002; T135 y T141 cerradas por equivalencia (T053, T059); feature 001 cerrada documentando (D-C1, 2026-12-20) con la US6 restante, T133, T140 y T142 fuera de alcance |

**Pendientes y límites que se mantienen** (no se declara la feature completamente cerrada): SC-012c (regresión de calidad, T055), SC-014 (prueba con una persona que solo dispone del README, no realizada por decisión del responsable), las salvedades de RA-08 (T062), la parte de 001 fuera de alcance (D-C1) y FV-09 parcial. Observaciones abiertas del recorrido: contadores de los filtros Estado y Análisis (#1), recuperación con duplicados sintéticos y `top_k` 5 (#6) y análisis con 0 pasos y 0 causas (#7).

## 7. Condiciones de finalización

- [x] Backend FastAPI y Streamlit funcionales en Docker Compose. — suite offline ×2 y frontend en T059 (`evidence/final/`); recorrido A–H en T060.
- [x] Dataset real del dominio con procedencia documentada y datos usados de manera autorizada. — con salvedades: Mendeley *Help Desk Tickets*, CC BY 4.0 (T062, `evidence/ra-08/`).
- [x] Script CLI de importación reproducible en Docker: carga inicial y nuevos lotes, CSV/JSON, validación, upsert idempotente, reporte y `--dry-run`. — `scripts/import_tickets.py` (feature 001, US1/US2); dry-run e importación real de Mendeley (`evidence/ra-08/import/`); reimportación idempotente en T060-F.
- [x] Ingesta, segmentación lógica, embeddings, almacenamiento y retrieval verificables en pgvector. — `-m provider` de T059 (incluido `test_provider_search.py` de 001); índice Mendeley en `evidence/ra-08/db-state.txt`.
- [x] Soluciones históricas recuperadas por ID desde PostgreSQL y citadas por ticket, con procedencia y estado de validación visibles. — MVP-05 en §6.1 (`coverage.md`).
- [x] Técnico puede registrar una resolución real con autor y fecha; un caso posterior la recupera por RAG (descripción/resumen) + SQL por ID, sin vectorizar la solución. — con salvedades: T045 (5 tests de proveedor passed) y escenario E de T060; la cita en el recorrido solo se observó con una prueba dirigida.
- [x] Dos agentes disponibles; ambos efectúan function calling real y existe coordinación demostrable. — RA-04 / MVP-06 en §6.1.
- [x] Contexto CAG construido sin chat conversacional. — AC-01 y guardas de T057.
- [x] Flujo HITL registra aprobación, modificación o rechazo humano de la asignación, con usuario autenticado. — AC-03 / MVP-08 (T033–T037; T060-D).
- [x] Guardrails probados y fallos manejados. — AC-02 en §6.1.
- [x] Evals documentadas con dataset, métricas y una regresión mínima. — con salvedades: T053–T056 y regresión fijada T027; SC-012c pendiente; datos sintéticos.
- [x] README completo, arquitectura actualizada y limitaciones explícitas. — T058 y actualizaciones de T062; sin validación con una persona externa (SC-014).
- [x] Vídeo de 2–3 minutos mostrando el sistema local funcionando con Docker. — [https://youtu.be/7fYRmwdgc3Y](https://youtu.be/7fYRmwdgc3Y) (3:00; guion `docs/guion-video.md`).
- [ ] Repositorio accesible y rama final nombrada según las instrucciones de LIDR.

Marcadas el 2026-12-20 a partir de la evidencia de §6.1; el vídeo, el 2026-12-27. La que queda sin marcar (rama final) es un entregable externo pendiente.

## 8. Entrega y asuntos administrativos

**Fecha confirmada por LIDR:** entrega el **miércoles 20 de enero de 2027**; feedback y aprobación el miércoles 3 de febrero de 2027. Un comunicado posterior indica que entregar unos días más tarde no es problema si se avisa. **Canal de entrega pendiente de confirmar:** el enunciado indica enviar la URL de la rama directamente a Lía (canal por confirmar) y, en sus recordatorios, directamente al TA. Etiqueta de *release* recomendada: `v1.0-final-[iniciales]`.

Se exige la entrega de la **URL de la rama del repositorio**, incluso cuando la evidencia de funcionamiento escogida sea un vídeo en lugar de una URL pública de la aplicación.

## 9. Reglas de uso con Spec Kit

1. `product-vision.md` define el problema y las funcionalidades; `architecture.md`, las decisiones técnicas; **este documento**, las obligaciones y evidencias académicas.
2. La **Constitution** debe preservar requisitos y restricciones que no pueden perderse.
3. Cada `spec.md` debe incluir criterios de aceptación vinculados a IDs de este documento.
4. Cada `plan.md` debe respetar la arquitectura aprobada y justificar cambios propuestos antes de codificarlos.
5. Cada `tasks.md` debe incluir tareas de pruebas/evaluaciones vinculadas a requisitos.
6. Revisar consistencia con `/speckit-analyze`, contrastando además de forma explícita estos documentos. El análisis automático no garantiza por sí solo el cumplimiento académico.
7. Solo cerrar requisitos cuando exista ejecución, tests y evidencia real; mantener README y diagrama sincronizados con el código.
