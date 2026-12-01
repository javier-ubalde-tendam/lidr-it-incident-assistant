# Implementation Plan: Importación, almacenamiento e indexación de incidencias IT

**Branch**: `001-ticket-import-indexing` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-ticket-import-indexing/spec.md` (incluidas las 6
aclaraciones de la sesión 2026-12-01)

**Documentos revisados**: `.specify/memory/constitution.md` v1.1.0, `docs/architecture.md`,
`docs/product-vision.md`, `docs/academic-requirements.md`. Ninguno se ha modificado.

**Artefactos**: [research.md](./research.md) · [data-model.md](./data-model.md) ·
[contracts/](./contracts/) · [quickstart.md](./quickstart.md)

## Summary

Se construye el primer incremento del backend: un paquete Python `incident_assistant` con servicios
reutilizables para **importar** lotes CSV/JSON de incidencias de forma idempotente, **persistirlos**
en PostgreSQL (tickets, historial, resoluciones importadas versionadas y trazabilidad de ejecuciones),
**indexar selectivamente** solo `description` y `summary` de tickets elegibles con embeddings en
pgvector, y **buscar** antecedentes similares y **recuperar** sus resoluciones por ID.

Enfoque técnico: arquitectura en capas (CLI → servicios → repositorios → PostgreSQL) con separación
**planificar/aplicar** para garantizar que el dry-run y la importación real coincidan; transacción por
ticket; huellas SHA-256 para detectar cambios y evitar reindexaciones; protección de datos
determinista (secretos enmascarados antes de persistir, PII anonimizada antes de indexar o enviar al
proveedor); abstracción `EmbeddingProvider` con OpenAI `text-embedding-3-small` (1536 dims, coseno;
aprobado en P-01/P-02) como
implementación del MVP; búsqueda exacta por coseno con filtrado de elegibilidad en la
consulta. Todo se ejecuta en Docker Compose y se verifica con pytest sobre PostgreSQL + pgvector reales.
Sin endpoints REST de búsqueda, sin Streamlit, sin agentes.

## Technical Context

**Language/Version**: Python 3.14 (imagen `python:3.14-slim-trixie`; local 3.14.7) — research R-01 (✅ P-11)

**Primary Dependencies** (runtime): SQLAlchemy 2.1, psycopg[binary] 3.3, pgvector (python) 0.5,
Alembic 1.20, Pydantic 2.14, pydantic-settings 2.16, openai 3.x, tzdata; FastAPI 0.165 + uvicorn solo
para `GET /health` (✅ P-04). Dev: pytest 9, ruff, mypy. Gestión: uv + `uv.lock` — research R-01…R-07, R-14, R-21

**Storage**: PostgreSQL 18 + pgvector 0.8.7 en una sola instancia (`pgvector/pgvector:0.8.7-pg18-trixie`) — R-04

**Testing**: pytest con capas `unit`, `integration` (PostgreSQL real), `acceptance` (un test por
escenario de la spec), `regression` (salidas doradas), `provider` (embeddings reales, opt-in) y eval
de retrieval reproducible — R-18, R-19

**Target Platform**: contenedores Linux en Docker Desktop (WSL2) sobre Windows 11; desarrollo local
opcional con uv en Windows

**Project Type**: backend Python (biblioteca de servicios + CLIs administrativas), preparado para
FastAPI y Streamlit en features posteriores

**Performance Goals**: ≥ 1.000 tickets por ejecución sin intervención manual (SC-011) con duración
registrada como **línea base**; sin umbrales de latencia fijados (Principio I)

**Constraints**: máx. 10.000 tickets y 50 MB por fichero; 0 llamadas al proveedor en dry-run y en
reimportaciones sin cambios; ningún secreto persistido; ningún dato personal/secreto en índice,
proveedor, informes o logs; ninguna escritura externa salvo el proveedor de embeddings

**Scale/Scope**: MVP académico: miles a decenas de miles de tickets, ≤ ~100k chunks; 2 CLIs, 8 tablas,
1 migración inicial

Todas las incógnitas quedan resueltas en [research.md](./research.md); no hay `NEEDS CLARIFICATION`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

### Evaluación inicial (antes de Fase 0)

| Principio | Gate | Resultado |
|---|---|---|
| I. Cumplimiento académico verificable | Cada FR/SC enlazado a IDs RA/MVP/IMP/KB/AC; evidencia por tests/evals; sin umbrales inventados | ✅ PASS |
| II. Arquitectura y tecnologías aprobadas | Solo Python, PostgreSQL+pgvector, Docker Compose (FastAPI mínimo); librerías auxiliares justificadas | ✅ PASS (proveedor OpenAI aprobado en P-01) |
| III. Separación de responsabilidades | CLI administrativa invoca servicios; importación no es tool; sin API de búsqueda | ✅ PASS |
| IV. IA real y demostrable | Embeddings reales en pgvector; mocks solo en tests | ✅ PASS |
| V. Seguridad, modularidad, ServiceNow | Secretos en entorno; PII/secretos protegidos; contenido no confiable; clave de origen estable; original ≠ derivado | ✅ PASS |
| VI. SDD y pruebas | spec + plan; tests por escenario; regresión fijada; reproducible en Compose | ✅ PASS |
| VII. Trazabilidad | IDs mantenidos hasta tests y evidencias | ⚠ CONDICIONAL (matriz §6: P-12) |
| VIII. Alcance estricto | Índice solo `description`/`summary`; sin resúmenes IA; sin ServiceNow, chat ni infra extra | ✅ PASS |
| IX. KB y mecanismo de importación | IMP-01..07 cubiertos; importadas ≠ confirmadas; no vectorizadas; datos humanos preservados | ✅ PASS |
| X. Control de decisiones | Decisiones abiertas listadas para aprobación; ningún documento de referencia modificado | ✅ PASS |

### Re-evaluación tras el diseño (Fase 1)

| Principio | Evidencia en el diseño | Resultado |
|---|---|---|
| I | Matriz de trazabilidad (§ Trazabilidad) + marcador `@pytest.mark.req` + `traceability.json`; eval con línea base publicada (R-19) | ✅ PASS |
| II | Sin Redis, brokers, microservicios, SSO, frameworks LLM ni bases vectoriales externas (R-22); cada librería justificada (R-01…R-21) | ✅ PASS |
| III | Dependencias en un sentido (`cli` → servicios → repositorios → BD); `RetrievalService`/`ResolutionService` reutilizables por futuras tools; `IngestionService` nunca expuesto a agentes ([service-interfaces.md](./contracts/service-interfaces.md)) | ✅ PASS |
| IV | Búsqueda sobre vectores reales de `text-embedding-3-small`; proveedor falso solo en `tests/support/`; tests `provider` y eval como evidencia de RAG real | ✅ PASS |
| V | `DataProtector` determinista; `CHECK` y conjunto de escritura limitado; `BatchReader` sustituible por conector ServiceNow; tablas derivadas separadas (`index_*`) | ✅ PASS |
| VI | Un test por escenario de aceptación (US1–US6), regresión dorada, suite offline en Compose | ✅ PASS |
| VII | IDs en contratos, data-model, tests e informes; matriz §6 pendiente de autorización | ⚠ CONDICIONAL (P-12) |
| VIII | `CHECK (unit_type IN ('description','summary'))` en BD; sin generación de resúmenes; sin escrituras externas | ✅ PASS |
| IX | `CHECK` provenance ↔ validation_status; versionado de importadas; importación nunca escribe `technician_confirmed` (test de guarda) | ✅ PASS |
| X | Decisiones registradas: 6 aprobadas (P-01, P-02, P-04, P-06, P-07, P-11) y 9 abiertas no bloqueantes con recomendación (§ Decisiones pendientes) | ✅ PASS |

**Conflictos y tensiones identificados** (ninguno bloquea el plan; se resuelven con aprobación):

1. **Principio VII vs. instrucción de no modificar documentos de referencia**: la constitution exige
   actualizar la matriz de `docs/academic-requirements.md` §6 y mantener README/diagrama sincronizados.
   Propuesta: actualizarla durante `/speckit-implement`, solo con autorización explícita (P-12).
2. **Principio VI (suite reproducible en Compose) vs. evidencia con proveedor real (Principio IV)**: la
   suite por defecto es offline y reproducible; las pruebas `provider` y la eval requieren red y
   credenciales y sus resultados dependen de la versión del modelo (se registra `model_id`).
3. **FR-022/SC-007 mencionan "decisiones humanas y análisis"**, cuyas tablas aún no existen: se
   verifican con un test de conjunto de escritura y una tabla sintética creada solo en la base de
   pruebas (P-07, aprobado).
4. **`docs/architecture.md` §5 (`chunks` con "metadatos/ACL")**: no se incluye ACL en el MVP (corpus
   autorizado); se documenta como extensión futura en [data-model.md §6](./data-model.md#6-puntos-de-extensión-para-features-posteriores-no-implementados).
5. **`LOGFIRE_TOKEN` en `.env`**: Logfire sería un servicio externo no incluido en la pila aprobada; no
   se usa en esta feature (P-15).
6. **Rama Git**: el repositorio está en `main`; `setup-plan` resolvió la feature desde
   `.specify/feature.json`. Se recomienda crear la rama `001-ticket-import-indexing` antes de implementar.

## Project Structure

### Documentation (this feature)

```text
specs/001-ticket-import-indexing/
├── spec.md                         # Especificación + aclaraciones (existente)
├── plan.md                         # Este fichero
├── research.md                     # Fase 0: decisiones técnicas R-01…R-22
├── data-model.md                   # Fase 1: modelo relacional y vectorial
├── quickstart.md                   # Fase 1: guía de validación (Windows 11 + Docker Desktop)
├── contracts/
│   ├── cli-import-tickets.md       # CLI de importación, códigos de salida, catálogo de errores
│   ├── cli-kb-query.md             # CLI administrativa: search, resolutions, jobs, index-stats
│   ├── batch-file-format.md        # Formato CSV (3 ficheros) y JSON anidado
│   ├── ticket-batch.schema.json    # JSON Schema del lote
│   ├── import-report.schema.json   # JSON Schema del informe
│   ├── service-interfaces.md       # Interfaces Python reutilizables (EmbeddingProvider, servicios)
│   └── configuration.md            # Variables de entorno
├── checklists/requirements.md      # (existente)
├── evidence/                       # Evidencias seleccionadas tras implementar (P-13)
└── tasks.md                        # Fase 2 (/speckit-tasks — NO creado aquí)
```

### Source Code (repository root)

```text
docker-compose.yml                  # db, migrate, api, test (perfil "test")
.env.example                        # ampliado con las claves de contracts/configuration.md (sin secretos)
.gitignore                          # + reports/, data/* salvo data/samples/
README.md                           # sección de importación y consulta (SC-012, RA-01 parcial)
data/
└── samples/                        # datasets sintéticos documentados (inicial JSON/CSV, incremental, mixto inválido)
reports/                            # salidas de informes, JUnit, trazabilidad y evals (ignorado)
backend/
├── Dockerfile                      # multi-stage con uv: runtime y test
├── pyproject.toml
├── uv.lock
├── alembic.ini
├── migrations/
│   ├── env.py
│   └── versions/0001_ticket_import_indexing.py
├── scripts/
│   ├── import_tickets.py           # wrapper → incident_assistant.cli.import_tickets:main
│   └── kb_query.py                 # wrapper → incident_assistant.cli.kb_query:main
├── src/incident_assistant/
│   ├── config.py                   # Settings (pydantic-settings)
│   ├── bootstrap.py                # composición de dependencias (AppDependencies)
│   ├── logging_setup.py            # logs JSON sin datos sensibles
│   ├── db/                         # engine, sesiones, modelos ORM, advisory lock
│   ├── domain/                     # enums, status_mapping, eligibility, fingerprints
│   ├── protection/                 # detectores y DataProtector
│   ├── ingestion/                  # readers (BatchReader csv/json), records, validation,
│   │                               # planner, applier, repositories, jobs, report, service
│   ├── embeddings/                 # providers (base, openai, factory), chunker, service
│   ├── retrieval/                  # RetrievalService y modelos de resultado
│   ├── resolutions/                # ResolutionService (solo lectura) y vistas
│   ├── api/app.py                  # FastAPI: solo GET /health (P-04)
│   └── cli/                        # import_tickets, kb_query, renderizado text/json
├── evals/
│   └── retrieval/                  # corpus.json, queries.jsonl, run_retrieval_eval.py
└── tests/
    ├── conftest.py                 # BD temporal, fixtures, plugin de trazabilidad (marcador req)
    ├── support/                    # proveedor de embeddings determinista, snapshot de BD, builders
    ├── fixtures/golden/            # salidas doradas (regresión); los lotes de prueba viven en data/samples/
    ├── unit/
    ├── integration/
    ├── acceptance/
    ├── regression/
    └── provider/
```

**Structure Decision**: monorepo con `backend/` (este incremento) y, en features posteriores,
`frontend/` (Streamlit). El backend es un único paquete instalable con módulos por responsabilidad
(alineados con los servicios de `docs/architecture.md` §4: `IngestionService`, `EmbeddingService`,
`RetrievalService`, `ResolutionService`), sin microservicios. `scripts/import_tickets.py` mantiene el
nombre de referencia de IMP-01.

## Arquitectura técnica

```mermaid
flowchart LR
    subgraph CLI["CLIs administrativas (backend/scripts)"]
        IMP["import_tickets.py"]
        KBQ["kb_query.py"]
    end
    subgraph SVC["Servicios (incident_assistant)"]
        ING["IngestionService<br/>readers · validation · planner · applier · jobs · report"]
        PROT["DataProtector"]
        ELIG["EligibilityPolicy"]
        EMB["EmbeddingService<br/>chunker · sync"]
        RET["RetrievalService"]
        RES["ResolutionService (lectura)"]
    end
    PROV["EmbeddingProvider<br/>(OpenAI text-embedding-3-small)"]
    DB[("PostgreSQL 18 + pgvector")]
    FILES["/data CSV · JSON"] --> IMP
    IMP --> ING
    ING --> PROT
    ING --> ELIG
    ING --> EMB
    EMB --> PROT
    EMB --> PROV
    KBQ --> RET
    KBQ --> RES
    KBQ -->|jobs · index-stats| DB
    RET --> PROT
    RET --> PROV
    ING --> DB
    EMB --> DB
    RET --> DB
    RES --> DB
    FUT["Futuro: FastAPI · tools de agentes · ResolutionService.register (MVP-13)"] -.-> RET
    FUT -.-> RES
    FUT -.->|refresh_ticket| ING
```

### Flujo de importación (resumen; detalle en [cli-import-tickets.md](./contracts/cli-import-tickets.md))

1. **Lock + job** (solo real): `pg_try_advisory_lock`; jobs `running` huérfanos → `interrupted`; nuevo
   job `running`.
2. **Lectura estructural** (`BatchReader` CSV/JSON → `RawBatch`): errores ⇒ `failed` sin cambios.
3. **Validación por registro** (Pydantic, sin valores en mensajes) + normalización de estado y fechas
   + **enmascarado de secretos** + duplicados de clave ⇒ rechazos individuales.
4. **Planificación** (`ImportPlanner`, sin escrituras): por ticket, `create`/`update`/`unchanged`,
   altas/actualizaciones de historial, nuevas resoluciones o versiones, elegibilidad resultante y
   unidades a indexar (comparando huellas).
5. **Dry-run** termina aquí con el informe.
6. **Aplicación** (`ImportApplier`): una transacción por ticket; si cambia un texto indexable se
   borran los chunks de esa unidad y queda `pending` en la misma transacción.
7. **Indexación** (`EmbeddingService.sync_tickets` + `sync_pending`): solo tickets elegibles con
   unidades faltantes/cambiadas/pendientes; PII anonimizada; lotes de 64; sustitución atómica por
   unidad; fallos ⇒ `failed`/`pending`.
8. **Cierre**: recuentos, incidencias, uso del proveedor, estado y código de salida.

### Estrategia de embeddings y recuperación

| Aspecto | Diseño | Referencia |
|---|---|---|
| Qué se vectoriza | Solo `description` y `summary` (de origen) de tickets elegibles; reforzado por `CHECK` en BD | FR-025–FR-027, MVP-04 |
| Qué **no** | Soluciones, diagnósticos, notas, historial, `short_description`, resúmenes IA | FR-026, Constitution VIII |
| Texto enviado | Texto con secretos y PII sustituidos por marcadores | FR-019a |
| Segmentación | ≤ 2000 caracteres ⇒ 1 unidad; si no, cortes por párrafo/línea/frase con solapamiento 200 | R-13, FR-028 |
| Cuándo se llama al proveedor | Unidad faltante, `source_text_hash` distinto, cambio de modelo/segmentador; nunca en dry-run ni por cambios en otros campos | FR-029, SC-001, SC-006 |
| Proveedor (aprobado) | OpenAI API, `text-embedding-3-small`, 1536 dims, distancia coseno, vía SDK `openai`; `none` para persistir sin indexar | R-14, R-15, ✅ P-01/P-02 |
| Reapertura | Chunks conservados; exclusión por `JOIN tickets.is_search_eligible`; reactivación sin recalcular | FR-024a |
| Búsqueda | Coseno exacto; mejor chunk por ticket; orden determinista; `top_k` 5 (máx. 50); umbral opcional desactivado; excluye ticket de consulta | R-15, FR-033–FR-035 |
| Recuperación de soluciones | SQL por `ticket_id`; vigentes + historial de versiones; procedencia y validación diferenciadas; estados explícitos de ausencia | R-16, FR-036, FR-037 |

### Docker Compose y ejecución local

| Servicio | Imagen / build | Función |
|---|---|---|
| `db` | `pgvector/pgvector:0.8.7-pg18-trixie` | PostgreSQL + pgvector; volumen `pgdata:/var/lib/postgresql`; puerto `127.0.0.1:${POSTGRES_HOST_PORT}`; healthcheck `pg_isready`. |
| `migrate` | `./backend` (target `runtime`) | One-shot `alembic upgrade head`; depende de `db` sano. |
| `api` | `./backend` (target `runtime`) | `uvicorn … /health` (✅ P-04); en el estado final depende de `migrate` completado; monta `./data:/data:ro` y `./reports:/reports`. Ejecuta las CLIs con `docker compose run --rm api python scripts/…`. **Despliegue por bloques**: en A1 `/health` es básico (sin BD ni migraciones) y `api` arranca sin depender de `migrate`; en A2 se activa la dependencia y `/health` añade la comprobación de BD y de revisión de migración. |
| `test` (perfil `test`) | `./backend` (target `test`) | `pytest` con dependencias de desarrollo; usa el servidor `db` creando bases temporales; monta `./data:/data:ro` (datasets de `data/samples/`) y `./reports:/reports`. |

Configuración exclusivamente por variables de entorno ([configuration.md](./contracts/configuration.md));
`.env` no versionado. Comandos de Windows 11 en [quickstart.md](./quickstart.md).

## Estrategia de pruebas

| Capa | Alcance | Infraestructura | Ejecución |
|---|---|---|---|
| `unit` | Lectores, validación, estados, protección (cada detector con positivos/negativos), chunker, elegibilidad, planificador, informe (valida contra JSON Schema), parsing CLI | Ninguna | Siempre |
| `integration` | Migraciones y `CHECK`; upsert e identidad; historial y versionado; preservación y conjunto de escritura; dry-run con snapshot completo de BD; indexación selectiva; búsqueda; recuperación; jobs; advisory lock | PostgreSQL 18 + pgvector reales; proveedor determinista que registra llamadas y textos | Siempre (Compose) |
| `acceptance` | Un test por escenario US1-AS1…US6-AS3 y por SC medible, vía `main(argv)` de las CLIs | Igual que integration + datasets de `data/samples/` (fuente única, sintética) | Siempre (Compose) |
| `regression` | Informe normalizado del dataset de referencia (sin ids/tiempos) y salida del chunker fijados como ficheros dorados | Igual que integration | Siempre |
| `provider` | Importación + búsqueda con embeddings **reales** (SC-009a, evidencia RAG real) y contrato del proveedor (dimensión, lotes, errores) | OpenAI API (`OPENAI_API_KEY`) | Opt-in (`-m provider`) |
| Eval retrieval | Recall@K, Precision@K, MRR y auto-recuperación sobre corpus etiquetado; línea base sin umbral | Proveedor real | Manual/opt-in |

Pruebas clave por riesgo:

- **SC-003 / FR-004**: snapshot de todas las tablas y secuencias antes/después del dry-run (igualdad
  exacta) + 0 instanciaciones del proveedor + recuentos iguales a la ejecución real posterior.
- **SC-001 / SC-006 / FR-029**: el proveedor determinista cuenta llamadas; reimportación ⇒ 0 llamadas;
  cambio de prioridad ⇒ 0; cambio de descripción ⇒ solo la unidad `description` del ticket.
- **FR-024 / FR-024a / SC-005 (elegibilidad)**: matriz estado (abierto, reabierto, cancelado, resuelto,
  cerrado) × resolución confirmada por técnico (con/sin), a nivel de política (unit) y de búsqueda e
  indexación (integration); un ticket abierto, reabierto o cancelado **con** resolución confirmada es
  elegible (FR-024, vía b) y **sin** ella no es recuperable. La regla aprobada en Clarify no cambia.
- **SC-008 / FR-019–FR-020**: dataset con PII y secretos ficticios; se inspeccionan todas las columnas
  de texto (0 secretos), `index_chunks.content` y textos enviados al proveedor (0 PII/secretos),
  informe JSON, `ingestion_job_issues` y logs capturados (0 valores).
- **SC-007 / FR-022 / FR-023**: resoluciones `technician_confirmed` sembradas + tabla sintética de
  "decisiones" con FK a `tickets` creada solo en la BD de prueba: idénticas tras reimportar; listener
  de SQLAlchemy que falla si la importación escribe fuera del conjunto permitido (P-07, aprobado); intento de
  insertar una importada como confirmada ⇒ violación de `CHECK`.
- **FR-043**: dos ejecuciones en hilos con conexiones separadas ⇒ una devuelve código 4.
- **FR-018 / US6-AS3**: fallo inyectado a mitad del lote (excepción en el applier) ⇒ tickets previos
  confirmados, ticket afectado sin escrituras parciales, job `failed`/`interrupted`.
- **FR-021 / US5-AS5**: textos con instrucciones, comandos y fórmulas CSV se almacenan literalmente.
- **SC-011**: dataset generado de 1.000 tickets en una ejecución; duración registrada en el job.
- **SC-012**: validación manual con [quickstart.md](./quickstart.md) y README (evidencia: registro de
  ejecución en `evidence/`).

Evidencias: `pytest --junitxml=/reports/junit.xml` + `/reports/traceability.json` (requisito →
tests → resultado, generado por el marcador `req`) + informes JSON de las ejecuciones del quickstart +
resultados de la eval. Las seleccionadas se copian a `specs/001-ticket-import-indexing/evidence/`
(P-13). Ningún requisito se declara cumplido sin ejecutar estas pruebas (Principio I). El proveedor
determinista de la suite offline **no constituye evidencia** de embeddings/RAG real (Principio IV): la
evidencia de RA-03 y MVP-04 sobre RAG real exige las pruebas `provider` y la eval con proveedor real.

## Trazabilidad requisitos → diseño → pruebas

| Requisitos | Diseño | Pruebas (capa) |
|---|---|---|
| FR-001–FR-005 · IMP-01, IMP-02 · MVP-14 | `cli/import_tickets`, `IngestionService.run`, planner/applier | acceptance US1, US2; unit CLI |
| FR-002, FR-002a, FR-002b, FR-016, FR-017, FR-017a, FR-017b · IMP-04 · MVP-09 | readers, `records`, `validation`, [batch-file-format.md](./contracts/batch-file-format.md) | unit readers/validation; acceptance US1-AS2, US1-AS5, US2-AS3 |
| FR-006–FR-010, FR-014a, FR-014b, FR-030 · IMP-03 | `UNIQUE` de origen, huellas, versionado | integration upsert/versionado; acceptance US1-AS3/AS4/AS6/AS7; SC-001, SC-002 |
| FR-011–FR-015 · MVP-05, MVP-09 | `tickets`, `ticket_journal_entries`, `ticket_resolutions(_versions)`, tablas `index_*` separadas | integration; acceptance US1-AS1 |
| FR-018, FR-043 | transacción por ticket, advisory lock, `UNIQUE` | integration fallo inyectado y concurrencia; US6-AS3 |
| FR-019–FR-021 · IMP-04 · AC-05, AC-06 · MVP-11 | `DataProtector`, mensajes por código, logs JSON | unit detectores; acceptance US5-AS4/AS5; SC-008 |
| FR-022, FR-023 · IMP-06 · KB-03 | conjunto de escritura, `CHECK` provenance | integration guarda; acceptance US5-AS1–AS3; SC-007 |
| FR-024–FR-031 · IMP-05 · MVP-04 · KB-04 · RA-03 | `EligibilityPolicy`, `EmbeddingService`, `CHECK unit_type` | unit; integration indexación; acceptance US3-AS1–AS10; SC-005, SC-006 |
| FR-032 · MVP-12 | `EmbeddingProvider` + factoría | unit factoría; provider contract |
| FR-033–FR-035, FR-037, FR-038 · FV-04 · RA-03 | `RetrievalService`, `kb_query search` | integration; acceptance US4-AS1–AS3, AS7; SC-009a (provider), SC-009b |
| FR-036, FR-037 · MVP-05 · KB-05 · FV-05 | `ResolutionService`, `kb_query resolutions` | integration; acceptance US4-AS4–AS6; SC-010 |
| FR-039–FR-041 · IMP-07 · AC-05 | `report`, `ingestion_jobs`, códigos de salida, `kb_query jobs` | unit informe/schema; acceptance US6; SC-011 |
| FR-042 | límites de lote y fichero | unit/acceptance |
| FR-044 · MVP-11 · AC-06 | sin clientes externos salvo proveedor | test de dependencias/red (solo proveedor) + revisión |
| RA-05 (parcial) | eval de retrieval + regresión dorada | regression; eval |
| RA-06 / MVP-10, RA-01 (parciales) | Compose + README | quickstart (SC-012) |

## Riesgos

| # | Riesgo | Impacto | Mitigación |
|---|---|---|---|
| R1 | Dataset real autorizado (RA-08) aún sin identificar | Las métricas de retrieval solo reflejan datos sintéticos | Arnés de eval listo para sustituir el corpus; documentar procedencia al obtenerlo |
| R2 | Envío de texto (anonimizado) de descripción/resumen y de consultas a la API de OpenAI | Cumplimiento/privacidad corporativa; el dataset real (RA-08) debe permitir ese envío | Solo texto protegido (FR-019a); confirmar la autorización de uso al identificar el dataset real; proveedor sustituible vía `EmbeddingProvider` |
| R3 | Detección por regex con recall < 100 %; **los nombres de personas no se anonimizan** (limitación aceptada en P-06) y pueden llegar a OpenAI | Fuga residual de datos personales | Catálogo probado con dataset ficticio; limitación documentada en el README; revisar al identificar el dataset real (RA-08) |
| R4 | Falsos positivos de secretos (p. ej. "clave: reiniciar") enmascaran texto **irreversiblemente** (el secreto nunca se almacena) | Pérdida de información útil | Patrones conservadores con contexto, tests negativos y advertencias revisables |
| R5 | Identidad de resoluciones sin `external_id` basada en el orden de aparición | Reordenar en el origen crea versiones espurias | Recomendar `external_id` en el formato; advertencia en README |
| R6 | Cambio de modelo o dimensión de embeddings | Reindexación completa (coste) / migración | `model_id` por chunk; dry-run informa `would_index`; dimensión 1536 aprobada (P-02) |
| R7 | Escalado de la búsqueda exacta | Latencia con > ~100k chunks | Medir línea base; HNSW con `iterative_scan` como extensión documentada |
| R8 | Evidencia RAG dependiente de red/credenciales | Evals no reproducibles offline | Suite offline completa; registrar modelo, fecha y hash del dataset en cada eval |
| R9 | Particularidades de Windows (codificación de Excel, rutas, CRLF, puertos) | Fallos en el primer intento (SC-012) | `--encoding`/`--delimiter`, rutas `/data`, sin scripts `.sh`, sección de problemas del quickstart |
| R10 | Python 3.14 relativamente reciente | Incompatibilidades puntuales de wheels | Versiones verificadas; `uv.lock`; fallback a 3.13 sin cambios de código (P-11 aprobada con 3.14) |

## Decisiones pendientes de aprobación

Cada una tiene un valor recomendado ya aplicado en el diseño. **Ninguna decisión abierta bloquea el
bloque A1**; deben cerrarse antes del bloque que las usa (ver tabla de bloques de `tasks.md`).

### Registro de decisiones aprobadas

| ID | Fecha | Decisión aprobada por el responsable del proyecto |
|---|---|---|
| P-01 | 2026-12-01 | Proveedor de embeddings: **API de OpenAI**, modelo **`text-embedding-3-small`**. Azure OpenAI y modelos locales quedan fuera del MVP (sustituibles vía `EmbeddingProvider`). |
| P-02 | 2026-12-01 | **1536 dimensiones** (`VECTOR(1536)`) y **distancia coseno** (`<=>`, similitud = 1 − distancia). |
| P-06 | 2026-12-01 | Detección de datos sensibles con **catálogo propio de regex + validadores** (categorías de FR-019/FR-019a). **Los nombres de personas no se anonimizan**: limitación aceptada y documentada (README y riesgo R3); sin cambios en la spec. |
| P-07 | 2026-12-01 | FR-022/SC-007 se verifican con un **test de conjunto de escritura** (listener SQL con las 8 tablas permitidas) y una **tabla sintética de decisiones** con FK a `tickets`, creada solo en la BD de pruebas. No se crean tablas de análisis/decisiones en esta feature. |
| P-04 | 2026-12-01 | **FastAPI con un `GET /health` básico desde A1**, sin dependencia de BD ni migraciones; la comprobación de BD y de revisión de migración se añade en A2. Sin endpoints de búsqueda, recuperación ni importación. |
| P-11 | 2026-12-01 | **Python 3.14 + uv** con `uv.lock`, manteniendo las versiones previstas en este plan. |
| P-05 | 2026-12-01 | Cada **importación real completa también las indexaciones pendientes de ejecuciones anteriores**, incluso de tickets no incluidos en el lote actual; los pendientes restantes se informan por separado (`pending_remaining`). |
| P-10 | 2026-12-01 | Si **falla la indexación**, los tickets persistidos se conservan y el job queda `completed_with_errors` con **código de salida 3** (detectable automáticamente). |

### Decisiones abiertas

| ID | Decisión | Recomendación | Alternativas |
|---|---|---|---|
| P-03 | Búsqueda exacta sin índice ANN en el MVP | Exacta (determinista, recall 100 %) | HNSW desde el inicio |
| P-08 | Límites | 10.000 = tickets por lote; añadir 50 MB por fichero | Contar todos los registros (tickets + hijos) |
| P-09 | Entrada de historial con `external_id` existente y contenido distinto | Actualizar en el sitio (fuente autoritativa; no indexada) | Ignorar el cambio; o versionar |
| P-12 | Actualizar `docs/academic-requirements.md` §6 y README/diagrama (Principio VII) | Autorizar su actualización durante implement, con evidencias reales | Mantener la matriz solo en `specs/.../evidence/` hasta el cierre |
| P-13 | Ubicación de evidencias | `specs/001-ticket-import-indexing/evidence/` (versionado); salidas brutas en `reports/` (ignorado) | `docs/evidence/` |
| P-14 | Zona horaria para fechas sin zona | `UTC` (configurable, p. ej. `Europe/Madrid`) | `Europe/Madrid` por defecto |
| P-15 | `LOGFIRE_TOKEN` en `.env` | No usar Logfire en esta feature; decidir la observabilidad (AC-05) en la feature de agentes | Aprobar Logfire como servicio externo (Principio II) |

## Complexity Tracking

No hay violaciones de la constitution que justificar. Las librerías auxiliares (SQLAlchemy, psycopg,
pgvector, Alembic, Pydantic, pydantic-settings, openai, tzdata, FastAPI/uvicorn mínimo; dev: pytest,
ruff, mypy; tooling: uv) están justificadas en [research.md](./research.md) y no introducen nuevas
tecnologías estructurales. Las tensiones con la constitution y los documentos de referencia están
listadas en *Constitution Check* y se resuelven mediante las decisiones P-01…P-15.
