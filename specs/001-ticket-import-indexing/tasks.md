---

description: "Lista de tareas de implementación de la feature 001 — Importación, almacenamiento e indexación de incidencias IT"
---

# Tasks: Importación, almacenamiento e indexación de incidencias IT

**Input**: `specs/001-ticket-import-indexing/` — [spec.md](./spec.md) (incl. 6 aclaraciones de 2026-12-01), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md). Referencias: `.specify/memory/constitution.md` v1.1.0, `docs/academic-requirements.md`, `docs/architecture.md`.

**Revisión**: v2 — incorpora las correcciones del análisis `/speckit-analyze` (I1–I12, M1–M9) y las decisiones aprobadas P-04 y P-11 (2026-12-01). Los IDs de tarea se han renumerado (143 tareas).

**Prerequisites**: plan.md y spec.md aprobados. Constitution §Flujo de desarrollo: ejecutar `/speckit-analyze` antes de `/speckit-implement`.

**Tests**: SOLICITADOS (Constitution VI: cada criterio de aceptación tiene al menos una prueba). Dentro de cada bloque, las pruebas se escriben **antes** que la implementación y deben fallar inicialmente (TDD). No se modifican pruebas existentes para que la implementación pase; las ampliaciones se hacen con **tests nuevos**.

**Organization**: tareas agrupadas por historia de usuario; cada bloque es un incremento verificable y commiteable. La ejecución de la suite del bloque, la revisión del diff y el commit son **criterio de salida del bloque** (no tienen ID propio).

## Formato: `- [ ] T### [P?] [US?] Descripción con ruta de fichero`

- **[P]**: paralelizable con otras tareas `[P]` del mismo grupo (ficheros distintos) una vez cumplidas las dependencias indicadas en la propia tarea.
- **[US#]**: historia de la spec (US1 importar · US2 dry-run · US3 indexación selectiva · US4 búsqueda y recuperación · US5 protección de datos · US6 informe y trazabilidad). Solo en fases de historia.
- **Prioridad**: la de la historia en spec.md (P1 > P2 > P3); Setup/Foundational/Polish son transversales.
- **Trazabilidad**: cada tarea cita FR/SC/IMP/MVP/KB/RA/AC cuando aplica. **Ninguna casilla marcada implica requisito «cumplido»**: un requisito pasa a «cumplido» solo con evidencia ejecutada (T138–T143; Constitution I y VII).
- **Marcador de trazabilidad**: todo test lleva `@pytest.mark.req("FR-…", "SC-…", "IMP-…")` (definido en T027).
- **Citas de modelo de datos**: `data-model.md` + `Entity.field` en las tareas que implementan campos con restricciones; las restricciones no se duplican aquí (fuente canónica: data-model.md).
- **Datasets**: `data/samples/` es la **fuente única** de lotes de prueba y de demostración (sintéticos). Los tests lo leen vía el fixture `samples_dir` (T027); el servicio `test` de Compose monta `./data:/data:ro`. Los lotes pequeños específicos de un test se generan con los builders de T030.

## Path Conventions

Monorepo; este incremento vive en `backend/` (plan.md §Source Code): `backend/src/incident_assistant/…`, `backend/tests/{unit,integration,acceptance,regression,provider}/…`, `backend/scripts/`, `backend/migrations/`, `backend/evals/`, además de `docker-compose.yml`, `.env.example`, `.gitignore`, `data/samples/`, `README.md` en la raíz.

## Decisiones

**Aprobadas (2026-12-01, registradas en plan.md)**: P-01, P-02, P-04 (FastAPI con `/health` básico desde A1), P-06, P-07, P-11 (Python 3.14 + uv con las versiones del plan).

**D-C1 (2026-12-20, cierre de la feature)**: cerrar documentando; ver «Cierre de la feature 001» al final de la Phase 9.

**Abiertas, con valor recomendado aplicado en las tareas; deben cerrarse antes del bloque indicado**:

| Decisión | Tareas afectadas | Cerrar antes de |
|---|---|---|
| P-14 zona horaria (`UTC`) | T011, T047 | A2 (bajo riesgo) |
| P-08 límite de 10.000 = tickets por lote | T048, T054 | B1 |
| P-09 historial con mismo `external_id` y contenido distinto: actualizar en sitio | T067 | B2 |
| P-03 búsqueda exacta sin ANN | T118 | F |
| P-05 importación real completa indexaciones pendientes de ejecuciones anteriores | T095, T100, T106 | E1 |
| P-10 fallo de indexación ⇒ `completed_with_errors` (código 3) | T106, T125, T131 | E2 |
| P-12 actualización de `docs/academic-requirements.md` §6 y diagramas | T139, T143 | H |
| P-13 ubicación de evidencias (`specs/…/evidence/`) | T140, T141 | H |
| P-15 `LOGFIRE_TOKEN` sin uso | T006 | No bloqueante |

**Nota de interpretación de elegibilidad (sin cambio de regla; FR-024 aprobada en Clarify)**: un ticket es elegible si su estado normalizado es `resolved`/`closed` con descripción no vacía **o** tiene una resolución confirmada por técnico; `canceled` nunca lo es por la vía de estado. Por tanto US3-AS7/AS9 y SC-005 («reabiertos y cancelados no recuperables») se verifican sobre tickets **sin** resolución confirmada; los tickets abiertos, reabiertos o cancelados **con** resolución confirmada son elegibles y recuperables. Ambos casos se prueban explícitamente (T037, T099, T111, T102).

## Bloques de implementación (para `/speckit-implement` progresivo)

| Bloque | Tareas | Contenido | Dependencias para ejecutarlo y probarlo |
|---|---|---|---|
| **A1** | T001–T010 | Setup: proyecto, Docker, Compose, `/health` básico | **Ninguna** (no requiere A2, migraciones ni BD migrada) |
| **A2** | T011–T031 | Config, logging, modelos, migración, `/health` con BD, arnés de pruebas | A1 |
| **A3** | T032–T044 | Dominio, elegibilidad, protección de datos, interfaz de proveedor | A1 (independiente de A2; sin BD) |
| **B1** | T045–T056 | US1 — lectores, validación, límites, planificador (+ tests unitarios) | A1 + A3 (unit sin BD) |
| **B2** | T057–T074 | US1 — repositorios, applier, servicio, CLI, datasets, aceptación | A2 + B1 → **MVP demostrable** |
| **C** | T075–T079 | US2 — dry-run | B2 |
| **D** | T080–T086 | US5 — preservación y protección de datos | B2 (independiente de C) |
| **E1** | T087–T095 | US3 — chunker, proveedor OpenAI, factoría, `EmbeddingService` | A2 + A3 + B1 (independiente de B2 salvo pruebas de integración de E2) |
| **E2** | T096–T110 | US3 — integración en la importación, `refresh_ticket`, `index-stats` | B2 + E1 |
| **F** | T111–T123 | US4 — búsqueda y recuperación por ID | E2 (la parte `ResolutionService` T113, T119, T120, T122 solo requiere B2 + T110) |
| **G** | T124–T132 | US6 — jobs, concurrencia, interrupciones, `jobs`/`job` | B2 (T132 requiere el esqueleto `kb_query` de T110) |
| **H** | T133–T143 | Polish: regresión, guardas, eval, README, evidencias | Los bloques que se quieran cerrar |

---

## Phase 1: Setup (infraestructura mínima) — Bloque A1

**Purpose**: esqueleto reproducible en Docker Compose, **sin ninguna dependencia de A2** (sin migraciones, sin tablas, sin BD migrada). Solo librerías aprobadas en plan.md §Technical Context / research.md R-01…R-21.

- [X] T001 Crear `backend/pyproject.toml` (Python `>=3.14,<3.15`, uv; ✅ P-11) con dependencias runtime aprobadas y versiones del plan (SQLAlchemy 2.1, psycopg[binary] 3.3, pgvector 0.5, Alembic 1.20, Pydantic 2.14, pydantic-settings 2.16, openai 3.x, tzdata, FastAPI 0.165, uvicorn), grupo dev (pytest 9, ruff, mypy), configuración de ruff/mypy y marcadores pytest `unit`, `integration`, `acceptance`, `regression`, `provider`, `req` (R-01, R-18). Ninguna otra dependencia (R-22).
- [X] T002 Generar y versionar `backend/uv.lock` con `uv lock` y comprobar que `uv sync --frozen` resuelve en Windows y en la imagen Linux (R-01).
- [X] T003 [P] Crear el esqueleto de paquetes con `__init__.py` en `backend/src/incident_assistant/{db,domain,protection,ingestion,embeddings,retrieval,resolutions,api,cli}/` más `db/models/`, `ingestion/readers/`, `ingestion/repositories/` y `embeddings/providers/` (plan.md §Source Code; Constitution III).
- [X] T004 [P] Crear `backend/Dockerfile` multi-etapa con uv (targets `runtime` y `test`), base `python:3.14-slim-trixie`, copia de `backend/` completo (incluidos `scripts/`, `migrations/`, que pueden estar vacíos en A1), sin scripts `.sh` (R-20).
- [X] T005 Crear `docker-compose.yml` en la raíz con `db` (`pgvector/pgvector:0.8.7-pg18-trixie`, volumen `pgdata:/var/lib/postgresql`, puerto en `127.0.0.1`, healthcheck `pg_isready`), `migrate` (one-shot `alembic upgrade head`, **definido pero no ejecutado en A1**), `api` (`uvicorn incident_assistant.api.app:app`, monta `./data:/data:ro` y `./reports:/reports`, **sin `depends_on: migrate` en A1**) y `test` (perfil `test`, monta `./data:/data:ro` y `./reports:/reports`) — depende de T004 (R-04, R-20; RA-06/MVP-10 parcial).
- [X] T006 [P] Ampliar `.env.example` con las claves de `contracts/configuration.md` **sin valores secretos** (conservar `LOGFIRE_TOKEN=`, sin uso, P-15) y preparar el `.env` local no versionado: añadir las claves que falten (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` con un valor local de desarrollo, `DATABASE_URL`) sin tocar `LOGFIRE_TOKEN` ni versionar el fichero (Constitution V).
- [X] T007 [P] Actualizar `.gitignore`: añadir `reports/` y `data/*` con excepción `!data/samples/` (plan.md §Source Code).
- [X] T008 [P] Crear `backend/alembic.ini`, `backend/migrations/script.py.mako` y `backend/migrations/versions/.gitkeep`. **No** crear `migrations/env.py` todavía: necesita los modelos de A2 (se crea en T020) (R-03).
- [X] T009 [P] Crear `backend/src/incident_assistant/api/app.py` con FastAPI y **solo** `GET /health` básico (`{"status":"ok"}`), **sin** acceso a BD, `Settings` ni migraciones (✅ P-04; la comprobación de BD y revisión se añade en T026). Ningún endpoint de búsqueda, recuperación ni importación (FR-038).
- [X] T010 Verificar el checkpoint A1 (sin A2): `docker compose build`; `docker compose up -d db` (healthy); `docker compose up -d api`; `docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/health').read())"` devuelve `status: ok`; `docker compose run --rm api python -c "import incident_assistant"`. No ejecutar `migrate`. Registrar el resultado en el commit (sin declarar requisitos cumplidos).

**Checkpoint A1**: imagen construida, `db` sano, `api` responde `/health` básico; ninguna migración ni tabla requerida.

---

## Phase 2: Foundational (prerrequisitos bloqueantes) — Bloques A2 y A3

**⚠️ CRÍTICO**: ninguna historia puede comenzar hasta completar esta fase. A2 y A3 son independientes entre sí tras A1.

### A2 — Configuración, logging, modelo de datos, migración y arnés de pruebas

- [X] T011 [P] Implementar `backend/src/incident_assistant/config.py` (`Settings` con pydantic-settings, todas las variables de `contracts/configuration.md`, validación de dimensión coherente con `VECTOR(n)`, secretos fuera de `repr`) (FR-032, FR-033, FR-042; Constitution V; P-14).
- [X] T012 [P] Test unitario `backend/tests/unit/test_config.py`: defaults (top_k 5, 10.000 registros, 50 MB, `UTC`), `OPENAI_API_KEY` exigida solo si se indexa/busca con `openai`, dimensión incoherente ⇒ error sin exponer valores (FR-033, FR-042).
- [X] T013 [P] Implementar `backend/src/incident_assistant/logging_setup.py` (logs JSON a `stderr`, solo ids/códigos/recuentos; nunca texto de tickets) (FR-020, R-17; AC-05 parcial).
- [X] T014 [P] Test unitario `backend/tests/unit/test_logging_setup.py`: el formateador no emite campos de texto libre ni valores marcados como sensibles (FR-020).
- [X] T015 Implementar `backend/src/incident_assistant/db/base.py` y `db/session.py` (engine síncrono `postgresql+psycopg`, `Base` declarativa con `Mapped[...]`, factoría de sesiones, tipo `pgvector.sqlalchemy.Vector`) (R-02; MVP-03 parcial).
- [X] T016 [P] Modelos ORM de `tickets` y `ticket_journal_entries` en `backend/src/incident_assistant/db/models/tickets.py` — depende de T015 — citando `data-model.md` §2.1–§2.2: `tickets.source_system`, `tickets.external_id`, `tickets.short_description`, `tickets.description`, `tickets.summary`, `tickets.source_status`, `tickets.status`, `tickets.category`, `tickets.priority`, `tickets.assignment_group`, `tickets.opened_at`, `tickets.resolved_at`, `tickets.closed_at`, `tickets.source_fingerprint`, `tickets.data_protection_applied`, `tickets.protection_categories`, `tickets.is_search_eligible`, `ticket_journal_entries.external_id`, `ticket_journal_entries.entry_type`, `ticket_journal_entries.author`, `ticket_journal_entries.entry_at`, `ticket_journal_entries.content`, `ticket_journal_entries.content_hash` (FR-006, FR-011, FR-012, FR-015).
- [X] T017 [P] Modelos ORM de `ticket_resolutions` y `ticket_resolution_versions` en `backend/src/incident_assistant/db/models/resolutions.py` — depende de T015 — citando `data-model.md` §2.3–§2.4: `ticket_resolutions.provenance`, `ticket_resolutions.validation_status`, `ticket_resolutions.source_system`, `ticket_resolutions.external_id`, `ticket_resolutions.source_ordinal`, `ticket_resolutions.confirmed_by_user_id`, `ticket_resolutions.confirmed_at`, `ticket_resolution_versions.version_no`, `ticket_resolution_versions.solution_text`, `ticket_resolution_versions.diagnosis`, `ticket_resolution_versions.notes`, `ticket_resolution_versions.resolved_at_source`, `ticket_resolution_versions.resolved_by_source`, `ticket_resolution_versions.source_validation_status`, `ticket_resolution_versions.content_hash`, `ticket_resolution_versions.is_current`, `ticket_resolution_versions.superseded_at`, `ticket_resolution_versions.superseded_by_job_id` (FR-013, FR-014, FR-014a, FR-014b, FR-023).
- [X] T018 [P] Modelos ORM de `index_documents` e `index_chunks` en `backend/src/incident_assistant/db/models/index.py` — depende de T015 — citando `data-model.md` §2.5–§2.6: `index_documents.unit_type`, `index_documents.source_text_hash`, `index_documents.status`, `index_documents.embedding_model`, `index_documents.chunker_version`, `index_documents.chunk_count`, `index_documents.last_error_code`, `index_chunks.unit_type`, `index_chunks.chunk_no`, `index_chunks.content`, `index_chunks.content_hash`, `index_chunks.embedding`, `index_chunks.embedding_model` (FR-015, FR-025; MVP-04).
- [X] T019 [P] Modelos ORM de `ingestion_jobs` e `ingestion_job_issues` en `backend/src/incident_assistant/db/models/jobs.py` — depende de T015 — citando `data-model.md` §2.7–§2.8: `ingestion_jobs.status`, `ingestion_jobs.inputs`, `ingestion_jobs.counts_detail`, `ingestion_jobs.duration_ms`, `ingestion_jobs.fatal_error_code`, `ingestion_job_issues.severity`, `ingestion_job_issues.code`, `ingestion_job_issues.entity`, `ingestion_job_issues.file_role`, `ingestion_job_issues.position`, `ingestion_job_issues.source_key`, `ingestion_job_issues.field`, `ingestion_job_issues.message` (FR-040; IMP-07).
- [X] T020 Crear `backend/migrations/env.py` (URL desde `DATABASE_URL`, `target_metadata` de `incident_assistant.db`) — depende de T015–T019 (R-03).
- [X] T021 Migración `backend/migrations/versions/0001_ticket_import_indexing.py` — parte 1: `CREATE EXTENSION vector`, tablas `tickets` y `ticket_journal_entries` con `CHECK`, `UNIQUE` (incl. índices únicos parciales) y FK `RESTRICT`, según `data-model.md` §2.1–§2.2 (`tickets.status`, `tickets.description`, `ticket_journal_entries.entry_type`) — depende de T020 (FR-006, FR-010, FR-012).
- [X] T022 Migración 0001 — parte 2: `ticket_resolutions` y `ticket_resolution_versions` con el `CHECK` provenance↔validation_status, únicos parciales de identidad y de versión vigente, según `data-model.md` §2.3–§2.4 (`ticket_resolutions.provenance`, `ticket_resolutions.validation_status`, `ticket_resolution_versions.is_current`) — depende de T021 (FR-014, FR-014b, FR-023; KB-03).
- [X] T023 Migración 0001 — parte 3: `index_documents` e `index_chunks` con `CHECK (unit_type IN ('description','summary'))`, `UNIQUE (ticket_id, unit_type)`, `VECTOR(1536)` sin índice ANN y FK `CASCADE` solo en derivados, según `data-model.md` §2.5–§2.6 (`index_documents.unit_type`, `index_chunks.unit_type`, `index_chunks.embedding`) — depende de T022 (FR-025, FR-026; MVP-04; P-02, P-03).
- [X] T024 Migración 0001 — parte 4: `ingestion_jobs` e `ingestion_job_issues` y `downgrade()` completo, según `data-model.md` §2.7–§2.8 (`ingestion_jobs.status`, `ingestion_job_issues.severity`) — depende de T023 (FR-040).
- [X] T025 Actualizar `docker-compose.yml`: `api` pasa a depender de `migrate` con `condition: service_completed_successfully` (estado final de plan.md §Compose) — depende de T024 (RA-06/MVP-10 parcial).
- [X] T026 Ampliar `backend/src/incident_assistant/api/app.py` con `health_status(engine)`: conexión a BD y revisión de migración frente al `head` de Alembic; `GET /health` lo usa y sigue sin exponer datos de tickets — depende de T015, T024 (✅ P-04; FR-038).
- [X] T027 Crear `backend/tests/conftest.py`: fixture de sesión (no autouse) que crea la BD temporal `ia_test_<uuid>` en el servidor de Compose, aplica Alembic y la elimina al final; `TRUNCATE … RESTART IDENTITY CASCADE` entre tests; fixture `samples_dir` (`/data/samples` en contenedor, `../data/samples` local); marcador `req` y plugin que genera `reports/traceability.json` (requisito → tests → resultado) junto a `--junitxml`. Los tests unitarios no deben requerir BD (R-18; Constitution VI y VII).
- [X] T028 [P] Crear `backend/tests/support/fake_embedding_provider.py`: proveedor determinista (hashing de tokens, dimensión 1536) que registra instanciaciones, llamadas, lotes y **textos recibidos**, con fallos inyectables (`Unavailable`/`Rejected`). Vive solo en `tests/`, no es seleccionable por configuración y **no es evidencia de RAG real** (Constitution IV; FR-004, FR-029, SC-001).
- [X] T029 [P] Crear `backend/tests/support/db_snapshot.py`: snapshot de todas las tablas y valores de secuencias para igualdad exacta antes/después (SC-003).
- [X] T030 [P] Crear `backend/tests/support/builders.py`: builders de lotes JSON/CSV equivalentes para tests puntuales, de tickets en cada estado, de PII/secretos **ficticios**, siembra de resoluciones `technician_confirmed` y tabla sintética de «decisiones» con FK a `tickets` solo en la BD de prueba (P-07; FR-022, SC-007; casos de elegibilidad con/sin resolución confirmada).
- [X] T031 Test de integración `backend/tests/integration/test_migrations.py` sobre PostgreSQL+pgvector reales: `upgrade head` idempotente, `downgrade`, violaciones esperadas de `CHECK`/`UNIQUE` (importada como `technician_confirmed`, `unit_type` ajeno a descripción/resumen, dos versiones vigentes, clave de origen duplicada, `description` vacía) citando `data-model.md` `ticket_resolutions.provenance`, `index_chunks.unit_type`, `ticket_resolution_versions.is_current`, `tickets.description`; y `health_status(engine)` con BD migrada y sin migrar (FR-006, FR-023, FR-025; MVP-03, MVP-04).

**Checkpoint A2** (criterio de salida): `docker compose run --rm migrate` y `docker compose up -d api` funcionan; `/health` informa BD y revisión; `pytest -m "unit or integration"` de A2 en verde; `ruff`/`mypy` limpios.

### A3 — Dominio, protección de datos e interfaz de proveedor (sin BD)

- [X] T032 [P] Implementar `backend/src/incident_assistant/domain/enums.py` y `domain/status_mapping.py` (conjunto cerrado `new, in_progress, on_hold, resolved, closed, canceled`; correspondencia insensible a mayúsculas/acentos de research R-08; desconocido ⇒ `unknown_status`), citando `data-model.md` `tickets.status` y `tickets.source_status` (FR-016; supuesto de estados normalizados).
- [X] T033 [P] Test unitario `backend/tests/unit/domain/test_status_mapping.py`: toda la tabla de R-08 (texto y códigos `1,2,3,6,7,8`), acentos, espacios y estado no reconocido (FR-016, FR-017).
- [X] T034 [P] Implementar `backend/src/incident_assistant/domain/fingerprints.py`: canonicalización (NFC, `\r\n`→`\n`, trim, vacío→`NULL`, fechas UTC ISO-8601) y SHA-256, citando `data-model.md` `tickets.source_fingerprint`, `ticket_journal_entries.content_hash`, `ticket_resolution_versions.content_hash`, `index_documents.source_text_hash` (FR-008, FR-029; R-10).
- [X] T035 [P] Test unitario `backend/tests/unit/domain/test_fingerprints.py`: estabilidad ante CRLF/espacios/vacíos, sensibilidad a cambios reales, determinismo (FR-008, FR-009).
- [X] T036 [P] Implementar `backend/src/incident_assistant/domain/eligibility.py` (`EligibilityPolicy.is_eligible(status, description, has_technician_confirmed_resolution)`: `(resolved|closed ∧ descripción no vacía) ∨ resolución confirmada`; `canceled` nunca por la vía de estado; regla aprobada en Clarify, sin cambios) (FR-024; KB-04, IMP-05).
- [X] T037 [P] Test unitario `backend/tests/unit/domain/test_eligibility.py`: matriz completa estado (`new`/`in_progress`/`on_hold` = abierto, reabierto = `in_progress` tras haber estado resuelto, `canceled`, `resolved`, `closed`) × descripción vacía × resolución confirmada (con/sin); abiertos, reabiertos y cancelados **sin** confirmada ⇒ no elegibles; **con** confirmada ⇒ elegibles; tener resolución importada no es requisito (FR-024).
- [X] T038 [P] Implementar detectores de **secretos** en `backend/src/incident_assistant/protection/secrets.py` (contraseñas, API keys/tokens, Bearer, JWT, claves privadas PEM, prefijos conocidos, cadenas de conexión con credenciales; marcador `[SECRET:<categoría>]`) (FR-019; P-06, R-09).
- [X] T039 [P] Test unitario `backend/tests/unit/protection/test_secrets.py`: positivos y **negativos** por categoría (p. ej. «clave: reiniciar» no se enmascara sin contexto), hallazgos sin valor (FR-019, FR-020; riesgo R4).
- [X] T040 [P] Implementar detectores de **datos personales** en `backend/src/incident_assistant/protection/pii.py` (correo, teléfono E.164 y español, DNI/NIE con letra, IBAN mod-97, tarjeta Luhn; marcadores `[EMAIL]`, `[PHONE]`, `[NATIONAL_ID]`, `[IBAN]`, `[CARD]`; IPs/hosts/rutas no tratados; nombres de personas no anonimizados — limitación P-06) (FR-019a).
- [X] T041 [P] Test unitario `backend/tests/unit/protection/test_pii.py`: validadores (letra DNI, mod-97, Luhn), falsos positivos, IPs/hostnames/rutas conservados (FR-019a).
- [X] T042 Implementar `backend/src/incident_assistant/protection/protector.py` (`DataProtector.mask_secrets` y `anonymize_for_external`, `ProtectedText`, `ProtectionFinding` sin valores) — depende de T038 y T040 (FR-019, FR-019a, FR-020; Constitution V).
- [X] T043 Test unitario `backend/tests/unit/protection/test_protector.py`: determinismo, idempotencia `f(f(x)) == f(x)`, marcadores no re-detectados, `mask_secrets` conserva PII mientras `anonymize_for_external` elimina PII y secretos, hallazgos con categoría y nº de ocurrencias nunca con el valor (FR-019, FR-019a, FR-020; SC-008 parcial).
- [X] T044 [P] Implementar `backend/src/incident_assistant/embeddings/providers/base.py`: `EmbeddingProvider` (Protocol), `EmbeddingBatch`, `EmbeddingProviderError/Unavailable/Rejected` según `contracts/service-interfaces.md` §1 (FR-032; MVP-12).

**Checkpoint A3** (criterio de salida): tests unitarios de dominio y protección en verde sin BD; `ruff`/`mypy` limpios.

---

## Phase 3: User Story 1 — Importar un lote de incidencias de forma idempotente (Priority: P1) 🎯 MVP — Bloques B1 y B2

**Goal**: CLI `import_tickets.py` que importa CSV/JSON, valida por registro, hace upsert idempotente por clave de origen y emite informe (sin indexación ni dry-run; llegan en US3 y US2).

**Independent Test**: importar fichero inicial → recuentos e informe; reimportar → 0 cambios; lote incremental → creados/actualizados esperados (US1-AS1…AS7; SC-001, SC-002, SC-004).

### B1 — Lectura, validación y planificación (tests unitarios primero)

- [X] T045 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_json_reader.py`: lote JSON anidado válido, errores estructurales fatales (JSON no parseable, raíz no objeto, `schema_version` ausente/distinto, `tickets` vacío) y `source_ordinal` por orden de `resolutions` (FR-002, FR-017b, FR-014a; IMP-01, IMP-04).
- [X] T046 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_csv_reader.py`: tres ficheros enlazados por clave, BOM, `--encoding`/`--delimiter`, cabecera obligatoria, columnas obligatorias ausentes ⇒ `missing_required_columns`, solo historial/resoluciones válido, fórmulas `=CMD(...)` como texto literal (FR-002, FR-002a, FR-017b, FR-021).
- [X] T047 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_validation.py`: campos obligatorios, longitudes, fechas ISO y `YYYY-MM-DD HH:MM:SS` con `IMPORT_DEFAULT_TIMEZONE` (P-14), `unknown_status`, `unknown_field` (una advertencia por fichero/campo), clave duplicada ⇒ todas rechazadas (FR-017a), hijo huérfano (FR-002b), ticket rechazado arrastra hijos (`parent_ticket_rejected`), hijo inválido rechazado individualmente, mensajes sin valores del registro (FR-016, FR-017, FR-017a, FR-020; IMP-04).
- [X] T048 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_limits.py`: lote que supera 10.000 tickets ⇒ `batch_too_large`; fichero > 50 MB ⇒ `file_too_large`; ambos antes de procesar y configurables (FR-042; P-08).
- [X] T049 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_planner.py` con un doble en memoria del puerto `StoredStateReader`: `create`/`update`/`unchanged`, historial nuevo sin duplicar (ID externo o ticket+fecha+contenido), resolución importada nueva/nueva versión/sin cambios/ausente no se elimina, elegibilidad resultante usando `has_technician_confirmed` del puerto (FR-007, FR-008, FR-010, FR-012, FR-014a, FR-014b, FR-024).
- [X] T050 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/records.py`: modelos Pydantic `TicketRecord`, `HistoryRecord`, `ResolutionRecord` (obligatorios/opcionales de FR-002a; errores traducidos a códigos **sin el valor de entrada**), citando `data-model.md` §3 y `tickets.source_system`, `tickets.external_id`, `tickets.short_description`, `tickets.description`, `tickets.status`, `ticket_journal_entries.entry_type`, `ticket_journal_entries.entry_at`, `ticket_journal_entries.content`, `ticket_resolution_versions.solution_text` (FR-002a, FR-016, FR-020; R-05).
- [X] T051 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/readers/base.py`: protocolo `BatchReader`, `RawBatch`, errores estructurales con códigos del catálogo de `contracts/cli-import-tickets.md` (FR-017b; Constitution V: fuente sustituible).
- [X] T052 [US1] Implementar `backend/src/incident_assistant/ingestion/readers/json_reader.py` (`JsonBatchReader`) según `contracts/batch-file-format.md` y `ticket-batch.schema.json` — depende de T051 (FR-002, FR-014a; IMP-01).
- [X] T053 [US1] Implementar `backend/src/incident_assistant/ingestion/readers/csv_reader.py` (`CsvBatchReader`, hasta 3 ficheros, `utf-8-sig`, delimitador y codificación configurables, contenido como texto literal) — depende de T051 (FR-002, FR-002b, FR-021; IMP-01).
- [X] T054 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/limits.py`: tope de tickets por lote (10.000) y de tamaño de fichero (50 MB) antes de procesar (`batch_too_large`, `file_too_large`) (FR-042; P-08).
- [X] T055 [US1] Implementar `backend/src/incident_assistant/ingestion/validation.py`: validación por registro con `records.py`, normalización de estado/fechas, **enmascarado de secretos** de todos los campos de texto libre con `DataProtector.mask_secrets`, duplicados de clave, huérfanos, arrastre de rechazos, advertencias `secret_masked`/`unknown_field` — depende de T032, T042, T050, T052, T053, T054 (FR-016, FR-017, FR-017a, FR-019, FR-002b; IMP-04).
- [X] T056 [US1] Implementar `backend/src/incident_assistant/ingestion/planner.py` (`ImportPlanner`, sin escrituras): define el puerto `StoredStateReader` (estado almacenado del ticket, historial, resoluciones y `has_technician_confirmed(ticket_id)`), usa huellas y `EligibilityPolicy`, y marca `data_protection_applied` y `protection_categories` de `tickets` — depende de T034, T036, T055 (FR-007, FR-008, FR-012, FR-014b, FR-019, FR-024; R-10).

### B2 — Persistencia, servicio, CLI, datasets y aceptación

- [X] T057 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_report.py`: `ImportReport` valida contra `contracts/import-report.schema.json` y no contiene textos de tickets (FR-039, FR-020).
- [X] T058 [P] [US1] Test unitario `backend/tests/unit/cli/test_import_tickets_args.py`: opciones de `contracts/cli-import-tickets.md` implementadas en US1 (`--file`, `--history-file`, `--resolutions-file`, `--format`, `--source-system`, `--encoding`, `--delimiter`, `--max-records`, `--output`, `--report-file`, `-v`), error de uso ⇒ código 2, `--history-file` con JSON ⇒ error de uso, mapeo de estado de ejecución a códigos 0/1/3 (FR-001, FR-003, FR-041 parcial).
- [X] T059 [P] [US1] Test de integración `backend/tests/integration/test_upsert_identity.py` (PG real): identidad interna conservada en updates (FR-007), «omitido» sin escrituras comparando snapshot (FR-008), reimportación N veces deja mismos recuentos (FR-009, SC-001), ausencia en lote posterior no elimina (FR-010), historial sin duplicados entre lotes (FR-012), reimportación del lote mixto vuelve a rechazar los mismos registros con los mismos motivos (SC-001).
- [X] T060 [P] [US1] Test de integración `backend/tests/integration/test_resolution_versioning.py` (PG real): resolución importada con `external_id` y por `source_ordinal`; cambio de contenido ⇒ nueva versión vigente + anterior con `superseded_at`/`superseded_by_job_id`; sin cambios ⇒ sin versión; ticket cuenta como actualizado (FR-013, FR-014a, FR-014b; IMP-03; US1-AS7).
- [X] T061 [P] [US1] Test de integración `backend/tests/integration/test_partial_failure.py` (PG real): fallo inyectado en el applier a mitad del lote ⇒ tickets anteriores confirmados, ticket afectado sin escrituras parciales (`persistence_error`), resto continúa (FR-017, FR-018; US6-AS3 parcial).
- [X] T062 [P] [US1] Crear `data/samples/tickets-initial.json` y `tickets-initial.csv` + `history-initial.csv` + `resolutions-initial.csv` (mismo contenido lógico, ficticio; tickets resueltos/cerrados, abiertos y cancelados) y `data/samples/README.md` con procedencia sintética y recuentos esperados (SC-002, SC-012; RA-08 no cubierto).
- [X] T063 [P] [US1] Crear `data/samples/incremental/{tickets,history,resolutions}.csv` (M nuevos, K modificados, un reabierto, un resuelto sin cambio de texto, una resolución modificada, un cambio solo de estado `resolved`→`closed`/prioridad, un cambio de descripción) y documentar recuentos esperados en `data/samples/README.md` (US1-AS4, AS6, AS7; US3-AS3…AS8).
- [X] T064 [P] [US1] Crear `data/samples/tickets-mixed-invalid.csv` con registros inválidos (estado desconocido, clave duplicada, sin descripción, campo extra) y secretos/PII **ficticios** (US1-AS5; US5-AS4; SC-004, SC-008).
- [X] T065 [US1] Test de aceptación `backend/tests/acceptance/test_us1_import.py`: un test por escenario US1-AS1…US1-AS7 vía `main(argv)` de la CLI contra PG real, equivalencia CSV⇄JSON (AS2), SC-001, SC-002 y SC-004 (100 % de inválidos rechazados con posición/clave, campo y motivo; 100 % de válidos persistidos) — depende de T062–T064.
- [X] T066 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/tickets.py` (upsert por `UNIQUE (source_system, external_id)`, lectura de estado almacenado, `is_search_eligible`/`eligibility_changed_at`) como implementación de `StoredStateReader` (FR-006, FR-007, FR-024).
- [X] T067 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/journal.py` (identidad por `external_id` o ticket+`entry_at`+`content_hash`; actualización en sitio con mismo `external_id`, P-09) (FR-012).
- [X] T068 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/resolutions.py`: escritura solo de filas `provenance='imported'`, versionado con una única vigente, y lectura `has_technician_confirmed(ticket_id)` (solo lectura); **nunca** actualiza ni borra `technician_confirmed` (FR-013, FR-014, FR-014a, FR-014b, FR-022, FR-023, FR-024).
- [X] T069 [US1] Implementar `backend/src/incident_assistant/ingestion/applier.py` (`ImportApplier`): una transacción por ticket (ticket + historial + resoluciones + elegibilidad), error de persistencia ⇒ rechazo `persistence_error` sin afectar al resto, error de conexión ⇒ fatal; escrituras limitadas al conjunto permitido de data-model §5 — depende de T056, T066–T068 (FR-018, FR-017, FR-022; R-11).
- [X] T070 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/report.py` (`ImportReport` conforme a `contracts/import-report.schema.json`: leídos, creados, actualizados, omitidos, rechazados, advertencias; sin valores) (FR-039, FR-020; IMP-07 parcial).
- [X] T071 [US1] Implementar `backend/src/incident_assistant/ingestion/jobs.py` mínimo (crear `ingestion_jobs` en `running`, cerrar con estado y recuentos, persistir `ingestion_job_issues`; solo ejecuciones reales) (FR-040; IMP-07).
- [X] T072 [US1] Implementar `backend/src/incident_assistant/ingestion/service.py` (`IngestionService.run(ImportRequest)`: lee → valida → planifica → aplica → informe; sin indexación ni dry-run todavía; errores de datos reflejados en el informe, no excepciones) — depende de T069–T071 (FR-003, FR-005, FR-039; IMP-02).
- [X] T073 [US1] Implementar `backend/src/incident_assistant/bootstrap.py` (`AppDependencies`, `build_dependencies(settings)`) para inyección en CLIs y tests (`main(argv, deps=None)`) — depende de T011, T015, T042, T072 (`contracts/service-interfaces.md` §8).
- [X] T074 [US1] Implementar `backend/src/incident_assistant/cli/import_tickets.py`, `cli/render.py` (salida `text`/`json`, `--report-file`) y el wrapper `backend/scripts/import_tickets.py` con las opciones de T058 y el mapeo de estado a código de salida 0/1/3 (el 4 y el 130 llegan en T131); la importación **no** se expone como tool ni como endpoint (FR-001, FR-003, FR-005, FR-039, FR-041 parcial; IMP-01, IMP-02, MVP-14).

**Checkpoint US1 (MVP)** (criterio de salida): T045–T065 en verde; `docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json` crea los N tickets y su reimportación da 0 cambios; sin indexación ni dry-run aún.

---

## Phase 4: User Story 2 — Validar un lote sin modificar datos (dry-run) (Priority: P1) — Bloque C

**Goal**: `--dry-run` produce el mismo informe que la importación real, sin persistir nada ni invocar el proveedor.

**Independent Test**: snapshot completo de BD antes/después (idéntico) y recuentos iguales a la importación real posterior (SC-003; US2-AS1…AS3).

- [X] T075 [P] [US2] Test de integración `backend/tests/integration/test_dry_run_snapshot.py` (PG real): snapshot de tablas y secuencias idéntico tras dry-run sobre lote mixto; sin `ingestion_jobs`; sin consumo de secuencias; aserción de **0 instanciaciones del proveedor** (se cumple trivialmente hasta T108, que la hace efectiva) (FR-004, SC-003; IMP-01).
- [X] T076 [P] [US2] Test de integración `backend/tests/integration/test_dry_run_parity.py` (PG real): recuentos y errores por registro del dry-run == importación real posterior sin cambios intermedios (US2-AS2; SC-003). La paridad de contadores de indexación se añade en T107 con un test nuevo.
- [X] T077 [US2] Test de aceptación `backend/tests/acceptance/test_us2_dry_run.py`: US2-AS1, AS2 y AS3 (fichero ilegible, formato no soportado o vacío ⇒ error identificable, estado `failed`, exit code 1, BD intacta, en ambos modos) (FR-004, FR-017b, FR-041; IMP-01).
- [X] T078 [US2] Implementar la ruta dry-run en `backend/src/incident_assistant/ingestion/service.py`: solo planificar; sin lock, sin job, sin transacciones de escritura, sin construir el proveedor; informe `mode=dry_run` — depende de T075 (FR-004; R-10).
- [X] T079 [US2] Añadir la opción `--dry-run` y su cableado a `backend/src/incident_assistant/cli/import_tickets.py` (el mapeo de códigos de salida ya existe desde T074) con casos **nuevos** en `backend/tests/unit/cli/test_import_tickets_args.py` (FR-004, FR-041; IMP-01).

**Checkpoint US2** (criterio de salida): T075–T077 en verde. El escenario A del quickstart (que usa `kb_query jobs` e `index-stats`) se ejecuta completo en T140.

---

## Phase 5: User Story 5 — Proteger datos humanos locales y datos sensibles durante la carga (Priority: P1) — Bloque D

**Goal**: verificar que la importación nunca toca datos humanos locales ni degrada procedencia, y que secretos/PII se tratan según FR-019/FR-019a. (La comprobación del texto indexado/enviado al proveedor, parte de US5-AS4, está en T101 tras US3.) Las correcciones de fallos se hacen en la tarea que originó el defecto (T066–T069, T055), no en tareas condicionales.

**Independent Test**: almacén con resoluciones confirmadas y tabla sintética de decisiones; reimportar con contenido distinto ⇒ idénticos (SC-007); lote con PII/secretos ficticios ⇒ 0 secretos almacenados, PII local conservada, informe/logs limpios (SC-008 parcial).

- [X] T080 [P] [US5] Test de integración `backend/tests/integration/test_write_set_guard.py`: listener SQLAlchemy que falla si la importación emite escrituras fuera de `tickets`, `ticket_journal_entries`, `ticket_resolutions` (`imported`), `ticket_resolution_versions` (de importadas), `index_documents`, `index_chunks`, `ingestion_jobs`, `ingestion_job_issues` (data-model §5; ✅ P-07; FR-022).
- [X] T081 [P] [US5] Test de integración `backend/tests/integration/test_human_data_preservation.py`: resoluciones `technician_confirmed` sembradas + tabla sintética de decisiones idénticas tras reimportar tickets con contenido distinto, incluida una resolución importada diferente que se almacena aparte con procedencia `imported` (FR-022; SC-007; US5-AS1, AS2; IMP-06, KB-03).
- [X] T082 [P] [US5] Test de integración `backend/tests/integration/test_provenance_guard.py`: texto marcado como sugerencia de IA o `source_validation_status` «confirmed/approved» se guarda como `imported`/`not_validated_by_technician`; insertar una importada como confirmada ⇒ violación de `CHECK` (FR-014, FR-023; US5-AS3; IMP-06) citando `data-model.md` `ticket_resolutions.provenance`, `ticket_resolutions.validation_status`.
- [X] T083 [P] [US5] Test de integración `backend/tests/integration/test_sensitive_data_storage.py`: con el dataset de T064, **ningún secreto** en ninguna columna de texto de `tickets`, `ticket_journal_entries` y `ticket_resolution_versions`; PII conservada en el texto original local; `data_protection_applied` y `protection_categories` solo con categorías (FR-019, FR-019a; SC-008 parcial) citando `data-model.md` `tickets.data_protection_applied`, `tickets.protection_categories`.
- [X] T084 [P] [US5] Test de integración `backend/tests/integration/test_report_and_logs_sanitized.py`: informe JSON, `ingestion_job_issues` y logs capturados (`caplog`) sin textos de tickets, PII ni secretos; advertencias con clave/campo/categoría (FR-020; AC-05 parcial; SC-008 parcial) citando `data-model.md` `ingestion_job_issues.message`.
- [X] T085 [P] [US5] Test de integración `backend/tests/integration/test_untrusted_content.py`: instrucciones, comandos y fórmulas CSV se almacenan literalmente y no alteran el comportamiento (FR-021; US5-AS5; MVP-11, AC-06 parcial).
- [X] T086 [US5] Test de aceptación `backend/tests/acceptance/test_us5_data_protection.py`: US5-AS1, AS2, AS3, AS5 y la parte de almacenamiento/informe/logs de AS4 (SC-007, SC-008 parcial). La parte de índice/proveedor de AS4 se verifica en T101 y se referencia desde T104.

**Checkpoint US5** (criterio de salida): T080–T086 en verde; datos humanos locales y procedencia protegidos por pruebas.

---

## Phase 6: User Story 3 — Indexar selectivamente los antecedentes históricos elegibles (Priority: P2) — Bloques E1 y E2

**Goal**: indexar solo `description` y `summary` de tickets elegibles, solo si falta o cambia el texto; la pérdida de elegibilidad conserva pero excluye; fallos del proveedor dejan pendiente.

**Independent Test**: lote con elegibles/abiertos/cancelados; inspeccionar unidades; reimportar con cambios no indexables (0 llamadas) y con descripción modificada (solo esa unidad) (SC-005, SC-006; US3-AS1…AS10).

### E1 — Chunker, proveedor, repositorio y servicio

- [X] T087 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_chunker.py`: ≤ `CHUNK_MAX_CHARS` ⇒ 1 unidad; largo ⇒ cortes párrafo→línea→frase→espacio→duro con solapamiento 200; sin fragmentos vacíos; determinista; `version="v1"` (FR-028; RA-03 parcial; R-13).
- [X] T088 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_openai_provider.py` con el cliente del SDK sustituido (solo unit): lotes de 64, validación de dimensión 1536/no nulos, mapeo de errores a `Unavailable`/`Rejected`, `embed_query` separado, sin texto en logs (FR-032, FR-020; MVP-12).
- [X] T089 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_factory.py`: `none` ⇒ `None`; `openai` sin `OPENAI_API_KEY` ⇒ error explícito sin exponer valores (FR-032).
- [X] T090 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_embedding_plan.py`: `plan_ticket` puro (elegible/no elegible, unidades faltantes, hash distinto, cambio de modelo/chunker, texto vacío tras protección, ticket no elegible con texto cambiado ⇒ chunks a borrar y unidad `pending` sin llamada) (FR-024, FR-029, FR-030).
- [X] T091 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/chunker.py` (`Chunker`, `version="v1"`, parámetros de `Settings`) (FR-028; R-13).
- [X] T092 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/providers/openai_provider.py` (SDK `openai`, `text-embedding-3-small`, 1536 dims, lotes de `EMBEDDING_BATCH_SIZE`, timeout y reintentos, uso `requests`/`input_tokens`, sin loguear texto) (FR-032; P-01, P-02; Constitution IV).
- [X] T093 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/providers/factory.py` (`build_embedding_provider`; `None` si `EMBEDDING_PROVIDER=none`) (FR-032; MVP-12).
- [X] T094 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/repository.py` (CRUD de `index_documents`/`index_chunks`, sustitución atómica por unidad, consultas de pendientes/fallidas, filtro por modelo activo), citando `data-model.md` `index_documents.status`, `index_documents.source_text_hash`, `index_documents.chunk_count`, `index_chunks.chunk_no` (FR-030, FR-031; FR-015).
- [X] T095 [US3] Implementar `backend/src/incident_assistant/embeddings/service.py` (`EmbeddingService.plan_ticket`, `sync_tickets`, `sync_pending`; texto enviado = `anonymize_for_external`; llamadas solo si falta/`source_text_hash` distinto/cambio de modelo o chunker; corta ante `Unavailable`; con el ticket no elegible borra chunks obsoletos y deja `pending` sin llamar al proveedor) — depende de T091–T094 (FR-024–FR-031, FR-019a, FR-032; IMP-05; RA-03 parcial; P-05).

### E2 — Integración en la importación y verificación

- [X] T096 [P] [US3] Test de integración `backend/tests/integration/test_indexing_selective.py` (PG real + proveedor falso): solo elegibles indexados; solo `unit_type` `description`/`summary`; cancelado sin confirmada nunca; abiertos sin indexar; 0 unidades de soluciones/diagnósticos/notas/historial/`short_description` (FR-024–FR-027; SC-005; MVP-04) citando `data-model.md` `index_documents.unit_type`, `index_chunks.unit_type`.
- [X] T097 [P] [US3] Test de integración `backend/tests/integration/test_indexing_no_reindex.py` (PG real): sobre un ticket elegible ya indexado, cambios solo en prioridad/categoría/equipo/historial/resolución y de estado **que preservan la elegibilidad** (`resolved`↔`closed`) ⇒ 0 llamadas y 0 unidades regeneradas; reimportación sin cambios ⇒ 0 llamadas (FR-029; SC-001; SC-006; US3-AS3).
- [X] T098 [P] [US3] Test de integración `backend/tests/integration/test_indexing_text_change.py` (PG real): sobre un ticket **elegible**, cambiar `description` regenera solo sus unidades, `summary` intacto, sin chunks obsoletos ni duplicados, sustitución atómica; `summary` vacío ⇒ solo descripción (FR-028, FR-030; SC-006; US3-AS4, AS5) citando `data-model.md` `index_documents.source_text_hash`, `index_documents.chunk_count`, `index_chunks.chunk_no`.
- [X] T099 [P] [US3] Test de integración `backend/tests/integration/test_eligibility_transitions.py` (PG real; única fuente de las **transiciones de elegibilidad**): casos separados (1) no elegible→elegible por pasar a resuelto/cerrado ⇒ se indexa (AS6); (2) reabierto **sin** resolución confirmada sin cambio de texto ⇒ chunks conservados, no recuperables, 0 llamadas (AS7); (3) reabierto con cambio de texto ⇒ chunks de ese texto borrados, unidad `pending`, 0 llamadas; (4) vuelve a resolverse sin cambio ⇒ reactivado sin recalcular, con cambio ⇒ solo el texto cambiado (AS8); (5) cancelado sin confirmada ⇒ nunca indexado (AS9); (6) abierto, reabierto y cancelado **con** resolución confirmada sembrada ⇒ elegibles, indexados y recuperables, sin que ninguna transición los excluya (FR-024, FR-024a, FR-025; SC-005).
- [X] T100 [P] [US3] Test de integración `backend/tests/integration/test_indexing_failures.py` (PG real): fallo `Unavailable` a mitad de lote ⇒ ticket persistido, unidad `pending`/`failed`, deja de reintentar en la ejecución, la siguiente importación la completa (incluida la de tickets no incluidos en el lote, informada como `pending_remaining`, P-05); `Rejected` no se reintenta; texto vacío tras protección ⇒ `empty` + advertencia `indexable_text_empty_after_protection` (FR-031, FR-020; US3-AS10) citando `data-model.md` `index_documents.status`, `index_documents.last_error_code`.
- [X] T101 [P] [US3] Test de integración `backend/tests/integration/test_index_text_protection.py`: textos **recibidos por el proveedor falso** y `index_chunks.content` no contienen PII ni secretos del dataset de T064 mientras el texto original local conserva la PII; extractos del texto protegido (FR-019a, FR-020; SC-008). **Completa US5-AS4** (parte de índice/proveedor).
- [X] T102 [P] [US3] Test de integración `backend/tests/integration/test_refresh_ticket.py` (PG real): `IngestionService.refresh_ticket(ticket_id)` tras sembrar una resolución `technician_confirmed` en un ticket abierto/reabierto/cancelado ⇒ pasa a elegible y se indexa solo si falta o cambió el texto; sin resolución confirmada ⇒ sigue no elegible; sin cambio de texto ⇒ 0 llamadas (FR-024, FR-029; KB-04; contrato de MVP-13).
- [X] T103 [P] [US3] Test de integración `backend/tests/integration/test_index_stats.py` para `kb_query index-stats` (conteos exactos tras el dataset de referencia, 0 tickets nunca elegibles con chunks, salida sin texto) (SC-005; FR-020).
- [X] T104 [US3] Test de aceptación `backend/tests/acceptance/test_us3_indexing.py`: un test por US3-AS1…AS10, SC-005 y SC-006 vía `main(argv)`, y referencia/ejecución del caso de US5-AS4 de T101 (SC-008) — depende de T062, T063, T064.
- [X] T105 [US3] Integrar el índice en `backend/src/incident_assistant/ingestion/applier.py`: si cambia un texto indexable, borrar chunks de esa unidad y dejar `pending` en la misma transacción; recalcular `is_search_eligible`/`eligibility_changed_at`; crear `index_documents` solo cuando el ticket es o ha sido elegible — depende de T095 (FR-024a, FR-029, FR-030).
- [X] T106 [US3] Añadir el paso de indexación a `backend/src/incident_assistant/ingestion/service.py` (`sync_tickets` + `sync_pending`, contadores `tickets_indexed`, `index_failures`, `pending_remaining`, uso del proveedor, cambios de elegibilidad), reflejarlo en `ingestion/report.py` e `ingestion/jobs.py`, y añadir `--no-index` a `cli/import_tickets.py` con casos **nuevos** en `test_import_tickets_args.py` (FR-031, FR-039, FR-040; P-05, P-10).
- [X] T107 [US3] Ampliar el planificador y el dry-run con la predicción `would_index` vía `EmbeddingService.plan_ticket` (sin construir el proveedor) y **añadir** un test nuevo de paridad de contadores de indexación dry-run vs real en `backend/tests/integration/test_dry_run_parity_indexing.py` (FR-004, SC-003; quickstart A).
- [X] T108 [US3] Registrar el proveedor en `backend/src/incident_assistant/bootstrap.py` con construcción perezosa (nunca en dry-run ni con `--no-index`); a partir de aquí la aserción de 0 instanciaciones de T075 es efectiva (FR-004, FR-032).
- [X] T109 [US3] Implementar `IngestionService.refresh_ticket(ticket_id)` en `backend/src/incident_assistant/ingestion/service.py`: recalcula elegibilidad con `EligibilityPolicy` y delega la indexación selectiva en `EmbeddingService` (`contracts/service-interfaces.md` §4; Flujo D de `docs/architecture.md`; no registra resoluciones: eso es MVP-13) — depende de T095, T105 (FR-024, FR-029).
- [X] T110 [US3] Crear `backend/src/incident_assistant/cli/kb_query.py` (esqueleto con subcomandos y renderizado reutilizando `cli/render.py`) con el subcomando `index-stats` (chunks por `unit_type`, por elegibilidad, por estado y modelo, nº de tickets nunca elegibles con chunks = 0; sin texto) y el wrapper `backend/scripts/kb_query.py` (`contracts/cli-kb-query.md`; SC-005, SC-006; FR-038).

**Checkpoint US3** (criterio de salida): T096–T104 en verde; comprobar quickstart B–D con `EMBEDDING_PROVIDER=none` y, si hay `OPENAI_API_KEY`, con proveedor real (opt-in). Índice solo con `description`/`summary` de elegibles, idempotente y selectivo.

---

## Phase 7: User Story 4 — Buscar antecedentes similares y recuperar soluciones por ID (Priority: P2) — Bloque F

**Goal**: `RetrievalService` y `ResolutionService` reutilizables, verificados por pruebas y por `kb_query.py` (`search`, `resolutions`). **Sin endpoints REST** (FR-038).

**Independent Test**: tras importar el dataset de referencia, buscar con el texto de un ticket conocido y recuperar resoluciones de los IDs devueltos (SC-009a, SC-009b, SC-010; US4-AS1…AS7).

- [X] T111 [P] [US4] Test de integración `backend/tests/integration/test_retrieval_search.py` (PG real + proveedor falso): ≤ `top_k` (por defecto 5, máx. 50), orden por similitud con desempate por `ticket_id`, sin tickets repetidos (mejor chunk por ticket), excluye el ticket de consulta, `no_results` con índice vacío/sin umbral; tickets abiertos, reabiertos y cancelados **sin** resolución confirmada no aparecen, y los **con** resolución confirmada sí (FR-033, FR-034, FR-035, FR-037, FR-024; SC-005, SC-009b; US4-AS1–AS3, AS7).
- [X] T112 [P] [US4] Test de integración `backend/tests/integration/test_retrieval_query_handling.py`: `TicketNotFound`, `InvalidSearchRequest` (exactamente uno de `text`/`ticket_id`), umbral opcional, solo chunks del modelo activo, consulta por texto **protegida** (secretos+PII) antes de llegar al proveedor, consulta por ticket usa el texto protegido de `summary`+`description` truncado a 8000 (FR-033, FR-019a, FR-035; R-15).
- [X] T113 [P] [US4] Test de integración `backend/tests/integration/test_resolution_service.py` (PG real): todas las resoluciones vigentes con texto, diagnóstico, procedencia, estado de validación, versión y lote; confirmada (sembrada) con autor e instante y orden confirmadas primero; `no_resolutions` y `ticket_not_found` explícitos; historial de versiones auditable; ninguna importada aparece como confirmada (FR-036, FR-037; SC-010; MVP-05, KB-05; US4-AS4–AS6).
- [X] T114 [P] [US4] Test unitario `backend/tests/unit/cli/test_kb_query_search_resolutions.py`: opciones `--text`/`--text-file`/`--ticket-id`/`--ticket-key` (exactamente una), `--top-k`, `--min-similarity`, `--with-history`, forma del JSON de `contracts/cli-kb-query.md`, códigos 0/1/2/3 (FR-038).
- [X] T115 [US4] Test de aceptación `backend/tests/acceptance/test_us4_search_resolutions.py`: US4-AS1…AS7 y SC-009b/SC-010 sobre el dataset de referencia vía `main(argv)` de `kb_query` (FR-033–FR-038; FR-005).
- [X] T116 [P] [US4] Test opt-in `backend/tests/provider/test_provider_search.py` (`-m provider`, requiere `OPENAI_API_KEY`): importación + búsqueda con embeddings **reales** en un dataset controlado; el ticket buscado con su texto indexado aparece entre los resultados por defecto en el 100 % (SC-009a; RA-03 parcial; Constitution IV) y contrato del proveedor (dimensión, lotes, errores). **Es la evidencia de RAG real**; los tests con proveedor falso no lo son. *(Ejecutado el 2026-12-01 con `-m provider` y credenciales reales, modelo `openai:text-embedding-3-small@1536`: 6 passed. El registro formal de la línea base como evidencia sigue en T141.)*
- [X] T117 [P] [US4] Implementar `backend/src/incident_assistant/retrieval/models.py` (`SearchRequest`, `SimilarTicket`, `SearchResponse`, errores) según `contracts/service-interfaces.md` §6.
- [X] T118 [US4] Implementar `backend/src/incident_assistant/retrieval/service.py` (`RetrievalService.search`: búsqueda exacta por coseno `<=>`, `JOIN tickets WHERE is_search_eligible`, mejor chunk por ticket con `row_number()`, exclusión del ticket de consulta, modelo activo, extracto ≤ `SEARCH_EXCERPT_CHARS` del texto protegido, similitud = 1−distancia a 4 decimales) — depende de T117 (FR-033–FR-035, FR-037; RA-03, MVP-04; P-03).
- [X] T119 [P] [US4] Implementar `backend/src/incident_assistant/resolutions/views.py` (`ResolutionView`, `ResolutionVersionView`, `ResolutionLookup`) según `contracts/service-interfaces.md` §7.
- [X] T120 [US4] Implementar `backend/src/incident_assistant/resolutions/service.py` (`ResolutionService.get_ticket_resolutions` y `get_resolution_history`, solo lectura relacional, estados `found`/`no_resolutions`/`ticket_not_found`) — depende de T119 (FR-036, FR-037; MVP-05, KB-05, FV-05).
- [X] T121 [US4] Añadir `search` a `backend/src/incident_assistant/cli/kb_query.py` (consulta protegida antes del proveedor; códigos 0/1; salida text/json) — depende de T110, T118 (FR-033–FR-035, FR-038).
- [X] T122 [US4] Añadir `resolutions` (con `--with-history`) a `backend/src/incident_assistant/cli/kb_query.py` (confirmadas primero; `ticket_not_found` ⇒ código 3) — depende de T110, T120 (FR-036, FR-037, FR-038).
- [X] T123 [US4] Registrar `RetrievalService` y `ResolutionService` en `backend/src/incident_assistant/bootstrap.py` y confirmar que ninguna ruta de `api/app.py` los expone (FR-038; Constitution III).

**Checkpoint US4** (criterio de salida): T111–T115 en verde y escenario F del quickstart; `pytest -m provider` (T116) se ejecuta en T141.

---

## Phase 8: User Story 6 — Informe y trazabilidad de cada ejecución (Priority: P3) — Bloque G

**Goal**: ejecuciones reales persistidas y consultables, estados distinguibles automáticamente, robustez ante concurrencia e interrupciones.

**Independent Test**: dos importaciones reales; `kb_query jobs/job` coherentes con los informes; estados y códigos correctos (US6-AS1…AS3; FR-040, FR-041, FR-043; SC-011).

- [ ] T124 [P] [US6] Test de integración `backend/tests/integration/test_job_persistence.py`: el job contiene id, ficheros (`inputs` con rol/formato/sha256/tamaño, sin contenido), instantes, `duration_ms`, estado, recuentos y errores/advertencias por registro; dry-run no deja job; `kb_query jobs --limit` y `job --id … --issues` con la forma de `import-report.schema.json` y coherentes con los informes (FR-040; IMP-07; AC-05 parcial) citando `data-model.md` `ingestion_jobs.status`, `ingestion_jobs.inputs`, `ingestion_jobs.duration_ms`, `ingestion_jobs.counts_detail`. — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado: la persistencia del job existe (T130 parcial), pero no el test completo ni `kb_query jobs/job`.
- [ ] T125 [P] [US6] Test de integración `backend/tests/integration/test_job_status_exit_codes.py`: `completed` ⇒ 0, `completed_with_errors` (rechazos o fallos de indexación, P-10) ⇒ 3, `failed` ⇒ 1, coherentes con el estado persistido del job (FR-041; US6-AS2). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: parcial: códigos 0/1/3 implementados y probados (FR-041, T074); sin códigos 4 y 130.
- [ ] T126 [P] [US6] Test de integración `backend/tests/integration/test_concurrency.py`: dos ejecuciones simultáneas con conexiones separadas (hilos) ⇒ una termina con código 4 `concurrent_run_in_progress` sin job persistido y sin duplicados (FR-043). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado (sin bloqueo de concurrencia, FR-043).
- [ ] T127 [P] [US6] Test de integración `backend/tests/integration/test_interruption.py`: excepción/`KeyboardInterrupt` a mitad de lote ⇒ job `interrupted` (código 130), tickets ya confirmados coherentes, reimportación completa el resto sin duplicados; job `running` huérfano marcado `interrupted` por la siguiente ejecución (FR-018, FR-043; US6-AS3). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado (sin tratamiento de interrupción ni estado `interrupted`).
- [ ] T128 [US6] Test de aceptación `backend/tests/acceptance/test_us6_job_traceability.py`: US6-AS1…AS3 y SC-011 (lote generado de ≥ 1.000 tickets en una ejecución sin intervención manual; duración registrada como línea base, **sin umbral**, Constitution I). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: sin test automatizado; SC-011 observado en una importación real de 2.000 tickets en una sola ejecución (`completed`, 40,1 s; `reports/inc2-d2/ops-import.log`, fuera de Git).
- [ ] T129 [P] [US6] Implementar `backend/src/incident_assistant/db/locks.py` (`pg_try_advisory_lock` de sesión con clave fija; liberación segura) (FR-043; R-11). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado.
- [ ] T130 [US6] Ampliar `backend/src/incident_assistant/ingestion/jobs.py`: marcar `interrupted` los jobs `running` huérfanos al obtener el lock, `duration_ms`, `fatal_error_code`, `counts_detail`, uso del proveedor (`embedding_requests`, `embedding_input_tokens`), `app_version` — depende de T129 (FR-040, FR-041; AC-05 parcial). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: parcial: ya se persisten `duration_ms`, `fatal_error_code`, `counts_detail`, `embedding_requests`, `embedding_input_tokens` y `app_version`; falta marcar `interrupted` los jobs huérfanos.
- [ ] T131 [US6] Ajustar `backend/src/incident_assistant/ingestion/service.py` y `cli/import_tickets.py`: lock antes del job en ejecución real (ocupado ⇒ código 4 sin cambios) y captura de `KeyboardInterrupt` ⇒ `interrupted`/130; el mapeo 0/1/3 ya existe desde T074 (FR-041, FR-043). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado (sin lock ni captura de `KeyboardInterrupt`).
- [ ] T132 [US6] Añadir `jobs` y `job` (`--id`, `--issues`) a `backend/src/incident_assistant/cli/kb_query.py` — depende de T110 (FR-040). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado (`kb_query` no tiene `jobs` ni `job`).

**Checkpoint US6** (criterio de salida): T124–T128 en verde; escenarios G y H del quickstart.

---

## Phase 9: Polish y cierre de la feature — Bloque H

**Purpose**: evidencias, regresión, guardas de alcance, documentación y trazabilidad (sin declarar cumplimiento antes de ejecutar).

- [ ] T133 [P] Crear la regresión fijada `backend/tests/regression/test_golden_outputs.py` con ficheros dorados en `backend/tests/fixtures/golden/` (informe normalizado sin ids/tiempos del dataset de referencia y salida del chunker); un cambio de golden exige justificar el cambio de comportamiento (Constitution VI). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no implementado para el importador; la regresión dorada de 002 (T027) cubre el análisis, no el informe de importación ni el chunker.
- [X] T134 [P] Guardas de alcance `backend/tests/integration/test_scope_guards.py`: `api/app.py` expone solo `GET /health` (FR-038); `IngestionService` no es importable desde capas de agentes/tools y `cli` no es importado por servicios (FR-005, Constitution III); sin clientes de red salvo el proveedor de embeddings ni escrituras externas (FR-044; MVP-11, AC-06 parcial); sin dependencias fuera de R-22. — **Cerrada por equivalencia (D-C1, 2026-12-20)**: guardas de alcance implementadas en 002 (`backend/tests/integration/test_scope_guards.py`, «T134 de 001 adaptado por D-11», T010 y T057 de 002; lista blanca de rutas de R-21 en lugar de «solo `/health`»), en verde en la suite offline de T059 de 002 (`specs/002-incident-assistant-mvp/evidence/final/offline-1/`).
- [X] T135 [P] Crear la eval `backend/evals/retrieval/{corpus.json,queries.jsonl,run_retrieval_eval.py}`: importa el corpus sintético en BD aislada, ejecuta consultas con proveedor real y publica Recall@K, Precision@K, MRR y auto-recuperación (debe ser 0) en `/reports/evals/retrieval-<timestamp>.json` con modelo, dimensiones, `chunker_version`, hash del dataset y commit; **sin umbrales** (línea base, Constitution I) (RA-05 parcial; R-19). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: arnés único compartido con 002 (T049: `backend/evals/retrieval/`; equivalencia de ficheros documentada en T049 de 002) y ejecutado con proveedor real en T053 de 002 (`specs/002-incident-assistant-mvp/evidence/evals/retrieval-20261209T073353Z.json`, con modelo, dimensiones, `chunker_version`, hash del dataset y commit; sin umbrales).
- [X] T136 [P] Actualizar `README.md`: importación (`--dry-run`, real, CSV/JSON), consulta `kb_query`, Docker Compose en Windows, variables, limitación conocida de nombres de personas no anonimizados (P-06, riesgo R3), identidad de resoluciones sin `external_id` (riesgo R5) y `data/samples/` como sintético (RA-01 parcial; SC-012). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: `README.md` cubre importación (`--dry-run`, real, CSV/JSON), `kb_query`, Docker Compose en Windows, variables, P-06 (riesgo R3), `data/samples/` como sintético y, desde este cierre, la identidad de resoluciones sin `external_id` (riesgo R5, §11).
- [X] T137 `ruff check`, `ruff format --check` y `mypy src` limpios en todo el backend; corregir hallazgos sin relajar reglas (Constitution VI). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: `ruff check`, `ruff format --check` y `mypy` limpios en todo el backend en T059 de 002 (`specs/002-incident-assistant-mvp/evidence/final/lint/`).
- [X] T138 Ejecutar la suite completa `docker compose --profile test run --rm test` generando `reports/junit.xml` y `reports/traceability.json`; comprobar que cada FR/SC/IMP de la tabla de trazabilidad tiene ≥ 1 test `req` (Constitution VI y VII). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: suite completa del backend (incluidos los tests de 001) ejecutada dos veces en T059 de 002 con resultados funcionales idénticos (2.245 passed; `evidence/final/offline-1/` y `offline-2/`, con `junit.xml` y `traceability.json`: 142 requisitos de 001 con tests etiquetados). Sin test con etiqueta de 001: FR-005 y FR-044 (cubiertos por las guardas de capas y red de T057 con etiquetas de 002), FR-015 (sin etiqueta propia) y FR-043 y SC-011 (fuera de alcance, D-C1).
- [X] T139 [P] Revisar los diagramas y descripciones de `docs/architecture.md` (Flujo C, componentes, modelo §5, endpoints) frente a lo implementado (`/health`, `kb_query`, `EmbeddingProvider`, tablas `index_*`, `refresh_ticket`) y registrar las discrepancias en `specs/001-ticket-import-indexing/evidence/architecture-review.md` con los cambios propuestos; **aplicarlos solo con autorización explícita** (P-12) (Constitution VII y X). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: `docs/architecture.md` revisado y actualizado frente al código real en T058 de 002 (documentación autorizada D-14), que incluye los componentes de 001; no se generó `evidence/architecture-review.md` separado.
- [ ] T140 Ejecutar los escenarios A–H de `quickstart.md` en Windows 11 + Docker Desktop partiendo de BD recién migrada y guardar informes JSON y salidas seleccionadas en `specs/001-ticket-import-indexing/evidence/` (P-13) (SC-001–SC-004, SC-008, SC-010, SC-012 parcial). — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: parcial: reimportación idempotente en el escenario F de T060 de 002 e importaciones dry-run/real de Mendeley (`specs/002-incident-assistant-mvp/evidence/ra-08/import/`); no se ejecutó el recorrido A–H de este quickstart.
- [X] T141 Ejecutar con credenciales reales `pytest -m provider` (T116) y la eval de T135; registrar modelo, fecha y resultados como **línea base** en `specs/001-ticket-import-indexing/evidence/`. Es la **evidencia académica de embeddings/RAG real** (SC-009a; RA-03 y RA-05 parciales; riesgo R8): sin esta ejecución, RA-03/MVP-04 no pueden marcarse como cumplidos aunque la suite offline esté en verde. — **Cerrada por equivalencia (D-C1, 2026-12-20)**: `pytest -m provider` completo ejecutado una vez en T059 de 002 con credenciales reales (`specs/002-incident-assistant-mvp/evidence/final/provider/`: 39 passed, incluido `test_provider_search.py` de T116) y eval de retrieval de T135 en T053 de 002; es la línea base académica de embeddings y RAG real.
- [ ] T142 Validar SC-012: una persona que solo dispone del README ejecuta dry-run e importación real en su primer intento; anotar el resultado en `specs/001-ticket-import-indexing/evidence/sc-012.md`. — **Fuera de alcance del MVP académico (D-C1, 2026-12-20)**: no realizada, por la misma decisión que SC-014 de 002.
- [X] T143 Con autorización explícita (P-12) y **evidencia ejecutada** de T138–T142: actualizar la matriz de `docs/academic-requirements.md` §6 (spec → plan → tasks → tests → evidencia) para IMP-01…IMP-07, MVP-14 y los parciales (RA-03, MVP-04, MVP-05, MVP-09, MVP-11, MVP-12, AC-02/05/06 parciales), marcando RA-03/MVP-04 solo con la evidencia de T141; mantener RA-08 «no cubierto» (Constitution VII y X). — **Cerrada por equivalencia (D-C1, 2026-12-20)**: matriz §6.1 de `docs/academic-requirements.md` actualizada con evidencia ejecutada en T061 de 002 (incluida la fila MVP-14 / IMP-01–IMP-07) y en T062 de 002 (RA-08 acreditado con salvedades con el dataset real Mendeley, lo que sustituye a «mantener RA-08 no cubierto»).

**Checkpoint final**: suite verde en Compose, evidencias archivadas, matriz actualizada (si autorizado).

**Cierre de la feature 001 (D-C1, 2026-12-20)**, por decisión expresa del responsable: la feature se cierra **documentando**, sin código nuevo. T134, T135, T136, T137, T138, T139, T141 y T143 quedan cerradas por equivalencia con evidencia ejecutada en la feature 002 (citada en cada tarea). T124–T133, T140 y T142 quedan **fuera de alcance del MVP académico** y sin marcar: la US6 (P3) solo se implementó en parte (persistencia del job y códigos 0/1/3), sin bloqueo de concurrencia (FR-043), sin estado `interrupted` ni código 130 (FR-018 en interrupción a mitad de lote, FR-041 parcial) y sin `kb_query jobs/job` (FR-040 parcial); no hay regresión dorada del importador (T133) ni validación de SC-012 (T142). Justificación: la CLI es una herramienta local usada por un único administrador, ningún requisito académico (RA-01…RA-08) depende de ello y la entrega prioriza el MVP de 002. Quedan registradas como limitaciones en `spec.md` («Fuera de alcance»).

---

## Dependencies & Execution Order

### Dependencias entre fases y bloques

- **A1 (Phase 1)** no tiene dependencias y **no requiere A2**. A2 y A3 dependen de A1 y son independientes entre sí (A3 no usa BD; los tests unitarios no requieren el fixture de BD de T027).
- **Phase 2** bloquea todas las historias.
- **US1 (B1 → B2)**: B1 depende de A3 (T032, T034, T036, T042); B2 de A2 y B1. Es el MVP y base del resto.
- **US2 (C)** depende de US1. **US5 (D)** depende de US1; independiente de C. **US3**: E1 depende de A2, A3 y B1; E2 de B2 y E1; T107 depende además de C (T078).
- **US4 (F)** depende de E2 para búsqueda; `ResolutionService` (T113, T119, T120, T122) solo de B2 y del esqueleto T110.
- **US6 (G)** depende de US1 (jobs mínimos T071); T132 depende del esqueleto `kb_query` T110.
- **Polish (H)** depende de los bloques que se cierren; T143 depende de T138–T142.

### Camino crítico

```text
T001→T002→T004→T005→T010 (A1)
T015→T016-T019→T020→T021→T022→T023→T024→T025/T026 · T027 (A2)
T038/T040→T042→T055 (secretos enmascarados antes de persistir) · T036→T056
T050/T051→T052/T053/T054→T055→T056 (B1)
T066/T067/T068→T069→T071→T072→T073→T074 (B2, MVP)
T072→T078→T079 (US2)   T068/T069→T080–T086 (US5)
T091–T094→T095→T105→T106→T107/T108/T109→T110 (US3)
T110→T121/T122/T132   T118→T121   T120→T122
T129→T130→T131 (US6)   T138→T140→T141→T143 (cierre)
```

### Dentro de cada bloque

Pruebas (deben fallar) → modelos/lectores → servicios → CLI. Criterio de salida del bloque: suite del bloque en verde, `ruff`/`mypy` sin errores, revisión del diff frente a los contratos afectados y commit incremental con los IDs FR/SC cubiertos (sin declarar cumplimiento).

### Oportunidades de paralelismo

- A1: T003, T004, T006, T007, T008, T009 tras T001.
- A2: T011–T014; T016–T019 tras T015; T028–T030. La migración T021–T024 es secuencial (mismo fichero).
- A3: casi todas `[P]` salvo T042 (tras T038/T040).
- B1: T045–T049, T050/T051/T054; B2: T057–T064 y T066–T068, T070.
- Tras US1: US2, US5, US3 (E1) y US6 (salvo T132) pueden desarrollarse por separado.

---

## Implementation Strategy

### MVP primero (US1)

1. A1 → A2/A3 → B1 → B2: importación idempotente funcional.
2. **Parar y validar**: criterio de salida del checkpoint US1. Primer commit demostrable.

### Entrega incremental (una ejecución de `/speckit-implement` por bloque)

1. **A1** (sin dependencias) → **A2** y **A3** (en cualquier orden).
2. **B1 → B2** (MVP).
3. **C (US2)** y **D (US5)**: cierran las historias P1.
4. **E1 → E2 (US3)** → **F (US4)**: cierran las historias P2 (RAG real con proveedor opt-in).
5. **G (US6)** → **H (Polish)**: cierre, evidencias y trazabilidad.

Para controlar consumo, ejecutar `/speckit-implement` indicando únicamente el rango de tareas del bloque.

### Criterios de aceptación por bloque

| Bloque | Criterio verificable |
|---|---|
| A1 | `docker compose build` OK; `db` sano; `/health` básico responde; `migrate` no se ejecuta |
| A2 | `migrate` idempotente; restricciones de BD y `health_status` verificados |
| A3 | Unit de dominio (incl. matriz de elegibilidad) y protección en verde, sin BD |
| B1/B2 | US1-AS1…AS7 en verde; SC-001, SC-002, SC-004 comprobables con `data/samples/` |
| C | US2-AS1…AS3; SC-003 (snapshot idéntico) |
| D | US5-AS1…AS3, AS5 y AS4 (parte local); SC-007; SC-008 parcial |
| E1/E2 | US3-AS1…AS10; SC-005, SC-006; SC-008 completo (T101); `refresh_ticket` |
| F | US4-AS1…AS7; SC-009b, SC-010; SC-009a con `-m provider` (T141) |
| G | US6-AS1…AS3; FR-043; SC-011 línea base |
| H | Suite completa verde; evidencias en `specs/…/evidence/`; matriz §6 solo con autorización (P-12) y evidencia real (T141) |

---

## Trazabilidad requisitos → tareas (sin declarar cumplimiento)

| Requisitos | Tareas principales |
|---|---|
| FR-001–FR-003, IMP-01, IMP-02, MVP-14 | T045, T046, T050–T053, T058, T062–T065, T072, T074 |
| FR-004, SC-003 | T075–T079, T107, T108 |
| FR-005, FR-044, MVP-11, AC-06 | T009, T074, T085, T134 |
| FR-006–FR-010, FR-014a, FR-014b, IMP-03, SC-001 | T016, T017, T021, T022, T049, T056, T059, T060, T065–T069, T097 |
| FR-011–FR-015, MVP-05, MVP-09 | T016–T018, T066–T068, T113 |
| FR-016, FR-017, FR-017a, FR-017b, FR-002a, FR-002b, IMP-04, SC-004 | T032, T033, T045–T048, T050–T055, T065 |
| FR-018, FR-043 | T061, T069, T126, T127, T129–T131 |
| FR-019–FR-021, SC-008 | T038–T043, T055, T083–T086, T101, T104 |
| FR-022, FR-023, IMP-06, KB-03, SC-007 | T017, T022, T068, T080–T082 |
| FR-024–FR-031, IMP-05, MVP-04, KB-04, SC-005, SC-006 | T036, T037, T087, T090–T110, T111 |
| FR-032, MVP-12 | T044, T088, T089, T092, T093 |
| FR-033–FR-038, FV-04, FV-05, RA-03, MVP-05, KB-05, SC-009a/b, SC-010 | T111–T123, T116, T141 |
| FR-039–FR-041, IMP-07, AC-05, SC-011 | T057, T058, T070, T071, T074, T124, T125, T128, T130–T132 |
| FR-042 | T011, T012, T048, T054 |
| Constitution VI (regresión, reproducibilidad en Compose) | T133, T138 |
| RA-01 parcial, RA-06/MVP-10 parcial, SC-012 | T005, T025, T136, T140, T142 |
| RA-05 parcial | T135, T141 |
| Constitution VII (sincronía de diagramas y matriz) | T139, T143 |
| RA-08 | No cubierto (dataset real pendiente; los datos de `data/samples/` son sintéticos) |

## Tareas críticas para completar la feature 001

T001–T005, T010, T011, T015–T024, T027, T031, T032, T034, T036, T038, T040, T042 (base); T050–T056, T066–T074 (US1/MVP); T078–T079 (dry-run); T080–T082 (protección de datos humanos); T091–T095, T105–T109 (indexación selectiva y `refresh_ticket`); T117–T123 (búsqueda y recuperación); T129–T132 (trazabilidad y concurrencia); T133, T134, T138, T140, T141 (regresión, guardas y evidencia, incluida la de RAG real); T143 (matriz, sujeta a autorización).

## Notes

- Este fichero no implementa código; solo planifica. Cada bloque es commiteable de forma incremental.
- No se añaden librerías, servicios ni funcionalidades fuera de plan.md; la eval, los datasets y los tests de proveedor real son opt-in y no forman parte de la suite offline por defecto.
- Ningún requisito se declara cumplido por la existencia de una tarea o prueba: solo tras ejecutar y registrar la evidencia (T138–T143). Los proveedores falsos validan la lógica; la evidencia de embeddings/RAG real exige T116/T141.
