---

description: "Lista de tareas de implementación de la feature 001 — Importación, almacenamiento e indexación de incidencias IT"
---

# Tasks: Importación, almacenamiento e indexación de incidencias IT

**Input**: `specs/001-ticket-import-indexing/` — [spec.md](./spec.md) (incl. 6 aclaraciones de 2026-12-01), [plan.md](./plan.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md). Referencias: `.specify/memory/constitution.md` v1.1.0, `docs/academic-requirements.md`, `docs/architecture.md`.

**Prerequisites**: plan.md y spec.md aprobados. Constitution §Flujo de desarrollo: ejecutar `/speckit-analyze` **antes** de `/speckit-implement`.

**Tests**: SOLICITADOS (Constitution VI: cada criterio de aceptación tiene al menos una prueba). Dentro de cada fase, las tareas de prueba se escriben **antes** que la implementación y deben fallar inicialmente (TDD). No se modifican pruebas existentes para que la implementación pase.

**Organization**: tareas agrupadas por historia de usuario; cada fase es un incremento verificable y commiteable por separado.

## Formato: `- [ ] T### [P?] [US?] Descripción con ruta de fichero`

- **[P]**: paralelizable (ficheros distintos, sin dependencia de tareas incompletas).
- **[US#]**: historia de la spec (US1 importar · US2 dry-run · US3 indexación selectiva · US4 búsqueda y recuperación · US5 protección de datos · US6 informe y trazabilidad). Solo en fases de historia.
- **Prioridad**: la de la historia en spec.md (P1 > P2 > P3); Setup/Foundational/Polish son transversales.
- **Trazabilidad**: cada tarea cita FR/SC/IMP/MVP/KB/RA/AC cuando aplica. **Ninguna casilla marcada implica requisito «cumplido»**: un requisito pasa a «cumplido» solo con evidencia ejecutada (T149–T153, Constitution I y VII).
- **Marcador de trazabilidad**: todo test lleva `@pytest.mark.req("FR-…", "SC-…", "IMP-…")` (definido en T024) para generar `reports/traceability.json`.
- **Citas de modelo de datos**: `data-model.md` + `Entity.field` en las tareas que implementan campos con restricciones; las restricciones no se duplican aquí (la fuente canónica es data-model.md).

## Path Conventions

Monorepo; este incremento vive en `backend/` (plan.md §Source Code): `backend/src/incident_assistant/…`, `backend/tests/{unit,integration,acceptance,regression,provider}/…`, `backend/scripts/`, `backend/migrations/`, `backend/evals/`, además de `docker-compose.yml`, `.env.example`, `.gitignore`, `data/samples/`, `README.md` en la raíz.

## Decisiones abiertas con valor recomendado aplicado (plan.md §Decisiones)

Las tareas asumen los valores recomendados de P-03, P-04, P-05, P-08, P-09, P-10, P-11, P-13, P-14, P-15. Si el responsable decide otra alternativa, se ajustan antes de implementar las tareas afectadas: P-04 → T009; P-11 → T001/T004; P-12 → T153; P-05 → T111/T101; P-10 → T133/T140.

## Bloques de implementación (para `/speckit-implement` progresivo)

| Bloque | Tareas | Contenido | Se puede ejecutar y probar de forma independiente |
|---|---|---|---|
| **A1** | T001–T010 | Setup: proyecto, Docker, Compose, config base | Sí (`docker compose build/up db`) |
| **A2** | T011–T029 | Config, logging, modelos, migración, arnés de pruebas | Tras A1 (`migrate` + `pytest -m "unit or integration"`) |
| **A3** | T030–T043 | Dominio (estados, huellas, elegibilidad), protección de datos, interfaz de proveedor | Tras A1; **independiente de A2** salvo T043 |
| **B1** | T044–T061 | US1 — lectores, validación, límites, planificador (+ pruebas) | Tras A (unit sin BD) |
| **B2** | T062–T076 | US1 — repositorios, applier, servicio, CLI, datasets (+ aceptación) | Tras B1 → **MVP demostrable** |
| **C** | T077–T082 | US2 — dry-run | Tras B2 |
| **D** | T083–T092 | US5 — preservación y protección de datos (verificación) | Tras B2 (independiente de C) |
| **E1** | T093–T109 | US3 — chunker, proveedor OpenAI, factoría, `EmbeddingService` (+ pruebas) | Tras B2 (E1 es independiente de C/D) |
| **E2** | T110–T116 | US3 — integración en importación, `index-stats`, aceptación | Tras E1 |
| **F** | T117–T131 | US4 — búsqueda y recuperación por ID | Tras E2 (la parte de `ResolutionService` solo requiere B2) |
| **G** | T132–T142 | US6 — jobs, concurrencia, interrupciones, `jobs`/`job` | Tras B2 (independiente de E/F salvo la CLI `kb_query`, creada en T114) |
| **H** | T143–T153 | Polish: regresión, guardas de alcance, eval, README, evidencias | Tras los bloques que se quieran cerrar |

---

## Phase 1: Setup (infraestructura mínima) — Bloque A1

**Purpose**: esqueleto reproducible en Docker Compose sobre PostgreSQL 18 + pgvector. Solo librerías aprobadas en plan.md §Technical Context / research.md R-01…R-21.

- [ ] T001 Crear `backend/pyproject.toml` (Python `>=3.14,<3.15`, uv) con dependencias runtime aprobadas (SQLAlchemy 2.1, psycopg[binary] 3.3, pgvector 0.5, Alembic 1.20, Pydantic 2.14, pydantic-settings 2.16, openai 3.x, tzdata, FastAPI 0.165, uvicorn), grupo dev (pytest 9, ruff, mypy), configuración de ruff/mypy y marcadores pytest `unit`, `integration`, `acceptance`, `regression`, `provider`, `req` (R-01, R-18; ⚠ P-11). Sin ninguna otra dependencia (R-22).
- [ ] T002 Generar y versionar `backend/uv.lock` con `uv lock` y comprobar que `uv sync --frozen` resuelve en Windows y en la imagen Linux (R-01).
- [ ] T003 [P] Crear el esqueleto de paquetes con `__init__.py` en `backend/src/incident_assistant/{db,domain,protection,ingestion,embeddings,retrieval,resolutions,api,cli}/` más `ingestion/readers/`, `ingestion/repositories/`, `embeddings/providers/` y `db/models/` (plan.md §Source Code; dependencias en un solo sentido, Constitution III).
- [ ] T004 [P] Crear `backend/Dockerfile` multi-etapa con uv (targets `runtime` y `test`), imagen base `python:3.14-slim-trixie`, sin scripts `.sh` (R-20).
- [ ] T005 Crear `docker-compose.yml` en la raíz con servicios `db` (`pgvector/pgvector:0.8.7-pg18-trixie`, volumen `pgdata:/var/lib/postgresql`, puerto en `127.0.0.1`, healthcheck `pg_isready`), `migrate` (one-shot `alembic upgrade head`), `api` (monta `./data:/data:ro` y `./reports:/reports`) y `test` (perfil `test`) — depende de T004 (R-04, R-20; RA-06/MVP-10 parcial).
- [ ] T006 [P] Ampliar `.env.example` con las claves de `contracts/configuration.md` **sin valores secretos** (conservar `LOGFIRE_TOKEN=` existente sin uso, P-15) (Constitution V).
- [ ] T007 [P] Actualizar `.gitignore`: añadir `reports/` y `data/*` con excepción `!data/samples/` (plan.md §Source Code).
- [ ] T008 [P] Crear `backend/alembic.ini` y `backend/migrations/env.py` (URL desde `DATABASE_URL`, metadata de `incident_assistant.db`) (R-03).
- [ ] T009 [P] Crear `backend/src/incident_assistant/api/app.py` con FastAPI y **solo** `GET /health` (conexión BD + revisión de migración; sin datos de tickets) para anclar el servicio `api` (R-21, ⚠ P-04; FR-038: ningún endpoint de búsqueda/recuperación/importación).
- [ ] T010 Verificar el Setup: `docker compose build`; `docker compose up -d db` (healthy); `docker compose up -d api` y `curl http://localhost:<puerto>/health`; registrar el resultado en el mensaje de commit (sin declarar requisitos cumplidos).

**Checkpoint A1**: imagen construida, `db` sano, `api` responde `/health`.

---

## Phase 2: Foundational (prerrequisitos bloqueantes) — Bloques A2 y A3

**⚠️ CRÍTICO**: ninguna historia puede comenzar hasta completar esta fase.

### A2 — Configuración, logging, modelo de datos, migración y arnés de pruebas

- [ ] T011 [P] Implementar `backend/src/incident_assistant/config.py` (`Settings` con pydantic-settings, todas las variables de `contracts/configuration.md`, validación de dimensión coherente con `VECTOR(n)`, secretos fuera de `repr`) (FR-032, FR-033, FR-042; Constitution V).
- [ ] T012 [P] Test unitario `backend/tests/unit/test_config.py`: defaults (top_k 5, 10.000 registros, 50 MB, `UTC`), `OPENAI_API_KEY` exigida solo si se indexa/busca con `openai`, dimensión incoherente ⇒ error sin exponer valores (FR-033, FR-042).
- [ ] T013 [P] Implementar `backend/src/incident_assistant/logging_setup.py` (logs JSON a `stderr`, niveles, solo ids/códigos/recuentos; nunca texto de tickets) (FR-020, R-17; AC-05 parcial).
- [ ] T014 [P] Test unitario `backend/tests/unit/test_logging_setup.py`: el formateador no emite campos de texto libre ni valores marcados como sensibles (FR-020).
- [ ] T015 [P] Implementar `backend/src/incident_assistant/db/base.py` y `db/session.py` (engine síncrono `postgresql+psycopg`, `Base` declarativa con `Mapped[...]`, factoría de sesiones, soporte `pgvector.sqlalchemy.Vector`) (R-02; MVP-03 parcial).
- [ ] T016 [P] Modelos ORM de `tickets` y `ticket_journal_entries` en `backend/src/incident_assistant/db/models/tickets.py`, citando `data-model.md` §2.1–§2.2: `tickets.source_system`, `tickets.external_id`, `tickets.short_description`, `tickets.description`, `tickets.summary`, `tickets.source_status`, `tickets.status`, `tickets.category`, `tickets.priority`, `tickets.assignment_group`, `tickets.source_fingerprint`, `tickets.data_protection_applied`, `tickets.protection_categories`, `tickets.is_search_eligible`, `ticket_journal_entries.external_id`, `ticket_journal_entries.entry_type`, `ticket_journal_entries.entry_at`, `ticket_journal_entries.content`, `ticket_journal_entries.content_hash` (FR-006, FR-011, FR-012, FR-015).
- [ ] T017 [P] Modelos ORM de `ticket_resolutions` y `ticket_resolution_versions` en `backend/src/incident_assistant/db/models/resolutions.py`, citando `data-model.md` §2.3–§2.4: `ticket_resolutions.provenance`, `ticket_resolutions.validation_status`, `ticket_resolutions.source_system`, `ticket_resolutions.external_id`, `ticket_resolutions.source_ordinal`, `ticket_resolutions.confirmed_by_user_id`, `ticket_resolutions.confirmed_at`, `ticket_resolution_versions.version_no`, `ticket_resolution_versions.solution_text`, `ticket_resolution_versions.source_validation_status`, `ticket_resolution_versions.content_hash`, `ticket_resolution_versions.is_current`, `ticket_resolution_versions.superseded_at` (FR-013, FR-014, FR-014a, FR-014b, FR-023).
- [ ] T018 [P] Modelos ORM de `index_documents` e `index_chunks` en `backend/src/incident_assistant/db/models/index.py`, citando `data-model.md` §2.5–§2.6: `index_documents.unit_type`, `index_documents.source_text_hash`, `index_documents.status`, `index_documents.chunk_count`, `index_chunks.unit_type`, `index_chunks.chunk_no`, `index_chunks.content`, `index_chunks.embedding`, `index_chunks.embedding_model` (FR-015, FR-025; MVP-04).
- [ ] T019 [P] Modelos ORM de `ingestion_jobs` e `ingestion_job_issues` en `backend/src/incident_assistant/db/models/jobs.py`, citando `data-model.md` §2.7–§2.8: `ingestion_jobs.status`, `ingestion_jobs.inputs`, `ingestion_jobs.counts_detail`, `ingestion_jobs.duration_ms`, `ingestion_job_issues.severity`, `ingestion_job_issues.code`, `ingestion_job_issues.entity`, `ingestion_job_issues.file_role`, `ingestion_job_issues.position`, `ingestion_job_issues.message` (FR-040; IMP-07).
- [ ] T020 Migración `backend/migrations/versions/0001_ticket_import_indexing.py` — parte 1: `CREATE EXTENSION vector`, tablas `tickets` y `ticket_journal_entries` con sus `CHECK`, `UNIQUE` (incl. índices únicos parciales) y FK `RESTRICT`, según `data-model.md` §2.1–§2.2 (`tickets.status`, `tickets.description`, `ticket_journal_entries.entry_type`) (FR-006, FR-010, FR-012).
- [ ] T021 Migración 0001 — parte 2: `ticket_resolutions` y `ticket_resolution_versions` con el `CHECK` provenance↔validation_status, únicos parciales de identidad y de versión vigente, según `data-model.md` §2.3–§2.4 (`ticket_resolutions.provenance`, `ticket_resolutions.validation_status`, `ticket_resolution_versions.is_current`) (FR-014, FR-014b, FR-023; KB-03) — depende de T020.
- [ ] T022 Migración 0001 — parte 3: `index_documents` e `index_chunks` con `CHECK (unit_type IN ('description','summary'))`, `UNIQUE (ticket_id, unit_type)`, `VECTOR(1536)` sin índice ANN y FK `CASCADE` solo en derivados, según `data-model.md` §2.5–§2.6 (`index_documents.unit_type`, `index_chunks.unit_type`, `index_chunks.embedding`) (FR-025, FR-026; MVP-04; P-02, P-03) — depende de T021.
- [ ] T023 Migración 0001 — parte 3b: `ingestion_jobs` e `ingestion_job_issues` y `downgrade()` completo, según `data-model.md` §2.7–§2.8 (`ingestion_jobs.status`, `ingestion_job_issues.severity`) (FR-040) — depende de T022.
- [ ] T024 Crear `backend/tests/conftest.py`: fixture de sesión que crea la BD temporal `ia_test_<uuid>` en el servidor de Compose, aplica Alembic y la elimina al final; `TRUNCATE … RESTART IDENTITY CASCADE` entre tests; marcador `req` y plugin que genera `reports/traceability.json` (requisito → tests → resultado) junto a `--junitxml` (R-18; Constitution VI y VII).
- [ ] T025 [P] Crear `backend/tests/support/fake_embedding_provider.py`: proveedor determinista (hashing de tokens, dimensión 1536) que registra instanciaciones, llamadas, tamaño de lote y **textos recibidos**, con fallos inyectables (`Unavailable`/`Rejected`); vive solo en `tests/` y no es seleccionable por configuración (Constitution IV; FR-004, FR-029, SC-001).
- [ ] T026 [P] Crear `backend/tests/support/db_snapshot.py`: snapshot completo de todas las tablas y valores de secuencias para comparar igualdad exacta antes/después (SC-003).
- [ ] T027 [P] Crear `backend/tests/support/builders.py`: builders de lotes JSON/CSV equivalentes, de tickets de distintos estados, de PII/secretos **ficticios**, siembra de resoluciones `technician_confirmed` y tabla sintética de «decisiones» con FK a `tickets` creada solo en la BD de prueba (P-07; FR-022, SC-007).
- [ ] T028 Test de integración `backend/tests/integration/test_migrations.py` sobre PostgreSQL+pgvector reales: `upgrade head` idempotente, `downgrade`, y violaciones esperadas de `CHECK`/`UNIQUE` (importada como `technician_confirmed`, `unit_type` ajeno a descripción/resumen, dos versiones vigentes, clave de origen duplicada, `description` vacía) citando `data-model.md` `ticket_resolutions.provenance`, `index_chunks.unit_type`, `ticket_resolution_versions.is_current`, `tickets.description` (FR-006, FR-023, FR-025; MVP-04; MVP-03 parcial).
- [ ] T029 [P] Test unitario `backend/tests/unit/test_traceability_plugin.py`: el plugin de T024 agrupa tests por requisito y falla si un test `req` referencia un ID con formato inválido (Constitution VII).

### A3 — Dominio, protección de datos e interfaz de proveedor (sin BD)

- [ ] T030 [P] Implementar `backend/src/incident_assistant/domain/enums.py` y `domain/status_mapping.py` (conjunto cerrado `new, in_progress, on_hold, resolved, closed, canceled`; correspondencia insensible a mayúsculas/acentos de research R-08; desconocido ⇒ error `unknown_status`), citando `data-model.md` `tickets.status` y `tickets.source_status` (FR-016; supuesto de estados normalizados).
- [ ] T031 [P] Test unitario `backend/tests/unit/domain/test_status_mapping.py`: toda la tabla de R-08 (texto y códigos `1,2,3,6,7,8`), acentos, espacios y estado no reconocido (FR-016, FR-017).
- [ ] T032 [P] Implementar `backend/src/incident_assistant/domain/fingerprints.py`: canonicalización (NFC, `\r\n`→`\n`, trim, vacío→`NULL`, fechas UTC ISO-8601) y SHA-256, citando `data-model.md` `tickets.source_fingerprint`, `ticket_journal_entries.content_hash`, `ticket_resolution_versions.content_hash`, `index_documents.source_text_hash` (FR-008, FR-029; R-10).
- [ ] T033 [P] Test unitario `backend/tests/unit/domain/test_fingerprints.py`: estabilidad ante CRLF/espacios/vacíos, sensibilidad a cambios reales, determinismo (FR-008, FR-009).
- [ ] T034 [P] Implementar `backend/src/incident_assistant/domain/eligibility.py` (`EligibilityPolicy.is_eligible`: `(resolved|closed ∧ descripción no vacía) ∨ resolución confirmada`; `canceled` nunca por la vía de estado) (FR-024; KB-04, IMP-05).
- [ ] T035 [P] Test unitario `backend/tests/unit/domain/test_eligibility.py`: matriz de estados × descripción vacía × resolución confirmada, incluyendo «cancelado», «reabierto» y que tener resolución importada no es requisito (FR-024).
- [ ] T036 [P] Implementar detectores de **secretos** en `backend/src/incident_assistant/protection/secrets.py` (contraseñas, API keys/tokens, Bearer, JWT, claves privadas PEM, prefijos conocidos, cadenas de conexión con credenciales; marcador `[SECRET:<categoría>]`) (FR-019; P-06, R-09).
- [ ] T037 [P] Test unitario `backend/tests/unit/protection/test_secrets.py`: positivos y **negativos** por categoría (p. ej. «clave: reiniciar» no debe enmascarar sin contexto), hallazgos sin valor (FR-019, FR-020; riesgo R4).
- [ ] T038 [P] Implementar detectores de **datos personales** en `backend/src/incident_assistant/protection/pii.py` (correo, teléfono E.164 y español, DNI/NIE con letra, IBAN mod-97, tarjeta Luhn; marcadores `[EMAIL]`, `[PHONE]`, `[NATIONAL_ID]`, `[IBAN]`, `[CARD]`; IPs/hosts/rutas no tratados; nombres de personas no anonimizados — limitación P-06) (FR-019a).
- [ ] T039 [P] Test unitario `backend/tests/unit/protection/test_pii.py`: validadores (letra DNI, mod-97, Luhn), falsos positivos, IPs/hostnames/rutas conservados (FR-019a).
- [ ] T040 Implementar `backend/src/incident_assistant/protection/protector.py` (`DataProtector.mask_secrets` y `anonymize_for_external`, `ProtectedText`, `ProtectionFinding` sin valores) — depende de T036 y T038 (FR-019, FR-019a, FR-020; Constitution V).
- [ ] T041 Test unitario `backend/tests/unit/protection/test_protector.py`: determinismo, idempotencia `f(f(x)) == f(x)`, marcadores no re-detectados, `mask_secrets` conserva PII mientras `anonymize_for_external` elimina PII y secretos, hallazgos con categoría y nº de ocurrencias pero nunca el valor (FR-019, FR-019a, FR-020; SC-008 parcial).
- [ ] T042 [P] Implementar `backend/src/incident_assistant/embeddings/providers/base.py`: `EmbeddingProvider` (Protocol), `EmbeddingBatch`, `EmbeddingProviderError/Unavailable/Rejected` según `contracts/service-interfaces.md` §1 (FR-032; MVP-12).
- [ ] T043 Verificar Foundational: `docker compose --profile test run --rm test pytest -m "unit or integration"` y `ruff check`/`mypy src`; registrar resultado (sin declarar cumplimiento).

**Checkpoint A2/A3**: migración aplicada en PG+pgvector real, restricciones de BD verificadas, protección de datos y dominio probados en aislamiento.

---

## Phase 3: User Story 1 — Importar un lote de incidencias de forma idempotente (Priority: P1) 🎯 MVP — Bloques B1 y B2

**Goal**: CLI `import_tickets.py` que importa CSV/JSON, valida por registro, hace upsert idempotente por clave de origen y emite informe (sin indexación; llega en US3).

**Independent Test**: importar fichero inicial → recuentos e informe; reimportar → 0 cambios; lote incremental → creados/actualizados esperados (US1-AS1…AS7; SC-001, SC-002, SC-004).

### Tests de US1 (escribir primero; deben fallar)

- [ ] T044 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_json_reader.py`: lote JSON anidado válido, errores estructurales fatales (JSON no parseable, raíz no objeto, `schema_version` ausente/distinto, `tickets` vacío) y `source_ordinal` por orden de `resolutions` (FR-002, FR-017b, FR-014a; IMP-01, IMP-04).
- [ ] T045 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_csv_reader.py`: tres ficheros enlazados por clave, BOM, `--encoding`/`--delimiter`, cabecera obligatoria, columnas obligatorias ausentes ⇒ `missing_required_columns`, solo historial/resoluciones válido, fórmulas `=CMD(...)` como texto literal (FR-002, FR-002a, FR-017b, FR-021).
- [ ] T046 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_validation.py`: campos obligatorios, longitudes, fechas ISO y `YYYY-MM-DD HH:MM:SS` con `IMPORT_DEFAULT_TIMEZONE`, `unknown_status`, `unknown_field` (advertencia única por fichero/campo), clave duplicada ⇒ todas rechazadas (FR-017a), hijo huérfano (FR-002b), ticket rechazado arrastra hijos (`parent_ticket_rejected`), hijo inválido rechazado individualmente, mensajes sin valores del registro (FR-016, FR-017, FR-017a, FR-020; IMP-04).
- [ ] T047 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_planner.py`: `create`/`update`/`unchanged`, historial nuevo sin duplicar (ID externo o ticket+fecha+contenido), resolución importada nueva/nueva versión/sin cambios/ausente no se elimina (FR-007, FR-008, FR-012, FR-014a, FR-014b, FR-010).
- [ ] T048 [P] [US1] Test unitario `backend/tests/unit/ingestion/test_report.py`: `ImportReport` valida contra `contracts/import-report.schema.json` y no contiene textos de tickets (FR-039, FR-020).
- [ ] T049 [P] [US1] Test unitario `backend/tests/unit/cli/test_import_tickets_args.py`: opciones de `contracts/cli-import-tickets.md` (`--file`, `--history-file`, `--resolutions-file`, `--format`, `--source-system`, `--encoding`, `--delimiter`, `--max-records`, `--output`, `--report-file`, `--no-index`, `-v`), errores de uso ⇒ código 2, `--history-file` con JSON ⇒ error de uso (FR-001, FR-003).
- [ ] T050 [P] [US1] Test de integración `backend/tests/integration/test_upsert_identity.py` (PG real): identidad interna conservada en updates (FR-007), «omitido» sin escrituras (comparando snapshot, FR-008), reimportación N veces deja mismos recuentos (FR-009, SC-001), ausencia en lote posterior no elimina (FR-010), historial sin duplicados entre lotes (FR-012).
- [ ] T051 [P] [US1] Test de integración `backend/tests/integration/test_resolution_versioning.py` (PG real): resolución importada con `external_id` y por `source_ordinal`; cambio de contenido ⇒ nueva versión vigente + anterior con `superseded_at`/`superseded_by_job_id`; sin cambios ⇒ sin versión; ticket cuenta como actualizado (FR-014a, FR-014b, FR-013; IMP-03; US1-AS7).
- [ ] T052 [P] [US1] Test de integración `backend/tests/integration/test_partial_failure.py` (PG real): fallo inyectado en el applier a mitad del lote ⇒ tickets anteriores confirmados, ticket afectado sin escrituras parciales (`persistence_error`), resto continúa (FR-017, FR-018; US6-AS3 parcial).
- [ ] T053 [P] [US1] Crear datasets de prueba en `backend/tests/fixtures/datasets/` (inicial JSON y CSV con **mismo contenido lógico**, incremental con M nuevos + K modificados + historial nuevo + resolución modificada, mixto inválido) con README de recuentos esperados (SC-002, SC-004; US1-AS1…AS7).
- [ ] T054 [US1] Test de aceptación `backend/tests/acceptance/test_us1_import.py`: un test por escenario US1-AS1…US1-AS7 ejecutando `main(argv)` de la CLI contra PG real, más equivalencia CSV⇄JSON (AS2), SC-001, SC-002 y SC-004 (100 % de inválidos rechazados con posición/clave, campo y motivo; 100 % de válidos persistidos) — depende de T053.

### Implementación de US1 — B1: lectura, validación y planificación

- [ ] T055 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/records.py`: modelos Pydantic `TicketRecord`, `HistoryRecord`, `ResolutionRecord` (obligatorios/opcionales de FR-002a; errores traducidos a códigos **sin el valor de entrada**), citando `data-model.md` §3 y los campos `tickets.source_system`, `tickets.external_id`, `tickets.short_description`, `tickets.description`, `tickets.status`, `ticket_journal_entries.entry_type`, `ticket_journal_entries.entry_at`, `ticket_journal_entries.content`, `ticket_resolution_versions.solution_text` (FR-002a, FR-016, FR-020; R-05).
- [ ] T056 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/readers/base.py`: protocolo `BatchReader`, `RawBatch`, errores estructurales con códigos del catálogo de `contracts/cli-import-tickets.md` (FR-017b; Constitution V: fuente sustituible por futuro conector ServiceNow).
- [ ] T057 [US1] Implementar `backend/src/incident_assistant/ingestion/readers/json_reader.py` (`JsonBatchReader`) según `contracts/batch-file-format.md` y `ticket-batch.schema.json` — depende de T056 (FR-002, FR-014a; IMP-01).
- [ ] T058 [US1] Implementar `backend/src/incident_assistant/ingestion/readers/csv_reader.py` (`CsvBatchReader`, hasta 3 ficheros, `utf-8-sig`, delimitador y codificación configurables, contenido como texto literal) — depende de T056 (FR-002, FR-002b, FR-021; IMP-01).
- [ ] T059 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/limits.py`: tope de tickets por lote (10.000) y de tamaño de fichero (50 MB) antes de procesar (`batch_too_large`, `file_too_large`) (FR-042; P-08).
- [ ] T060 [US1] Implementar `backend/src/incident_assistant/ingestion/validation.py`: validación por registro con `records.py`, normalización de estado/fechas, **enmascarado de secretos** de todos los campos de texto libre vía `DataProtector.mask_secrets`, duplicados de clave, huérfanos, arrastre de rechazos, advertencias `secret_masked`/`unknown_field` — depende de T040, T055, T057, T058 (FR-016, FR-017, FR-017a, FR-019, FR-002b; IMP-04).
- [ ] T061 [US1] Implementar `backend/src/incident_assistant/ingestion/planner.py` (`ImportPlanner`, sin escrituras; `TicketChangeSet`; usa huellas, `EligibilityPolicy` y comparación con el estado almacenado; marca `data_protection_applied` y `protection_categories` de `tickets`) — depende de T032, T034, T060 (FR-007, FR-008, FR-012, FR-014b, FR-024, FR-019; R-10).

### Implementación de US1 — B2: persistencia, servicio y CLI

- [ ] T062 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/tickets.py` (upsert por `UNIQUE (source_system, external_id)`, lectura de estado almacenado, `is_search_eligible`/`eligibility_changed_at`) (FR-006, FR-007, FR-024).
- [ ] T063 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/journal.py` (identidad por `external_id` o ticket+`entry_at`+`content_hash`; actualización en sitio con mismo `external_id`, ⚠ P-09) (FR-012).
- [ ] T064 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/repositories/resolutions.py`: solo filas `provenance='imported'`, versionado con una única vigente, **nunca** actualiza ni borra `technician_confirmed` (FR-013, FR-014, FR-014a, FR-014b, FR-022, FR-023).
- [ ] T065 [US1] Implementar `backend/src/incident_assistant/ingestion/applier.py` (`ImportApplier`): una transacción por ticket (ticket + historial + resoluciones + elegibilidad), error de persistencia ⇒ rechazo `persistence_error` del ticket sin afectar al resto, error de conexión ⇒ fatal — depende de T061–T064 (FR-018, FR-017; R-11).
- [ ] T066 [P] [US1] Implementar `backend/src/incident_assistant/ingestion/report.py` (`ImportReport` conforme a `contracts/import-report.schema.json`: leídos, creados, actualizados, omitidos, rechazados, advertencias; sin valores) (FR-039, FR-020; IMP-07 parcial).
- [ ] T067 [US1] Implementar `backend/src/incident_assistant/ingestion/jobs.py` mínimo (crear `ingestion_jobs` en `running`, cerrar con estado y recuentos, persistir `ingestion_job_issues`; solo ejecuciones reales) (FR-040; IMP-07).
- [ ] T068 [US1] Implementar `backend/src/incident_assistant/ingestion/service.py` (`IngestionService.run(ImportRequest)`: lee → valida → planifica → aplica → informe; sin indexación todavía; errores de datos reflejados en el informe, no excepciones) — depende de T065–T067 (FR-003, FR-005, FR-039; IMP-02).
- [ ] T069 [US1] Implementar `backend/src/incident_assistant/bootstrap.py` (`AppDependencies`, `build_dependencies(settings)`) para inyección en CLIs y tests (`main(argv, deps=None)`) — depende de T011, T015, T040, T068 (`contracts/service-interfaces.md` §8).
- [ ] T070 [US1] Implementar `backend/src/incident_assistant/cli/import_tickets.py` y `cli/render.py` (salida `text`/`json`, `--report-file`) y el wrapper `backend/scripts/import_tickets.py`; la importación **no** se expone como tool ni como endpoint (FR-001, FR-003, FR-005, FR-039; IMP-01, IMP-02, MVP-14).
- [ ] T071 [P] [US1] Crear dataset sintético `data/samples/tickets-initial.json` y `tickets-initial.csv` + `history-initial.csv` + `resolutions-initial.csv` (mismo contenido lógico, ficticio, con tickets elegibles y no elegibles) y `data/samples/README.md` con procedencia sintética (SC-002, SC-012; RA-08 no cubierto).
- [ ] T072 [P] [US1] Crear `data/samples/incremental/{tickets,history,resolutions}.csv` (M nuevos, K modificados, un reabierto, una resolución modificada, un cambio solo de estado/prioridad) y documentar recuentos esperados en `data/samples/README.md` (US1-AS4, US1-AS6, US1-AS7; US3 en E2).
- [ ] T073 [P] [US1] Crear `data/samples/tickets-mixed-invalid.csv` con registros inválidos (estado desconocido, clave duplicada, sin descripción, campo extra) y secretos/PII **ficticios** (US1-AS5; US5-AS4; SC-004, SC-008).
- [ ] T074 [US1] Ejecutar los tests de T044–T054 hasta verde y comprobar `docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json` (carga inicial) y su reimportación (0 cambios); sin marcar requisitos como cumplidos.
- [ ] T075 [US1] Revisar el diff de B1/B2 frente a `contracts/cli-import-tickets.md` y `batch-file-format.md` (opciones, códigos, catálogo) y corregir discrepancias en código (no en contratos) (Constitution X).
- [ ] T076 [US1] Commit incremental de US1 (mensaje con IDs FR/SC cubiertos y comandos ejecutados).

**Checkpoint US1 (MVP)**: importación idempotente CSV/JSON funcional y probada sobre PG real; sin indexación ni dry-run aún.

---

## Phase 4: User Story 2 — Validar un lote sin modificar datos (dry-run) (Priority: P1) — Bloque C

**Goal**: `--dry-run` produce el mismo informe que la importación real, sin persistir nada ni invocar el proveedor.

**Independent Test**: comparar snapshot completo de BD antes/después (idéntico) y los recuentos con la importación real posterior (SC-003; US2-AS1…AS3).

- [ ] T077 [P] [US2] Test de integración `backend/tests/integration/test_dry_run_snapshot.py` (PG real): snapshot de tablas y secuencias idéntico tras dry-run sobre lote mixto; sin `ingestion_jobs`; **0 instanciaciones** del proveedor falso; sin consumo de secuencias (FR-004, SC-003; IMP-01).
- [ ] T078 [P] [US2] Test de integración `backend/tests/integration/test_dry_run_parity.py` (PG real): recuentos y errores por registro del dry-run == importación real posterior sin cambios intermedios (US2-AS2; SC-003).
- [ ] T079 [US2] Test de aceptación `backend/tests/acceptance/test_us2_dry_run.py`: US2-AS1, AS2 y AS3 (fichero ilegible, formato no soportado o vacío ⇒ error identificable, estado `failed`, exit code 1, BD intacta, en ambos modos) (FR-004, FR-017b, FR-041; IMP-01).
- [ ] T080 [US2] Implementar la ruta dry-run en `backend/src/incident_assistant/ingestion/service.py`: solo planificar; sin lock, sin job, sin transacciones de escritura, sin construir el proveedor; informe `mode=dry_run` — depende de T077 (FR-004; R-10).
- [ ] T081 [US2] Añadir `--dry-run` y mapeo de códigos de salida 0/1/2/3 (3 si la importación real rechazaría registros) en `backend/src/incident_assistant/cli/import_tickets.py`; ampliar `T049` solo con casos **nuevos** (no modificar los existentes) (FR-004, FR-041).
- [ ] T082 [US2] Ejecutar T077–T079 hasta verde y comprobar manualmente quickstart escenario A (`--dry-run` + `kb_query jobs` sin ejecuciones — este último tras T141) y commit incremental de US2.

**Checkpoint US2**: dry-run verificado; la predicción de indexación (`would_index`) se añade en T112.

---

## Phase 5: User Story 5 — Proteger datos humanos locales y datos sensibles durante la carga (Priority: P1) — Bloque D

**Goal**: verificar y asegurar que la importación nunca toca datos humanos locales ni degrada procedencia, y que secretos/PII se tratan según FR-019/FR-019a. (La comprobación del texto indexado/enviado al proveedor está en T104, tras US3.)

**Independent Test**: almacén con resoluciones confirmadas y tabla sintética de decisiones; reimportar con contenido distinto ⇒ idénticos (SC-007); lote con PII/secretos ficticios ⇒ 0 secretos almacenados, PII local conservada, informe/logs limpios (SC-008 parcial).

- [ ] T083 [P] [US5] Test de integración `backend/tests/integration/test_write_set_guard.py`: listener SQLAlchemy que falla si la importación emite escrituras fuera de `tickets`, `ticket_journal_entries`, `ticket_resolutions` (`imported`), `ticket_resolution_versions` (de importadas), `index_documents`, `index_chunks`, `ingestion_jobs`, `ingestion_job_issues` (data-model §5; ✅ P-07; FR-022).
- [ ] T084 [P] [US5] Test de integración `backend/tests/integration/test_human_data_preservation.py`: resoluciones `technician_confirmed` sembradas + tabla sintética de decisiones idénticas tras reimportar tickets con contenido distinto, incluida una resolución importada diferente que se almacena aparte con procedencia `imported` (FR-022; SC-007; US5-AS1, AS2; IMP-06, KB-03).
- [ ] T085 [P] [US5] Test de integración `backend/tests/integration/test_provenance_guard.py`: texto marcado como sugerencia de IA o `source_validation_status` «confirmed/approved» se guarda como `imported`/`not_validated_by_technician`; insertar una importada como confirmada ⇒ violación de `CHECK` (FR-014, FR-023; US5-AS3; IMP-06) citando `data-model.md` `ticket_resolutions.provenance`, `ticket_resolutions.validation_status`.
- [ ] T086 [P] [US5] Test de integración `backend/tests/integration/test_sensitive_data_storage.py`: con dataset ficticio de T073, **ningún secreto** en ninguna columna de texto de `tickets`, `ticket_journal_entries` y `ticket_resolution_versions`; PII conservada en el texto original local; `data_protection_applied` y `protection_categories` poblados solo con categorías (FR-019, FR-019a; SC-008 parcial) citando `data-model.md` `tickets.data_protection_applied`, `tickets.protection_categories`.
- [ ] T087 [P] [US5] Test de integración `backend/tests/integration/test_report_and_logs_sanitized.py`: informe JSON, `ingestion_job_issues` y logs capturados (`caplog`) sin textos de tickets, PII ni secretos; advertencias con clave/campo/categoría (FR-020; AC-05 parcial; SC-008 parcial) citando `data-model.md` `ingestion_job_issues.message`.
- [ ] T088 [P] [US5] Test de integración `backend/tests/integration/test_untrusted_content.py`: instrucciones, comandos y fórmulas CSV se almacenan literalmente y no alteran el comportamiento (FR-021; US5-AS5; MVP-11, AC-06 parcial).
- [ ] T089 [US5] Test de aceptación `backend/tests/acceptance/test_us5_data_protection.py`: US5-AS1…AS5 (la parte de índice/proveedor de AS4 se completa en T104) (SC-007, SC-008 parcial).
- [ ] T090 [US5] Ajustar `backend/src/incident_assistant/ingestion/repositories/resolutions.py`, `applier.py` y `planner.py` **solo si** T083–T089 fallan: filtros por `provenance='imported'` en todas las consultas de escritura, conjunto de escritura limitado, nunca derivar `technician_confirmed` de texto importado (FR-022, FR-023).
- [ ] T091 [US5] Ajustar `backend/src/incident_assistant/ingestion/validation.py` y `report.py` **solo si** T086–T088 fallan: enmascarado en todos los campos de texto (`short_description`, `description`, `summary`, historial, `solution`, `diagnosis`, `notes`), mensajes por plantilla sin valores (FR-019, FR-020).
- [ ] T092 [US5] Ejecutar T083–T089 hasta verde y commit incremental de US5.

**Checkpoint US5**: datos humanos locales y procedencia protegidos por pruebas; secretos nunca almacenados.

---

## Phase 6: User Story 3 — Indexar selectivamente los antecedentes históricos elegibles (Priority: P2) — Bloques E1 y E2

**Goal**: indexar solo `description` y `summary` de tickets elegibles, solo si falta o cambia el texto; reapertura conserva pero excluye; fallos de proveedor dejan pendiente.

**Independent Test**: lote con elegibles/abiertos/cancelados; inspeccionar unidades; reimportar con cambios no indexables (0 llamadas) y con descripción modificada (solo esa unidad) (SC-005, SC-006; US3-AS1…AS10).

### Tests de US3 (escribir primero)

- [ ] T093 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_chunker.py`: ≤ `CHUNK_MAX_CHARS` ⇒ 1 unidad; largo ⇒ cortes párrafo→línea→frase→espacio→duro con solapamiento 200; sin fragmentos vacíos; determinista; `version="v1"` (FR-028; RA-03 parcial; R-13).
- [ ] T094 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_openai_provider.py` con cliente del SDK sustituido (solo unit): lotes de 64, validación de dimensión 1536/no nulos, mapeo de errores a `Unavailable`/`Rejected`, `embed_query` separado, sin texto en logs (FR-032, FR-020; MVP-12).
- [ ] T095 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_factory.py`: `none` ⇒ `None`; `openai` sin `OPENAI_API_KEY` ⇒ error explícito sin exponer valores (FR-032).
- [ ] T096 [P] [US3] Test unitario `backend/tests/unit/embeddings/test_embedding_plan.py`: `plan_ticket` puro (elegible/no elegible, unidades faltantes, hash distinto, cambio de modelo/chunker, texto vacío tras protección) (FR-024, FR-029).
- [ ] T097 [P] [US3] Test de integración `backend/tests/integration/test_indexing_selective.py` (PG real + proveedor falso): solo elegibles indexados; solo `unit_type` `description`/`summary`; cancelado nunca; abiertos sin indexar; 0 unidades de soluciones/diagnósticos/notas/historial/`short_description` (FR-024–FR-027; SC-005; MVP-04) citando `data-model.md` `index_documents.unit_type`, `index_chunks.unit_type`.
- [ ] T098 [P] [US3] Test de integración `backend/tests/integration/test_indexing_no_reindex.py`: cambios solo en estado/prioridad/categoría/equipo/historial/resolución ⇒ 0 llamadas al proveedor y 0 unidades regeneradas; reimportación sin cambios ⇒ 0 llamadas (FR-029; SC-001; SC-006; US3-AS3).
- [ ] T099 [P] [US3] Test de integración `backend/tests/integration/test_indexing_text_change.py`: cambiar `description` regenera solo sus unidades, `summary` intacto, sin chunks obsoletos ni duplicados, sustitución atómica (borrado+inserción+estado en una transacción); `summary` vacío ⇒ solo descripción (FR-028, FR-030; SC-006; US3-AS4, AS5) citando `data-model.md` `index_documents.source_text_hash`, `index_documents.chunk_count`, `index_chunks.chunk_no`.
- [ ] T100 [P] [US3] Test de integración `backend/tests/integration/test_eligibility_transitions.py`: ticket que pasa a elegible se indexa (AS6); reabierto conserva chunks pero deja de ser recuperable sin llamar al proveedor (AS7); vuelve a resolverse sin cambio de texto ⇒ reactivado sin recalcular, con cambio ⇒ solo texto cambiado (AS8); cancelado ⇒ nunca (AS9) (FR-024a, FR-025; SC-005).
- [ ] T101 [P] [US3] Test de integración `backend/tests/integration/test_indexing_failures.py`: fallo `Unavailable` a mitad de lote ⇒ ticket persistido, unidad `pending`/`failed`, deja de reintentar en la ejecución, siguiente importación la completa (incluida la de tickets no incluidos en el lote, informada como `pending_remaining`, ⚠ P-05); `Rejected` no se reintenta; texto vacío tras protección ⇒ `empty` + advertencia `indexable_text_empty_after_protection` (FR-031, FR-020; US3-AS10) citando `data-model.md` `index_documents.status`, `index_documents.last_error_code`.
- [ ] T102 [P] [US3] Test de integración `backend/tests/integration/test_index_text_protection.py`: textos **recibidos por el proveedor falso** y `index_chunks.content` no contienen PII ni secretos del dataset ficticio (T073) mientras el texto original local conserva PII; extractos proceden del texto protegido (FR-019a, FR-020; SC-008) — completa US5-AS4.
- [ ] T103 [US3] Test de aceptación `backend/tests/acceptance/test_us3_indexing.py`: un test por US3-AS1…AS10, SC-005 y SC-006 vía `main(argv)` — depende de T072/T073.
- [ ] T104 [US3] Completar `backend/tests/acceptance/test_us5_data_protection.py` (T089) con la aserción de índice/proveedor de US5-AS4 enlazando a T102 (SC-008) — **añadir** casos, sin modificar los existentes.

### Implementación de US3 — E1: chunker, proveedor, servicio

- [ ] T105 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/chunker.py` (`Chunker`, `version="v1"`, parámetros de `Settings`) (FR-028; R-13).
- [ ] T106 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/providers/openai_provider.py` (SDK `openai`, `text-embedding-3-small`, 1536 dims, lotes de `EMBEDDING_BATCH_SIZE`, timeout y reintentos, uso `requests`/`input_tokens`, sin loguear texto) (FR-032; P-01, P-02; Constitution IV).
- [ ] T107 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/providers/factory.py` (`build_embedding_provider`; `None` si `EMBEDDING_PROVIDER=none`) (FR-032; MVP-12).
- [ ] T108 [P] [US3] Implementar `backend/src/incident_assistant/embeddings/repository.py` (CRUD de `index_documents`/`index_chunks`, sustitución atómica por unidad, consultas de pendientes/fallidas, filtro por modelo activo) (FR-030, FR-031; FR-015).
- [ ] T109 [US3] Implementar `backend/src/incident_assistant/embeddings/service.py` (`EmbeddingService.plan_ticket`, `sync_tickets`, `sync_pending`; texto enviado = `anonymize_for_external`; llamadas solo si falta/`source_text_hash` distinto/cambio de modelo o chunker; corta ante `Unavailable`) — depende de T105–T108 (FR-024–FR-031, FR-019a, FR-032; IMP-05; RA-03 parcial).

### Implementación de US3 — E2: integración en la importación

- [ ] T110 [US3] Integrar el índice en `backend/src/incident_assistant/ingestion/applier.py`: si cambia un texto indexable, borrar chunks de esa unidad y dejar `pending` en la misma transacción; recalcular `is_search_eligible`/`eligibility_changed_at`; crear `index_documents` solo cuando el ticket es o ha sido elegible (FR-024a, FR-029, FR-030) — depende de T109.
- [ ] T111 [US3] Añadir el paso de indexación a `backend/src/incident_assistant/ingestion/service.py` (`sync_tickets` + `sync_pending`, `--no-index`, contadores `tickets_indexed`, `index_failures`, `pending_remaining`, uso del proveedor, cambios de elegibilidad) y reflejarlo en `ingestion/report.py` e `ingestion/jobs.py` (FR-031, FR-039, FR-040; ⚠ P-05, P-10).
- [ ] T112 [US3] Ampliar el planificador y el dry-run con la predicción `would_index` vía `EmbeddingService.plan_ticket` (sin construir el proveedor) y **añadir** a T078 el caso de paridad de contadores de indexación (nuevo test, sin alterar los existentes) (FR-004, SC-003; quickstart A).
- [ ] T113 [US3] Registrar el proveedor en `backend/src/incident_assistant/bootstrap.py` (construcción perezosa: nunca en dry-run ni con `--no-index`) (FR-004, FR-032).
- [ ] T114 [US3] Crear `backend/src/incident_assistant/cli/kb_query.py` (esqueleto con subcomandos y renderizado reutilizando `cli/render.py`) con el subcomando `index-stats` (chunks por `unit_type`, por elegibilidad, por estado y modelo, nº de tickets nunca elegibles con chunks = 0; sin texto) y el wrapper `backend/scripts/kb_query.py` (`contracts/cli-kb-query.md`; SC-005, SC-006; FR-038).
- [ ] T115 [US3] Test de integración `backend/tests/integration/test_index_stats.py` para `index-stats` (conteos exactos tras el dataset de referencia, 0 tickets nunca elegibles con chunks, salida sin texto) (SC-005; FR-020).
- [ ] T116 [US3] Ejecutar T093–T104 y T115 hasta verde; comprobar quickstart B–D con `EMBEDDING_PROVIDER=none` y, si hay `OPENAI_API_KEY`, con proveedor real (opt-in); commit incremental de US3.

**Checkpoint US3**: índice solo con `description`/`summary` de elegibles, idempotente y selectivo; fallos del proveedor recuperables.

---

## Phase 7: User Story 4 — Buscar antecedentes similares y recuperar soluciones por ID (Priority: P2) — Bloque F

**Goal**: `RetrievalService` y `ResolutionService` reutilizables y verificados por pruebas y por `kb_query.py` (`search`, `resolutions`). **Sin endpoints REST** (FR-038).

**Independent Test**: tras importar el dataset de referencia, buscar con texto de un ticket conocido y recuperar resoluciones de los IDs devueltos con procedencia y estado (SC-009a, SC-009b, SC-010; US4-AS1…AS7).

### Tests de US4 (escribir primero)

- [ ] T117 [P] [US4] Test de integración `backend/tests/integration/test_retrieval_search.py` (PG real + proveedor falso): ≤ `top_k` (por defecto 5, máx. 50), orden por similitud con desempate por `ticket_id`, sin tickets repetidos (mejor chunk por ticket), solo elegibles (reabiertos y cancelados fuera), excluye el ticket de consulta, `no_results` con índice vacío/sin umbral (FR-033, FR-034, FR-035, FR-037; SC-005, SC-009b; US4-AS1–AS3, AS7).
- [ ] T118 [P] [US4] Test de integración `backend/tests/integration/test_retrieval_query_handling.py`: `TicketNotFound`, `InvalidSearchRequest` (exactamente uno de `text`/`ticket_id`), umbral opcional, solo chunks del modelo activo, consulta por texto **protegida** (secretos+PII) antes de llegar al proveedor, consulta por ticket usa texto protegido de `summary`+`description` truncado a 8000 (FR-033, FR-019a, FR-035; R-15).
- [ ] T119 [P] [US4] Test de integración `backend/tests/integration/test_resolution_service.py` (PG real): todas las resoluciones vigentes con texto, diagnóstico, procedencia, estado de validación, versión y lote; confirmada (sembrada) con autor e instante y orden confirmadas primero; `no_resolutions` y `ticket_not_found` explícitos; historial de versiones auditable; ninguna importada aparece como confirmada (FR-036, FR-037; SC-010; MVP-05, KB-05; US4-AS4–AS6).
- [ ] T120 [P] [US4] Test unitario `backend/tests/unit/cli/test_kb_query_search_resolutions.py`: opciones `--text`/`--text-file`/`--ticket-id`/`--ticket-key` (exactamente una), `--top-k`, `--min-similarity`, `--with-history`, forma del JSON de `contracts/cli-kb-query.md`, códigos 0/1/2/3 (FR-038).
- [ ] T121 [US4] Test de aceptación `backend/tests/acceptance/test_us4_search_resolutions.py`: US4-AS1…AS7 y SC-009b/SC-010 sobre el dataset de referencia vía `main(argv)` de `kb_query` (FR-033–FR-038; FR-005).
- [ ] T122 [P] [US4] Test opt-in `backend/tests/provider/test_provider_search.py` (`-m provider`, requiere `OPENAI_API_KEY`): importación + búsqueda con embeddings **reales** en dataset controlado; el ticket buscado con su texto indexado aparece entre los resultados por defecto en el 100 % (SC-009a; RA-03 parcial; Constitution IV) y contrato del proveedor (dimensión, lotes, errores).

### Implementación de US4

- [ ] T123 [P] [US4] Implementar `backend/src/incident_assistant/retrieval/models.py` (`SearchRequest`, `SimilarTicket`, `SearchResponse`, errores) según `contracts/service-interfaces.md` §6.
- [ ] T124 [US4] Implementar `backend/src/incident_assistant/retrieval/service.py` (`RetrievalService.search`: búsqueda exacta por coseno `<=>`, `JOIN tickets WHERE is_search_eligible`, mejor chunk por ticket con `row_number()`, exclusión del ticket de consulta, modelo activo, extracto ≤ `SEARCH_EXCERPT_CHARS` del texto protegido, similitud = 1−distancia a 4 decimales) — depende de T123 (FR-033–FR-035, FR-037; RA-03, MVP-04; P-03).
- [ ] T125 [P] [US4] Implementar `backend/src/incident_assistant/resolutions/views.py` (`ResolutionView`, `ResolutionVersionView`, `ResolutionLookup`) según `contracts/service-interfaces.md` §7.
- [ ] T126 [US4] Implementar `backend/src/incident_assistant/resolutions/service.py` (`ResolutionService.get_ticket_resolutions` y `get_resolution_history`, solo lectura relacional, estados `found`/`no_resolutions`/`ticket_not_found`) — depende de T125 (FR-036, FR-037; MVP-05, KB-05, FV-05).
- [ ] T127 [US4] Añadir `search` a `backend/src/incident_assistant/cli/kb_query.py` (consulta protegida antes del proveedor; códigos 0/1; salida text/json) — depende de T114, T124 (FR-033–FR-035, FR-038).
- [ ] T128 [US4] Añadir `resolutions` (con `--with-history`) a `backend/src/incident_assistant/cli/kb_query.py` (ordenación confirmadas primero; `ticket_not_found` ⇒ código 3) — depende de T114, T126 (FR-036, FR-037, FR-038).
- [ ] T129 [US4] Registrar `RetrievalService` y `ResolutionService` en `backend/src/incident_assistant/bootstrap.py`; confirmar que ninguna ruta de `api/app.py` los expone (FR-038; Constitution III).
- [ ] T130 [US4] Ejecutar T117–T121 hasta verde y comprobar quickstart escenario F; opcionalmente `pytest -m provider` (T122) con credenciales.
- [ ] T131 [US4] Commit incremental de US4.

**Checkpoint US4**: búsqueda y recuperación verificadas por CLI y pruebas, sin API REST.

---

## Phase 8: User Story 6 — Informe y trazabilidad de cada ejecución (Priority: P3) — Bloque G

**Goal**: ejecuciones reales persistidas y consultables, estados distinguibles automáticamente, robustez ante concurrencia e interrupciones.

**Independent Test**: dos importaciones reales; `kb_query jobs/job` coherentes con los informes; estados y códigos de salida correctos (US6-AS1…AS3; FR-040, FR-041, FR-043; SC-011).

### Tests de US6 (escribir primero)

- [ ] T132 [P] [US6] Test de integración `backend/tests/integration/test_job_persistence.py`: el job contiene id, ficheros (`inputs` con rol/formato/sha256/tamaño, sin contenido), formato, instantes, `duration_ms`, estado, recuentos y errores/advertencias por registro; dry-run no deja job (FR-040; IMP-07; AC-05 parcial) citando `data-model.md` `ingestion_jobs.status`, `ingestion_jobs.inputs`, `ingestion_jobs.duration_ms`, `ingestion_jobs.counts_detail`.
- [ ] T133 [P] [US6] Test de integración `backend/tests/integration/test_job_status_exit_codes.py`: `completed` ⇒ 0, `completed_with_errors` (rechazos o fallos de indexación, ⚠ P-10) ⇒ 3, `failed` ⇒ 1 (FR-041; US6-AS2).
- [ ] T134 [P] [US6] Test de integración `backend/tests/integration/test_concurrency.py`: dos ejecuciones simultáneas con conexiones separadas (hilos) ⇒ una termina con código 4 `concurrent_run_in_progress` sin job persistido y sin duplicados (FR-043).
- [ ] T135 [P] [US6] Test de integración `backend/tests/integration/test_interruption.py`: excepción/`KeyboardInterrupt` a mitad de lote ⇒ job `interrupted` (código 130), tickets ya confirmados coherentes, reimportación completa el resto sin duplicados; job `running` huérfano marcado `interrupted` por la siguiente ejecución (FR-018, FR-043; US6-AS3).
- [ ] T136 [P] [US6] Test de integración/unit `backend/tests/integration/test_kb_query_jobs.py`: `jobs --limit` y `job --id … --issues` con la forma de `import-report.schema.json`, coherentes con los informes mostrados (FR-040; US6-AS1).
- [ ] T137 [US6] Test de aceptación `backend/tests/acceptance/test_us6_job_traceability.py`: US6-AS1…AS3 y SC-011 (lote generado de ≥ 1.000 tickets en una ejecución sin intervención manual; duración registrada como línea base, **sin umbral**, Constitution I).

### Implementación de US6

- [ ] T138 [P] [US6] Implementar `backend/src/incident_assistant/db/locks.py` (`pg_try_advisory_lock` de sesión con clave fija; liberación segura) (FR-043; R-11).
- [ ] T139 [US6] Ampliar `backend/src/incident_assistant/ingestion/jobs.py`: marcar `interrupted` los jobs `running` huérfanos al obtener el lock, `duration_ms`, `fatal_error_code`, `counts_detail`, uso del proveedor (`embedding_requests`, `embedding_input_tokens`), `app_version` — depende de T138 (FR-040, FR-041; AC-05 parcial).
- [ ] T140 [US6] Ajustar `backend/src/incident_assistant/ingestion/service.py` y `cli/import_tickets.py`: lock antes del job en ejecución real (ocupado ⇒ código 4 sin cambios), captura de `KeyboardInterrupt` ⇒ `interrupted`/130, estados `completed`/`completed_with_errors`/`failed` y códigos 0/3/1 (FR-041, FR-043).
- [ ] T141 [US6] Añadir `jobs` y `job` (`--id`, `--issues`) a `backend/src/incident_assistant/cli/kb_query.py` — depende de T114 (FR-040).
- [ ] T142 [US6] Ejecutar T132–T137 hasta verde, comprobar quickstart G y H y commit incremental de US6.

**Checkpoint US6**: trazabilidad de ejecuciones y robustez operativa verificadas.

---

## Phase 9: Polish y cierre de la feature — Bloque H

**Purpose**: evidencias, regresión, guardas de alcance, documentación y trazabilidad (sin declarar cumplimiento antes de ejecutar).

- [ ] T143 [P] Crear la regresión fijada `backend/tests/regression/test_golden_outputs.py` con ficheros dorados en `backend/tests/fixtures/golden/` (informe normalizado sin ids/tiempos del dataset de referencia y salida del chunker); un cambio de golden exige justificar el cambio de comportamiento (Constitution VI).
- [ ] T144 [P] Guardas de alcance `backend/tests/integration/test_scope_guards.py`: `api/app.py` expone solo `GET /health` (FR-038); `IngestionService` no es importable desde capas de agentes/tools y `cli` no es importado por servicios (FR-005, Constitution III); no hay clientes de red salvo el proveedor de embeddings ni escrituras externas (FR-044; MVP-11, AC-06 parcial); sin dependencias fuera de R-22.
- [ ] T145 [P] Crear la eval `backend/evals/retrieval/{corpus.json,queries.jsonl,run_retrieval_eval.py}`: importa el corpus sintético en BD aislada, ejecuta consultas con proveedor real y publica Recall@K, Precision@K, MRR y auto-recuperación (debe ser 0) en `/reports/evals/retrieval-<timestamp>.json` con modelo, dimensiones, `chunker_version`, hash del dataset y commit; **sin umbrales** (línea base, Constitution I) (RA-05 parcial; R-19).
- [ ] T146 [P] Actualizar `README.md`: sección de importación (`--dry-run`, real, CSV/JSON), consulta `kb_query`, Docker Compose en Windows, variables, limitación conocida de nombres de personas no anonimizados (P-06, riesgo R3), identidad de resoluciones sin `external_id` (riesgo R5) y descripción de `data/samples/` como sintético (RA-01 parcial; SC-012).
- [ ] T147 [P] Documentar en `data/samples/README.md` el procedimiento de regeneración de datasets y recuentos esperados verificados contra T074 y T116 (SC-002, SC-012).
- [ ] T148 `ruff check`, `ruff format --check` y `mypy src` limpios; corregir hallazgos sin relajar reglas (Constitution VI: código limpio).
- [ ] T149 Ejecutar la suite completa `docker compose --profile test run --rm test` generando `reports/junit.xml` y `reports/traceability.json`; comprobar que cada FR/SC/IMP de la tabla de trazabilidad tiene ≥ 1 test `req` (Constitution VI y VII).
- [ ] T150 Ejecutar los escenarios A–H de `quickstart.md` en Windows 11 + Docker Desktop partiendo de BD recién migrada y guardar informes JSON y salidas seleccionadas en `specs/001-ticket-import-indexing/evidence/` (P-13) (SC-001–SC-004, SC-008, SC-010, SC-012 parcial).
- [ ] T151 Ejecutar con credenciales reales `pytest -m provider` (T122) y la eval de T145; registrar modelo, fecha y resultados como **línea base** en `specs/001-ticket-import-indexing/evidence/` (SC-009a; RA-03 y RA-05 parciales; riesgo R8).
- [ ] T152 Validar SC-012: una persona que solo dispone del README ejecuta dry-run e importación real en su primer intento; anotar el resultado en `specs/001-ticket-import-indexing/evidence/sc-012.md`.
- [ ] T153 Solo con autorización explícita (⚠ P-12) y **evidencia ejecutada** de T149–T152: actualizar la matriz de `docs/academic-requirements.md` §6 (spec → plan → tasks → tests → evidencia) para IMP-01…IMP-07, MVP-14 y los parciales (RA-03, MVP-04, MVP-05, MVP-09, MVP-11, MVP-12, AC-02/05/06 parciales); mantener RA-08 «no cubierto» (Constitution VII y X).

**Checkpoint final**: suite verde en Compose, evidencias archivadas, matriz actualizada (si autorizado).

---

## Dependencies & Execution Order

### Dependencias entre fases

- **Phase 1 (A1)** → **Phase 2 (A2/A3)**: A3 (dominio/protección/proveedor base, T030–T042) no necesita BD y puede ejecutarse en paralelo a A2 tras T001–T003.
- **Phase 2** bloquea todas las historias. T043 cierra la fase.
- **US1 (Phase 3)** depende de Phase 2. Es el MVP y base de todo lo demás.
- **US2 (Phase 4)** depende de US1 (planificador y servicio).
- **US5 (Phase 5)** depende de US1; independiente de US2/US3 (salvo T102/T104 que dependen de US3).
- **US3 (Phase 6)** depende de US1 (applier/servicio). **T112** depende además de US2 (paridad dry-run).
- **US4 (Phase 7)** depende de US3 para `RetrievalService` (índice y proveedor) y solo de US1 para `ResolutionService` (T125/T126/T128).
- **US6 (Phase 8)** depende de US1 (jobs mínimos T067); `kb_query jobs/job` (T141) depende del esqueleto T114 (US3).
- **Polish (Phase 9)** depende de las historias que se quieran cerrar; T153 depende de T149–T152.

### Dependencias principales entre tareas (camino crítico)

```text
T001→T002→T004→T005→T010 → T015→T016-T019→T020→T021→T022→T023→T024→T028
T036/T038→T040→T060 (secretos enmascarados antes de persistir)
T055/T056→T057/T058→T060→T061→T065→T068→T069→T070 (US1)
T068→T080 (US2)   T065/T064→T090 (US5)
T109→T110→T111→T112/T113 (US3)  T114→T127/T128/T141 (kb_query)
T124→T127 (search)  T126→T128 (resolutions)
T138→T139→T140 (US6)   T149→T150→T153 (cierre)
```

### Dentro de cada historia

Pruebas (deben fallar) → modelos/lectores → servicios → CLI → verificación y commit.

### Oportunidades de paralelismo

- Setup: T003, T004, T006, T007, T008, T009 en paralelo (tras T001).
- Foundational: modelos T016–T019; soporte de tests T025–T027; dominio y protección T030–T039 y T042 en paralelo; migración T020–T023 es secuencial (mismo fichero).
- US1: todas las pruebas T044–T053 en paralelo; T055/T056/T059 en paralelo; repositorios T062–T064 en paralelo; datasets T071–T073 en paralelo.
- US5: T083–T088 en paralelo. US3: T093–T102 en paralelo; T105–T108 en paralelo. US4: T117–T120 y T122 en paralelo; T123/T125 en paralelo. US6: T132–T136 en paralelo.
- Tras US1, **US2, US5, US3 (E1) y US6 (salvo T141)** pueden desarrollarse por separado.

### Ejemplo de ejecución paralela (US1)

```text
T044 json_reader tests   T045 csv_reader tests   T046 validation tests
T047 planner tests       T048 report tests       T049 CLI args tests
T050 upsert tests        T051 versioning tests   T052 partial-failure tests
```

---

## Implementation Strategy

### MVP primero (US1)

1. Bloque A1 → A2/A3 (Phase 1–2) y verificar T043.
2. Bloque B1 → B2 (US1): importación idempotente funcional.
3. **Parar y validar**: T074 (importar/reimportar con datos de muestra). Primer commit demostrable.

### Entrega incremental (una ejecución de `/speckit-implement` por bloque)

1. **A1 → A2 → A3** (3 ejecuciones; A3 puede ir antes de A2).
2. **B1 → B2** (MVP, 2 ejecuciones).
3. **C (US2)** → **D (US5)**: cierran las historias P1.
4. **E1 → E2 (US3)** → **F (US4)**: cierran las historias P2 (RAG real, con proveedor opt-in).
5. **G (US6)** → **H (Polish)**: cierre, evidencias y trazabilidad.

Cada bloque termina con su checkpoint y un commit incremental; no se pasa al siguiente sin pruebas del bloque en verde. Para controlar consumo, ejecutar `/speckit-implement` indicando únicamente el rango de tareas del bloque.

### Criterios de aceptación por bloque (resumen)

| Bloque | Criterio verificable |
|---|---|
| A1 | `docker compose build` OK; `db` sano; `/health` responde |
| A2 | `alembic upgrade head` idempotente; test de restricciones de BD en verde |
| A3 | Unit de dominio y protección en verde (sin BD) |
| B1/B2 | US1-AS1…AS7 en verde; SC-001, SC-002, SC-004 comprobables con datos de prueba |
| C | US2-AS1…AS3; SC-003 (snapshot idéntico) |
| D | US5-AS1…AS5 (parte local); SC-007; SC-008 parcial |
| E1/E2 | US3-AS1…AS10; SC-005, SC-006; SC-008 completo (T102) |
| F | US4-AS1…AS7; SC-009b, SC-010; SC-009a con `-m provider` |
| G | US6-AS1…AS3; FR-043; SC-011 línea base |
| H | Suite completa verde; evidencias en `specs/…/evidence/`; matriz §6 solo con autorización (P-12) |

---

## Trazabilidad requisitos → tareas (sin declarar cumplimiento)

| Requisitos | Tareas principales |
|---|---|
| FR-001–FR-003, IMP-01, IMP-02, MVP-14 | T044–T049, T054, T055–T058, T068–T070, T074 |
| FR-004, SC-003 | T077–T082, T112 |
| FR-005, FR-044, MVP-11, AC-06 | T009, T070, T088, T144 |
| FR-006–FR-010, FR-014a, FR-014b, IMP-03, SC-001 | T016, T017, T020, T021, T047, T050, T051, T061–T065, T098 |
| FR-011–FR-013, FR-015, MVP-05, MVP-09 | T016–T018, T062–T064, T119 |
| FR-016, FR-017, FR-017a, FR-017b, FR-002a, FR-002b, IMP-04, SC-004 | T030, T031, T044–T046, T055–T060, T054 |
| FR-018, FR-043 | T052, T065, T134, T135, T138–T140 |
| FR-019–FR-021, SC-008 | T036–T041, T060, T083–T091, T102, T104 |
| FR-022, FR-023, IMP-06, KB-03, SC-007 | T017, T021, T064, T083–T085, T090 |
| FR-024–FR-031, IMP-05, MVP-04, KB-04, SC-005, SC-006 | T034, T035, T093, T096–T101, T105, T108–T112, T114, T115 |
| FR-032, MVP-12 | T042, T094, T095, T106, T107 |
| FR-033–FR-038, FV-04, FV-05, RA-03, MVP-05, KB-05, SC-009a/b, SC-010 | T117–T129, T122 |
| FR-039–FR-041, IMP-07, AC-05, SC-011 | T048, T066, T067, T132–T133, T136, T137, T139–T141 |
| FR-042 | T059, T011, T012 |
| Constitution VI (regresión, reproducibilidad en Compose) | T143, T149 |
| RA-01 parcial, RA-06/MVP-10 parcial, SC-012 | T005, T146, T150, T152 |
| RA-05 parcial | T145, T151 |
| RA-08 | No cubierto (dataset real pendiente; los datos de `data/samples/` son sintéticos) |

## Tareas críticas para completar la feature 001

T001–T005, T011, T015–T024, T028, T030, T032, T034, T036, T038, T040, T055–T058, T060, T061, T064, T065, T068–T070 (US1/MVP); T080–T081 (dry-run); T083–T085 (protección de datos humanos); T105–T112 (indexación selectiva); T123–T129 (búsqueda y recuperación); T138–T141 (trazabilidad y concurrencia); T143, T144, T149, T150 (regresión, guardas y evidencia); T153 (matriz, sujeta a autorización).

## Notes

- Este fichero no implementa código; solo planifica. Cada tarea es commiteable de forma incremental y cada fase tiene criterio de verificación propio.
- No se añaden librerías, servicios ni funcionalidades fuera de plan.md; la eval, los datasets y los tests de proveedor reales son opt-in y no forman parte de la suite offline por defecto.
- Ningún requisito se declara cumplido por la existencia de una tarea o prueba: solo tras ejecutar y registrar la evidencia (T149–T153).
