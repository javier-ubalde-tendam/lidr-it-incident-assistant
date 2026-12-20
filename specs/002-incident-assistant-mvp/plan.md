# Implementation Plan: Asistente de incidencias IT — MVP extremo a extremo

**Branch**: `002-incident-assistant-mvp` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-incident-assistant-mvp/spec.md` (con las aclaraciones
de 2026-12-02 y los ajustes de coherencia aplicados en esta fase, ver § Ajustes documentales).

**Estado**: arquitectura general **aprobada** tras revisión externa; decisiones D-01…D-15
**aprobadas** el 2026-12-02 con matices (§ Registro de decisiones aprobadas) y correcciones
incorporadas (§ Enmienda tras la revisión externa).

**Documentos revisados**: `.specify/memory/constitution.md` v1.1.0, `docs/product-vision.md`,
`docs/architecture.md`, `docs/academic-requirements.md`, `specs/001-ticket-import-indexing/plan.md`,
`specs/001-ticket-import-indexing/data-model.md` y, selectivamente, el código de 001
(`retrieval`, `resolutions`, `embeddings`, `ingestion.service`, `protection`, `config`,
`bootstrap`, `api/app.py`, `logging_setup`, tests de superficie y migraciones). Ningún documento de
referencia ni artefacto de 001 se ha modificado.

**Artefactos**: [research.md](./research.md) · [data-model.md](./data-model.md) ·
[contracts/](./contracts/) ([api-rest](./contracts/api-rest.md),
[agents-and-tools](./contracts/agents-and-tools.md),
[configuration](./contracts/configuration.md), [cli-admin](./contracts/cli-admin.md),
[evaluation](./contracts/evaluation.md)) · [quickstart.md](./quickstart.md)

## Summary

MVP demostrable de extremo a extremo sobre la base de 001: un usuario de demostración se identifica
en **Streamlit**, consulta incidencias vía **FastAPI** (servicios deterministas, sin LLM), solicita
**Analizar incidencia** (workflow determinista Triage → Investigador con **function calling real**
sobre la **Responses API de OpenAI** con `gpt-6-luna` configurable por agente, **CAG por ejecución**
y **RAG** reutilizando `RetrievalService`/`ResolutionService`), **decide** la asignación propuesta
(HITL) y **registra** la resolución realmente aplicada, que reindexa selectivamente el ticket para
futuras búsquedas.

Enfoque técnico: monolito modular (paquete `incident_assistant` ampliado + proyecto `frontend/`);
`LLMProvider` análogo a `EmbeddingProvider`; un `AgentRunner` compartido con límites, validación y
trazas; herramientas tipadas de solo lectura con protección de datos de 001 en todo lo enviado al
proveedor; validación determinista de catálogo, citas (con versión de resolución), suficiencia de
evidencia en 5 situaciones y comandos; ejecución síncrona acotada sin colas; 7 tablas nuevas y dos
ampliadas; autenticación local con `scrypt` y sesiones opacas en PostgreSQL; evaluación con
proveedores reales y regresión de calidad frente a una línea base publicada sin umbrales.

## Technical Context

**Language/Version**: Python 3.14 + uv (backend y frontend), igual que 001 (001/P-11)

**Primary Dependencies**: backend sin nuevas dependencias de ejecución — FastAPI 0.165, SQLAlchemy
2.1, Alembic 1.20, Pydantic 2.14, pydantic-settings, `openai` 3.61 (Responses API para LLM;
embeddings de 001), pgvector; `httpx` explícito en dev (TestClient). Frontend: `streamlit`, `httpx`.
Detalle y justificación: research R-02, R-22

**Storage**: PostgreSQL 18 + pgvector 0.8.7 (instancia única de 001); migraciones `0002`–`0005`
([data-model.md](./data-model.md))

**Testing**: pytest por niveles (unit —incluida la regresión funcional dorada en
`tests/unit/regression`—, integration, acceptance, provider) + arnés de evaluación `backend/evals/`
con proveedores reales; Streamlit `AppTest` en unit del frontend — R-19, R-20

**Target Platform**: Docker Compose (db, migrate, api, ui, test) en Docker Desktop/WSL2 sobre
Windows 11; servicios publicados solo en `127.0.0.1`

**Project Type**: aplicación web — backend FastAPI (API + servicios + agentes + CLIs) y frontend
Streamlit

**Performance Goals**: sin SLA; latencia por etapa y análisis, tokens y coste se registran como
**línea base** (SC-001, Principio I)

**Constraints**: análisis síncrono con plazo global 120 s y límites por etapa (R-23) aplicados a
llamadas LLM, herramientas, consultas SQL y embeddings, sin reintentos opacos (R-05); sin
transacciones abiertas durante llamadas a proveedores; escrituras condicionadas al
`execution_token`; 0 textos libres en logs/trazas; todo texto a proveedores protegido con
`DataProtector`; sin escrituras externas; sin colas ni infraestructura nueva

**Scale/Scope**: MVP académico (miles de tickets, 1–5 usuarios de demostración, análisis
secuenciales); 15 rutas REST, 2 agentes, 5 herramientas, 7 tablas nuevas, 2 CLIs nuevas, 1 UI

Todas las incógnitas están resueltas en [research.md](./research.md); no hay `NEEDS CLARIFICATION`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

### Evaluación inicial (antes de Fase 0)

| Principio | Gate | Resultado |
|---|---|---|
| I. Cumplimiento académico verificable | FR/SC con IDs RA/AC/MVP/KB; evidencia por tests/evals reales; sin umbrales | ✅ PASS |
| II. Arquitectura y tecnologías aprobadas | Python, FastAPI, Streamlit, PostgreSQL+pgvector, Compose; sin nuevas tecnologías estructurales | ✅ PASS |
| III. Separación de responsabilidades | Deterministas directos desde FastAPI; IA por API → orquestador → agentes → tools → servicios; Streamlit solo vía API | ✅ PASS |
| IV. IA real y demostrable | Function calling real en ambos agentes; RAG sobre pgvector; HITL; mocks solo en unit | ✅ PASS |
| V. Seguridad, modularidad, ServiceNow | Protección de 001 para todo envío; contenido no confiable; sin escrituras externas; original ≠ derivado | ✅ PASS |
| VI. SDD y pruebas | Spec aprobada; plan con pruebas por criterio; regresión fijada; Compose | ✅ PASS |
| VII. Trazabilidad | IDs hasta pruebas y trazas de ejecución | ✅ PASS (actualización documental autorizada, D-14) |
| VIII. Alcance estricto | Sin chat, memoria, indexación de resúmenes IA ni resoluciones; CAG por ejecución | ✅ PASS |
| IX. KB e importación | Resoluciones confirmadas solo por humanos, por ID, sin vectorizar; flujos HITL y KB separados | ✅ PASS |
| X. Control de decisiones | Decisiones con impacto aprobadas explícitamente (D-01…D-15) | ✅ PASS |

### Re-evaluación tras el diseño (Fase 1)

| Principio | Evidencia en el diseño | Resultado |
|---|---|---|
| I | Arnés de evaluación con línea base y comparación sin umbrales ([evaluation.md](./contracts/evaluation.md)); datos sintéticos marcados como evidencia técnica, no RA-08; T135/T141 siguen pendientes | ✅ PASS |
| II | Backend sin dependencias nuevas de ejecución; frontend `streamlit` + `httpx` (aprobado); sin Redis, colas, brokers, frameworks de agentes ni observabilidad externa (R-02, R-18, R-22) | ✅ PASS |
| III | Capas y sentido de dependencias en [agents-and-tools.md](./contracts/agents-and-tools.md); guarda de importaciones y rutas (R-21); importación no es tool; `ResolutionService` no importa agentes | ✅ PASS |
| IV | `tool_choice=required` en la 1.ª iteración y selección real por el modelo, sin llamadas artificiales (R-03); herramientas sobre servicios reales con alcance por `EvidenceRegistry` (R-04); suficiencia solo con llamadas realmente ejecutadas (R-08); integración IA y evals solo con proveedores reales (R-19) | ✅ PASS |
| V | `anonymize_for_external` en contexto y resultados de herramientas; `store=false` sin equipararlo a ZDR (R-11); sin fuga de etiquetas (R-04, R-06); delimitación de datos no confiables y guardrails (R-10); `scrypt` N=2¹⁷ + sesiones revocables (R-13); trazas con nombres autorizados y códigos fijos (R-18); `analyses` separado de `tickets` | ✅ PASS |
| VI | Prueba o eval por escenario de aceptación (§ Trazabilidad); regresión funcional dorada como test unitario; comprobación de *label leakage*; suite reproducible en Compose | ✅ PASS |
| VII | Trazas por análisis (`agent_runs`, `tool_calls`, `analysis_sources`, modelo solicitado/devuelto, razonamiento, coste); marcador `req` de 001 reutilizado; actualización de `docs/architecture.md`, matriz §6 y README autorizada durante implement sin declarar cumplimiento sin evidencia (D-14) | ✅ PASS |
| VIII | Sin endpoints de chat/búsqueda libre; resumen IA solo en `analyses.triage_result`; `CHECK unit_type` de 001 intacto | ✅ PASS |
| IX | FK de autoría, una confirmada por ticket, versiones auditables y consultables (también históricas citadas); formulario vacío y separación verificada por test | ✅ PASS |
| X | Ningún documento de referencia, constitución ni artefacto de 001 modificado; las 15 decisiones aprobadas y registradas con sus matices | ✅ PASS |

**Tensiones resueltas por decisión aprobada** (ninguna bloquea el plan):

1. **Principio VII**: la sincronización de `docs/architecture.md` (endpoints, `analysis_sources`,
   `user_sessions`, llamadas LLM en `agent_runs`), la matriz de `docs/academic-requirements.md` §6 y
   el README se realizará durante implement, con evidencias y sin declarar requisitos cumplidos sin
   ellas (D-14).
2. **Política de simulaciones**: los mocks se limitan a tests unitarios nuevos de 002 (incluida la
   regresión dorada); los tests de integración **existentes** de 001 con proveedor de embeddings
   determinista se mantienen como excepción histórica documentada, sin usarse como evidencia de IA
   real (D-10).
3. **Test de superficie de la API de 001** (`tests/unit/test_api_surface.py`): se sustituye solo la
   aserción de rutas por la lista blanca exacta de método + ruta, que evoluciona por incremento; se
   conserva el test de servicios separados y las guardas de seguridad (D-11).
4. **FK `confirmed_by_user_id → users`**: los *helpers* de prueba de 001 se adaptan para crear
   usuarios reales, preservando las aserciones originales (D-15).

## Project Structure

### Documentation (this feature)

```text
specs/002-incident-assistant-mvp/
├── spec.md                  # Especificación (ajustes de coherencia aplicados en Plan)
├── plan.md                  # Este fichero
├── research.md              # Fase 0: decisiones R-01…R-23
├── data-model.md            # Fase 1: tablas nuevas y ampliaciones
├── quickstart.md            # Fase 1: guía de validación extremo a extremo
├── contracts/
│   ├── api-rest.md          # Endpoints, esquemas, errores y lista blanca de rutas
│   ├── agents-and-tools.md  # LLMProvider, AgentRunner, herramientas, salidas, servicios
│   ├── configuration.md     # Variables nuevas (LLM, límites, auth, UI)
│   ├── cli-admin.md         # manage_users y sync_index
│   └── evaluation.md        # Dataset, ejecución, registro y comparación de evals
├── checklists/requirements.md
├── evidence/                # Evidencias seleccionadas tras implementar
└── tasks.md                 # Fase 2 (/speckit-tasks — NO creado aquí)
```

### Source Code (repository root)

```text
docker-compose.yml                         # + servicio ui, puertos 127.0.0.1, healthcheck api, OPENAI_API_KEY en test
.env.example                               # + variables de contracts/configuration.md (sin secretos)
README.md                                  # recorrido, arquitectura, CAG/RAG/agentes/evals, limitaciones (RA-01)
backend/
├── pyproject.toml                         # httpx en dev; versión 0.2.0
├── migrations/versions/                   # 0002_users_sessions … 0005_confirmed_resolutions
├── scripts/
│   ├── manage_users.py                    # wrapper → incident_assistant.cli.manage_users:main
│   └── sync_index.py                      # wrapper → incident_assistant.cli.sync_index:main
├── src/incident_assistant/
│   ├── config.py                          # + Settings de LLM, límites, auth
│   ├── bootstrap.py                       # + composición de servicios, orquestador y proveedor LLM
│   ├── logging_setup.py                   # + campos permitidos (analysis_id, agent, tool, route…)
│   ├── db/models/                         # + users.py, analyses.py, approvals.py; resolutions.py ampliado
│   ├── auth/                              # AuthService, hashing scrypt, repositorio de sesiones
│   ├── tickets/                           # TicketQueryService, CatalogService
│   ├── approvals/                         # ApprovalService
│   ├── resolutions/                       # ResolutionService: + register_confirmed / correct_confirmed
│   ├── llm/                               # LLMProvider, OpenAIResponsesProvider, factory, pricing
│   ├── tools/                             # contratos Pydantic, implementaciones, ToolExecutor
│   ├── agents/                            # AgentRunner, AgentSpec, triage, investigator, prompts/*.md
│   ├── orchestration/                     # AnalysisOrchestrator, ContextService, EvidenceRegistry,
│   │                                      # ValidationService, AnalysisRepository, AuditRepository
│   ├── api/                               # app.py, deps (auth), errors, routers/{auth,catalog,tickets,
│   │                                      # analyses,decisions,resolutions}, schemas/
│   └── cli/                               # + manage_users.py, sync_index.py
├── evals/
│   ├── datasets/synthetic-v1/             # DATASET.md, corpus.json, queries.json, scenarios.json, cases.jsonl
│   ├── common/                            # BD aislada por escenario, import, preflight, registro de ejecución
│   ├── retrieval/                         # Recall@K, Precision@K, MRR (compartido con T135 de 001)
│   └── assistant/                         # run.py, metrics.py, judge.py, human_review.py, compare.py
└── tests/
    ├── support/                           # + fake_llm_provider.py, builders de usuarios/análisis
    ├── unit/                              # llm, tools, agents, orchestration, validation, auth, api schemas
    │   └── regression/                    # golden del análisis validado (LLM simulado, sin red ni BD)
    ├── integration/                       # auth, tickets, catalog, HITL, resoluciones, API, guardas
    ├── acceptance/                        # un test por escenario determinista de US1, US4, US5
    └── provider/                          # análisis real (US2, US3, US5-AS7, SC-005/006/008)
frontend/                                  # Python 3.14 (compatibilidad verificada al inicio del inc. 1)
├── Dockerfile
├── pyproject.toml · uv.lock               # streamlit, httpx (+ pytest, ruff, mypy)
├── src/incident_ui/
│   ├── app.py                             # entrada; login y navegación
│   ├── api_client.py                      # único acceso a datos (FastAPI)
│   ├── state.py                           # session_state: token, selección, resultados de acciones
│   └── views/                             # login, tickets, detail, analysis, decision, resolution, trace
└── tests/                                 # AppTest con cliente API simulado (unit)
```

**Structure Decision**: monorepo con `backend/` (ampliado por módulos de responsabilidad alineados con
`docs/architecture.md` §4) y `frontend/` independiente (dependencias propias, sin importar el backend).
Agrupaciones respecto a §4: `AuditService` se implementa como `AuditRepository` dentro de
`orchestration/` (solo lo usan orquestador y `ToolExecutor`); `TicketService` se divide en
`TicketQueryService` y `CatalogService`. Sin microservicios.

## Arquitectura técnica

```mermaid
flowchart TB
    UI["Streamlit (frontend/)"] -->|HTTP + Bearer| API["FastAPI /api/v1"]
    API --> AUTH["AuthService"]
    API --> TQS["TicketQueryService / CatalogService"]
    API --> APR["ApprovalService"]
    API --> RES["ResolutionService (001 + registro)"]
    API -->|Analizar| ORQ["AnalysisOrchestrator"]
    ORQ --> CTX["ContextService (CAG)"]
    ORQ --> RUN["AgentRunner"]
    RUN --> TRI["AgentSpec Triage"]
    RUN --> INV["AgentSpec Investigador"]
    RUN <--> LLM["LLMProvider → OpenAI Responses (modelo por agente; inicial gpt-6-luna)"]
    RUN --> EXE["ToolExecutor (autoriza · acota alcance · valida · protege · traza)"]
    EXE --> TQS
    EXE --> RET["RetrievalService (001, instancia de agentes)"]
    EXE --> RES
    RET --> EMBP["EmbeddingProvider de agentes (001, sin reintentos, timeout acotado)"]
    ORQ --> VAL["ValidationService"]
    ORQ --> AUD["AnalysisRepository / AuditRepository"]
    RES -->|tras commit| EMB["EmbeddingService (001)"]
    AUTH & TQS & APR & RES & AUD & RET & EMB --> DB[("PostgreSQL + pgvector")]
    CLI["CLIs: import_tickets (001) · manage_users · sync_index"] --> DB
```

### Flujo de análisis (resumen)

1. `POST /tickets/{id}/analyze` → `current_user` → `recover_interrupted(ticket)` y alta `running`
   (índice único parcial ⇒ 409 si ya hay uno) con `requested_at`, `execution_token`,
   `ticket_fingerprint`, `history_fingerprint` y `config_snapshot` por agente.
2. **Triage**: `ContextService` (ticket protegido **sin** etiquetas actuales + catálogo) →
   `AgentRunner` (1.ª iteración `tool_choice=required`; herramientas `get_ticket` —sin etiquetas del
   ticket analizado—, `get_ticket_history`, `get_catalog`, `search_similar_tickets`) →
   `ValidationService` (catálogo, antecedentes entregados) → persistencia del resultado validado.
3. **Investigador** (también si el Triage falló; `skipped` sin texto útil): contexto con el triage
   validado → herramientas `get_ticket`, `get_ticket_history`, `search_similar_tickets` (caché por
   análisis, entregada al agente), `get_ticket_resolutions` (solo antecedentes entregados) →
   precondiciones P1–P4, citas sobre contenido entregado, situación de evidencia (5 casos) y
   comandos → persistencia de resultado y `analysis_sources`; si faltan llamadas necesarias tras la
   reparación ⇒ `incomplete_evidence` sin situación.
4. Estado global, totales de tokens y coste; respuesta `201` con `AnalysisDetail`. Cada escritura
   exige `execution_token` y `status = 'running'`.

Detalle de decisiones: R-03 a R-11, R-23.

## Reutilización de la feature 001

| Componente de 001 | Uso en 002 | Cambio |
|---|---|---|
| `RetrievalService.search` | Herramienta `search_similar_tickets` (instancia dedicada con el proveedor de embeddings de agentes) | Ninguno. Verificado: `top_k ≤ SEARCH_MAX_TOP_K` (la herramienta pide `top_k + 1` en búsquedas por texto; configuración garantiza el límite) y exclusión del ticket solo en búsquedas por `ticket_id` |
| `ResolutionService.get_ticket_resolutions` / `get_resolution_history` | Herramienta `get_ticket_resolutions`; detalle de ticket | Contratos sin cambios; se **añaden** `get_resolution_version`, `get_confirmed`, `register_confirmed`, `correct_confirmed` |
| `ResolutionView` / `ResolutionVersionView` | Herramientas, API, fuentes citadas | Ampliación compatible: campos finales con defecto (`version_id`, `steps_text`, `references_text`, `created_by_user_id`, `change_reason`) |
| `DataProtector` (`mask_secrets`, `anonymize_for_external`) | Contexto, resultados de herramientas, decisiones y resoluciones | Ninguno |
| `EmbeddingService.sync_tickets(ids, *, job_id)` / `sync_pending(*, job_id, limit)` | Indexación tras registrar (`job_id=None`); CLI `sync_index` | Ninguno (contratos verificados) |
| `build_embedding_provider` / `OpenAIEmbeddingProvider` | Proveedor de agentes con `max_retries=0` y timeout propio | Ninguno: nueva función de composición; el proveedor de importación conserva timeout y reintentos |
| `tickets.source_fingerprint` | Versión de campos de origen analizada | Ninguno: semántica preservada (sin historial); historial con `analyses.history_fingerprint` |
| `EligibilityPolicy` + `TicketRepository.refresh_eligibility` | Elegibilidad en la transacción del registro | Refactor mínimo: aceptar sesión externa |
| `TicketLookup` | Resolución de IDs en servicios y herramientas | Ninguno |
| Modelos ORM y migración 0001 | Base de las FK de 002 | FK y columnas nuevas vía migraciones 0002/0005 |
| `Settings`, `bootstrap.build_dependencies`, `LazyEmbeddingProvider` | Configuración y composición; patrón para `LLMProvider` perezoso | Ampliados |
| `logging_setup` (lista blanca, `Sensitive`, `unexpected_error_fields`) | Logs de API, agentes y herramientas | Lista blanca ampliada |
| Guarda de conjunto de escritura (P-07), marcador `req`, `database_factory` | Preservación tras reimportar; trazabilidad; BD temporales | Ninguno |
| `OpenAIEmbeddingProvider` (traducción de errores sin causa) | Patrón de `OpenAIResponsesProvider` | — |
| `api/app.py` (`/health`) | Se conserva; se añaden routers | Ampliado |

## Estrategia de pruebas

Niveles y política de simulaciones: [research.md R-19](./research.md#r-19-niveles-de-verificación-y-política-de-simulaciones--d-10).
Pruebas clave por riesgo:

- **Function calling y límites (SC-002, SC-011)**: unit con `FakeLLMProvider` guionizado: herramienta
  desconocida (traza `unknown`, sin nombre literal), no autorizada, fuera de alcance, argumentos
  inválidos (sin persistir argumentos), exceso de llamadas/iteraciones/plazo, error transitorio con
  intento explícito, salida sin herramientas, salida inválida con una reparación ⇒ estados y trazas
  esperados; provider: ≥ 1 `executed` por etapa con modelo real.
- **Plazos (FR-009)**: unit del `Deadline` aplicado a LLM, embeddings y SQL (timeouts ≤ restante,
  sin reintentos del SDK); integration del `statement_timeout`; integration de embeddings de agentes
  con endpoint inalcanzable (fallo real acotado).
- **Guardrails de salida (SC-003, SC-004, SC-006)**: unit de `ValidationService` (fuera de catálogo,
  citas a contenido no entregado o truncado, versión/procedencia incoherentes, comando no literal,
  antecedente propio); provider: conjunto de inyección. La detección de comandos es heurística y no
  se presenta como cobertura universal.
- **Suficiencia (SC-005)**: unit de la clasificación determinista para las 5 situaciones **y** de
  las precondiciones P1–P4 (búsqueda no ejecutada, resoluciones no consultadas o fallidas ⇒
  reparación y `incomplete_evidence`, nunca `no_results` ni `relevant_without_resolutions`);
  provider y evaluación: escenarios aislados por situación (`empty_index`, `search_down`).
- **Ausencia de *label leakage* (D-12)**: unit que captura todo lo enviado al LLM (contexto y
  resultados de herramientas, incluido `get_ticket` del ticket analizado) y comprueba que no
  contiene categoría, prioridad ni equipo del ticket analizado; *preflight* del dataset de
  evaluación; métrica `leakage` en el registro de evaluación.
- **CAG (FR-011, AC-01)**: unit del `ContextService` (secciones, exclusión de etiquetas, truncado,
  delimitación, composición sin texto).
- **Protección (SC-010)**: unit del `ToolExecutor` (resultado con secretos/PII ficticios ⇒ texto
  protegido) + integración: logs y trazas capturados sin textos libres, nombres arbitrarios de
  herramientas ni mensajes de error libres tras analizar con el proveedor real (provider) y tras
  operaciones deterministas (integration).
- **Concurrencia y recuperación (FR-012)**: integration del `AnalysisRepository` (índice único
  parcial, recuperación de `running` caducados por `requested_at`, rechazo de escrituras con
  `execution_token` obsoleto o tras `interrupted`) sin LLM.
- **HITL (SC-007)**: integration/acceptance de aprobar (equipo aún en catálogo; rechazo si ya no
  está)/modificar/rechazar, doble envío, `CHECK` con `final_team` no nulo al aprobar, inmutabilidad
  (trigger), reimportación sin cambios.
- **KB (SC-008, SC-009, US5)**: integration de registro/corrección/elegibilidad con
  `EMBEDDING_PROVIDER=none` y con proveedor inalcanzable (resolución persistida, `pending`);
  provider: ciclo completo X→Y con citas «confirmada por técnico» y sin chunks de resoluciones.
- **API (RA-02)**: integration con `TestClient` y PostgreSQL real; 401/404/409/422; lista blanca de
  rutas (guarda R-21).
- **UI (FR-038–FR-040)**: unit `AppTest` del frontend con cliente API simulado (estados, botones
  deshabilitados, formularios vacíos, separación visual); manual: quickstart H.
- **Regresión funcional (FR-046.4)**: test **unitario de regresión** (`tests/unit/regression`,
  marcadores `unit` + `regression`): golden del `AnalysisDetail` normalizado producido por el
  orquestador con LLM y herramientas guionizados (sin red ni BD).
- **Regresión de calidad IA (FR-046.5, SC-012c)**: línea base + ejecución posterior comparada con la
  misma configuración; comparativa de modelos (`gpt-6-luna` frente a `gpt-6.1-terra`) como
  comparación de configuración separada.

Evidencias: JUnit y `traceability.json` (marcador `req`), registros `-m provider` con modelo y fecha,
informes de evaluación y comparación, ejecución del quickstart, en `specs/002-…/evidence/`. Ninguna
prueba con simulaciones se presenta como evidencia académica (FR-047).

## Estrategia de implementación (incrementos)

Cuatro incrementos verticales, cada uno ejecutable y verificable. Para `/speckit-tasks`: agrupar por
**corte funcional** (migración + servicio + API + UI + pruebas de una capacidad), no por capa; objetivo
orientativo de 6–10 tareas por incremento.

| Inc. | Alcance (corte vertical) | Verificación de salida | Requisitos |
|---|---|---|---|
| **1** Consulta autenticada | **Comprobación inicial de compatibilidad de Streamlit y dependencias con Python 3.14** (si falla, detener y solicitar decisión); migración 0002; adaptación de *helpers* de prueba de 001 a la FK de usuarios (D-15); `AuthService` (scrypt N=2¹⁷) + CLI `manage_users`; `TicketQueryService`, `CatalogService` (normalización `btrim` en catálogo y filtros); API auth/catalog/tickets con errores uniformes y logs HTTP; frontend (login, listado con filtros, detalle); servicio `ui` en Compose; lista blanca método + ruta del incremento (sustituye solo la aserción de rutas de `test_api_surface`) | Escenarios A y G del quickstart; integration/acceptance US1; guarda de rutas; suite de 001 en verde | FR-001–FR-007, FR-018 (lectura), FR-039, FR-041 (parcial), FR-048 (parcial); US1 |
| **2** Análisis con IA | Migración 0003; `LLMProvider` OpenAI (modelo y razonamiento por agente, `max_retries=0`); proveedor de embeddings de agentes; herramientas + `ToolExecutor` (alcance, sin etiquetas del ticket analizado) + `EvidenceRegistry` (contenido entregado); `ContextService`; `AgentRunner` (plazos e intentos explícitos); Triage e Investigador; `ValidationService` (P1–P4); `AnalysisOrchestrator` con estados, `execution_token`, plazos y recuperación; API analyze/analyses/trace; vistas de análisis, fuentes (versión concreta) y traza; golden de regresión unitaria; test de *label leakage* | Escenarios B y C; unit (incl. regresión); provider US2/US3 (incluidos inyección y situaciones de evidencia) | FR-008–FR-029, FR-040, FR-042–FR-044; US2, US3, US6-AS1/AS2 |
| **3** HITL | Migración 0004 (+ trigger, `CHECK` con `final_team` no nulo al aprobar); `ApprovalService` (catálogo vigente también al aprobar); API decision; formulario de decisión y vista de decisión separada; preservación tras reimportar | Escenarios D y F (decisiones); acceptance US4 | FR-030–FR-032; US4 |
| **4** KB, evaluación y cierre | Migración 0005; registro/corrección de resoluciones + indexación (`sync_tickets(..., job_id=None)`) + CLI `sync_index`; vistas de 001 ampliadas y `get_resolution_version`; formulario de resolución e historial; dataset `synthetic-v1` (consultas separadas, escenarios aislados, *preflight*, etiquetas revisadas), evals (retrieval compartida con T135, asistente, juez con revisión humana reproducible, denominadores, comparación); línea base `gpt-6-luna`, ejecución posterior y comparativa `gpt-6.1-terra`; guardas de capas/red/dependencias (T134 adaptado); README (incl. limitaciones de seguridad); actualización documental autorizada (D-14); quickstart completo | Escenarios E, F, H; provider KB; informes de evaluación y comparación; suite completa ×2 | FR-033–FR-037, FR-045–FR-049; US5, US6; recorrido de aceptación; SC-001–SC-014 |

## Trazabilidad requisitos → diseño → pruebas

| Requisitos | Diseño | Pruebas / evidencia |
|---|---|---|
| FR-001–FR-004 · MVP-15 | `users`, `user_sessions`, `AuthService`, `current_user`, CLI `manage_users` (R-13) | unit hashing; integration auth (desactivado, caducado, revocado); acceptance US1-AS1/AS2 |
| FR-005–FR-007 · FV-01 · MVP-09 | `TicketQueryService`, `CatalogService`, `GET /tickets*` | integration filtros/paginación/detalle; guarda «sin proveedores de IA» (0 `agent_runs`, 0 `llm_call`/`embedding_call`); acceptance US1-AS3–AS6 |
| FR-008–FR-012 · MVP-07 · AC-04 | `AnalysisOrchestrator`, estados, índice parcial, `execution_token`, recuperación, huellas de ticket e historial (R-05, R-14) | unit estados/plazos; integration repositorio/concurrencia/escrituras obsoletas; provider US2-AS1/AS6 |
| FR-011 · AC-01 | `ContextService` (R-06) | unit composición/truncado/exclusión; test de *label leakage*; traza de composición en provider |
| FR-013–FR-015 · RA-04 · MVP-06 | `AgentRunner`, herramientas, `ToolExecutor` con alcance (R-03, R-04) | unit rechazos/alcance/límites; provider ≥ 1 `executed` por etapa (SC-002) |
| FR-016–FR-019 | `TriageOutput`, enum dinámico, validación (R-12) | unit validación; provider US2-AS3–AS5 (SC-003) |
| FR-020–FR-024 · RA-03 · MVP-05 | Investigador, `EvidenceRegistry` (contenido entregado), `analysis_sources`, P1–P4 y situaciones (R-07–R-09) | unit citas/precondiciones/situaciones; provider y evals por escenario US3-AS1–AS4/AS7 (SC-004, SC-005) |
| FR-025, FR-028 · AC-02 · MVP-11 | Validación de comandos; delimitación (R-09, R-10) | unit; provider inyección (SC-006) |
| FR-026 · MVP-04 · KB-04 | Sin cambios del índice de 001; resumen IA solo en `analyses` | integration (0 chunks de resoluciones/resúmenes IA) (SC-008) |
| FR-027, FR-029 · AC-05/06 | `DataProtector` en contexto y herramientas; trazas sin texto (R-11, R-18) | unit; integration/provider de logs y trazas (SC-010) |
| FR-030–FR-032 · AC-03 · MVP-08 | `approval_decisions`, `ApprovalService`, trigger | integration/acceptance US4-AS1–AS6 (SC-007) |
| FR-033–FR-037 · MVP-13 · KB-01–KB-06 | `ResolutionService` escritura, columnas 0005, indexación tras commit (R-15) | integration/acceptance US5-AS1–AS6/AS8; provider US5-AS7 (SC-008, SC-009) |
| FR-038–FR-040 · MVP-01/02 | Streamlit vía `api_client` (R-17) | unit `AppTest`; quickstart H (SC-001) |
| FR-041 · RA-02 | Routers y lista blanca ([api-rest.md](./contracts/api-rest.md)) | integration API; guarda de rutas |
| FR-042, FR-043 · AC-05 | `agent_runs`, `tool_calls`, errores uniformes | integration trazas (SC-013); unit errores |
| FR-044 · MVP-12 | `LLMProvider` + factoría | unit factoría/traducción de errores; provider |
| FR-045–FR-047 · RA-05 | `backend/evals/` (R-20) | línea base + comparación (SC-012b/c); suite ×2 (SC-012a) |
| FR-048 · RA-06 · RA-01 | Compose (`ui`), CLIs, README | quickstart completo (SC-014) |
| FR-049 · MVP-11 | Guarda de red y rutas (R-21) | integration guardas |

## Ajustes documentales aplicados en Plan

Solo en `spec.md` y `checklists/requirements.md`, conservando todos los IDs (sin cambios en la
constitución, en 001 ni en otras decisiones funcionales):

1. **US2 · Independent Test y FR-046 (nivel 2)**: los proveedores simulados quedan limitados a tests
   unitarios; la prueba independiente de US2 se acredita con el proveedor real; las pruebas de
   integración no usan proveedores simulados.
2. **FR-024 y SC-005**: cinco situaciones explícitas (relevantes con resoluciones; sin resultados;
   recuperados insuficientemente relevantes; relevantes sin resoluciones; fallo de búsqueda).
3. **SC-012**: añade la ejecución posterior comparable de regresión de calidad de IA (FR-046.5).
4. **FR-047 y Assumptions**: distinguen la evidencia técnica con datos sintéticos y proveedores reales
   del cumplimiento de RA-08.

## Riesgos

| # | Riesgo | Impacto | Mitigación |
|---|---|---|---|
| R1 | Modelo sin snapshot fechado; cambios de comportamiento del alias | Evaluaciones no comparables | Registrar modelo solicitado/devuelto, razonamiento y fecha; comparar solo ejecuciones con igual configuración; anotar diferencias en `compare` |
| R2 | Dataset real (RA-08) limitado: Mendeley *Help Desk Tickets* (CC BY 4.0), 355 tickets cerrados, en inglés y sin soluciones reales (resoluciones sintéticas `synthetic_unreviewed`) | Métricas de evaluación solo sintéticas; con datos reales el asistente no propone pasos hasta que haya resoluciones confirmadas | Arnés independiente del dataset; RA-08 acreditado con salvedades en T062 (`evidence/ra-08/`, actualización autorizada el 2026-12-20); evaluaciones sintéticas sin presentarse como línea base real (FR-047); datos reales tratados y autorizados antes de enviarlos a OpenAI |
| R3 | Nombres de personas no anonimizados (P-06) llegan al proveedor LLM | Fuga residual de datos personales | Solo datos autorizados; limitación en README; `store=false` (que **no** es ZDR) |
| R4 | Latencia del análisis síncrono (varias llamadas LLM + embeddings) | Esperas largas o `limit_reached` en la demo | Límites configurables y medidos; razonamiento `low`; caché de búsquedas; plazos aplicados a todas las operaciones; ajuste tras línea base |
| R5 | El juicio de relevancia depende del LLM | Clasificación de suficiencia errónea | Regla determinista sobre llamadas ejecutadas (P1–P4), traza por antecedente y métrica de suficiencia por escenario |
| R6 | Juez LLM de fundamentación sesgado | Métrica de fundamentación poco fiable | Revisión humana reproducible (semilla, mínimo 30) con acuerdo y κ publicados; prompt y modelo del juez registrados |
| R7 | Compatibilidad de Streamlit con Python 3.14 | Bloqueo del frontend | Comprobación al inicio del incremento 1; si falla, se detiene y se solicita decisión (sin cambio preventivo de versión) |
| R8 | Seguridad local limitada (sin limitación de intentos, MFA ni TLS) | No apto para implantación empresarial | Solo `127.0.0.1`; scrypt N=2¹⁷; contraseñas ≥ 12; revocación de sesiones; limitaciones documentadas en README |
| R9 | Un hilo de la API ocupado por análisis largo | Menor concurrencia | Volumen de demo bajo; *threadpool* de FastAPI; un análisis por ticket |
| R10 | Las CLIs/tests de 001 se ven afectados por la FK de usuarios | Fallos en la suite de 001 | Ajuste de *helpers* de prueba sin tocar aserciones (D-15) en el incremento 1 |
| R11 | Calidad insuficiente de `gpt-6-luna` para el Investigador | Citas o fundamentación pobres | Modelo configurable por agente; comparativa con `gpt-6.1-terra` sobre el mismo dataset antes de la selección definitiva |
| R12 | Coste de memoria de scrypt (≈ 128 MiB por login) | Picos de memoria con logins concurrentes | Volumen de demo bajo; medición en el incremento 1 |

## Registro de decisiones aprobadas

Aprobadas por el responsable del proyecto el **2026-12-02**, tras la revisión externa del plan. Los
matices forman parte de la decisión.

| ID | Decisión aprobada | Matices | Dónde se aplica | Inc. |
|---|---|---|---|---|
| D-01 | `gpt-6-luna` con razonamiento `low` como valor inicial para **ambos** agentes, priorizando coste en desarrollo y validación | Modelo y razonamiento configurables **por agente** con el mismo `LLMProvider`/`AgentRunner`; `gpt-6.1-terra` para evaluaciones comparativas; selección definitiva por calidad, fundamentación, function calling, latencia y coste sobre el mismo dataset; registrar modelo solicitado, devuelto y razonamiento; sin *routing* dinámico ni *fallback*; embeddings de 001 sin cambios | R-01, configuration, evaluation, quickstart | 2 |
| D-02 | SDK directo de OpenAI, Responses API y Pydantic | Sin frameworks adicionales de agentes | R-02, agents-and-tools | 2 |
| D-03 | Ejecución síncrona y acotada | Sin colas ni workers | R-05 | 2 |
| D-04 | Límites iniciales de R-23 | Configurables y sujetos a medición | R-23, configuration | 2 |
| D-05 | Autenticación local con scrypt y sesiones opacas en PostgreSQL | N=2¹⁷, r=8, p=1 con `maxmem` adecuado; revocación al cambiar contraseña y desactivar; solo `127.0.0.1`; limitaciones empresariales documentadas | R-13, data-model, cli-admin | 1 |
| D-06 | Catálogo con recorte de espacios exteriores, sin fusionar variantes | Misma normalización en consultas, filtros y validaciones | R-12, api-rest | 1 |
| D-07 | Juicio de relevancia del LLM + clasificación determinista de la suficiencia | Solo con llamadas realmente ejecutadas y entregadas (P1–P4); sin inventar situación | R-08, agents-and-tools | 2 |
| D-08 | LLM as a Judge para fundamentación | Revisión humana ≈ 20 % de afirmaciones con mínimo documentado (30), muestra reproducible y acuerdo publicado | R-20, evaluation | 4 |
| D-09 | Dataset sintético inicial ≈ 40 históricos y ≈ 30 casos | Etiquetas revisadas por humano | R-20, evaluation | 4 |
| D-10 | Mocks solo en tests unitarios nuevos de 002 | Golden con proveedor simulado = test unitario de regresión; tests de 001 sin refactorizar como excepción histórica documentada, no evidencia de IA real | R-19 | 1 |
| D-11 | Sustituir la restricción de rutas de `test_api_surface.py` por lista blanca exacta de método + ruta | Conservar el test de servicios separados y las guardas de seguridad; la lista evoluciona por incremento | R-21, api-rest §9 | 1 |
| D-12 | Excluir las etiquetas actuales del ticket analizado del contexto del Triage | También del acceso por herramientas; comprobación específica de *label leakage*; sin fuga en el dataset de evaluación | R-04, R-06, R-19, R-20, agents-and-tools | 2 |
| D-13 | `store=false` y contexto gestionado por la aplicación | No equivale a Zero Data Retention | R-03, R-11 | 2 |
| D-14 | Actualizar `docs/architecture.md`, la matriz de `docs/academic-requirements.md` y README conforme avance la implementación | Sin declarar requisitos cumplidos sin evidencias | Constitution Check VII | 1–4 |
| D-15 | Adaptar los *helpers* de pruebas de 001 a las nuevas FK de usuario | Preservar las aserciones originales | Inc. 1 | 1 |

Además: **Python 3.14** en backend y frontend; compatibilidad real de Streamlit verificada al
comienzo del incremento 1, sin cambio preventivo de versión.

## Enmienda tras la revisión externa (2026-12-02)

Correcciones puntuales sin rediseñar la arquitectura ni ampliar el alcance:

| Problema | Corrección | Artefactos |
|---|---|---|
| Contradicción R-06/D-12 ↔ `get_ticket` (la herramienta devolvía etiquetas del ticket analizado) | `get_ticket` omite `category`, `priority` y `assignment_group` del ticket analizado (se mantienen en antecedentes); contexto sin etiquetas; test de *label leakage*; dataset con consultas sin etiquetas ni historial que las revele y *preflight* | R-04, R-06, R-19, R-20, agents-and-tools §3/§6, evaluation §1 |
| Suficiencia confundía búsqueda no ejecutada/sin resultados, resoluciones no consultadas/inexistentes, fallo/ausencia y recuperado/entregado | Precondiciones P1–P4, `result_status` por llamada, reparación y `incomplete_evidence` sin situación inventada; consultas por ID acotadas por `EvidenceRegistry` (resoluciones solo de antecedentes entregados); citas validadas contra contenido entregado | R-04, R-07, R-08, R-09, data-model §2.3/§2.5/§2.6, agents-and-tools §3/§5 |
| Escenario `no_results` imposible sin umbral en un corpus con tickets irrelevantes | Escenarios aislados (`empty_index`, `search_down`, `kb_cycle`) y separación consultas/históricos | R-20, evaluation |
| Métricas que podían excluir fallos | Denominadores, exclusiones por motivo, abstenciones y casos incompletos publicados | R-20, evaluation |
| Revisión humana del juez no reproducible | Muestra estratificada con semilla, mínimo 30, acuerdo y κ | R-20, evaluation |
| Plazos solo en LLM; reintentos opacos del SDK | Presupuesto único aplicado a LLM, embeddings (proveedor de agentes sin reintentos) y SQL (`statement_timeout`); SDK con `max_retries=0` e intentos explícitos trazados; importación de 001 sin cambios | R-03, R-05, R-23, configuration, agents-and-tools §1 |
| `requested_at`/`started_at` inconsistentes; posible sobrescritura por ejecución antigua | Instante único `requested_at`; `execution_token` y escrituras condicionadas a `status='running'` | R-05, data-model §2.3/§6.1 |
| `CHECK` de `approval_decisions` permitía `final_team` nulo al aprobar | `final_team IS NOT NULL` explícito; equipo validado contra el catálogo vigente también al aprobar | data-model §2.7, api-rest §6 |
| `source_fingerprint` presentado como versión completa del ticket | Semántica de 001 preservada (sin historial) + `history_fingerprint` | R-14, data-model §2.3/§3.3, api-rest §4 |
| Vistas de resoluciones de 001 sin ID de versión ni campos nuevos; versión histórica citada no consultable | Ampliación compatible de `ResolutionView`/`ResolutionVersionView` y `get_resolution_version`; la API muestra la versión concreta citada | R-15, data-model §3.2, agents-and-tools §7, api-rest §5 |
| Contratos de 001 no verificados | `sync_tickets(ids, *, job_id)`/`sync_pending(*, job_id, limit)` con `job_id=None`; `top_k + 1 ≤ SEARCH_MAX_TOP_K` | R-07, R-15, configuration |
| Trazas con nombres arbitrarios de herramientas, argumentos inválidos o mensajes libres | `tool_name` restringido + `unknown`; argumentos solo validados; códigos fijos | R-18, data-model §2.5 |
| «Sin IA» ambiguo (el registro de resoluciones usa embeddings) | Distinción «sin LLM» / «sin proveedores de IA» en API, logs y quickstart | R-15, R-18, api-rest, quickstart |
| Detección de comandos presentada como garantía | Heurística sin cobertura universal, complementada por guardrails, pruebas y métrica | R-09, agents-and-tools §5 |
| Parámetros de scrypt por debajo de OWASP | N=2¹⁷, r=8, p=1, `maxmem` 256 MiB | R-13, configuration |

## Complexity Tracking

Sin violaciones de la constitución que justificar. Las tensiones identificadas en el Constitution
Check quedan resueltas por las decisiones aprobadas D-10, D-11, D-14 y D-15.
