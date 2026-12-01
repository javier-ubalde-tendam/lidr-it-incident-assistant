# Research — 001 Importación, almacenamiento e indexación de incidencias IT

**Fecha**: 2026-12-01 · **Fase**: 0 (`/speckit-plan`) · **Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md)

Este documento resuelve las incógnitas del *Technical Context* del plan y justifica cada librería
auxiliar (Constitution, Principio II). Formato por decisión: **Decision / Rationale / Alternatives
considered**. Las decisiones que requieren aprobación del responsable del proyecto se marcan con
**⚠ Aprobación** y se recogen en [plan.md §Decisiones pendientes](./plan.md#decisiones-pendientes-de-aprobación).

Versiones verificadas en PyPI y Docker Hub el 2026-12-01; se fijarán exactamente en `uv.lock`.

---

## R-01 · Runtime Python y gestión de dependencias

- **Decision**: Python **3.14** (imagen `python:3.14-slim-trixie`; `requires-python = ">=3.14,<3.15"`)
  y **uv** (0.13.x) con `pyproject.toml` + `uv.lock` versionado. ✅ Aprobado (P-11, 2026-12-01).
- **Rationale**: el entorno local ya dispone de Python 3.14.7; usar la misma versión en local y en
  contenedor elimina diferencias de comportamiento. Todas las dependencias elegidas publican soporte
  para 3.14. `uv` produce un lockfile multiplataforma reproducible (Windows local + Linux en Docker),
  instala en segundos y gestiona el intérprete si falta.
- **Alternatives considered**: Python 3.13 (más conservador, pero desalineado con el entorno local);
  `pip` + `requirements.txt` (sin lock transitivo real); Poetry (más pesado, sin ventaja aquí).

## R-02 · Acceso a datos: SQLAlchemy 2.1 + psycopg 3 + pgvector-python

- **Decision**: `sqlalchemy` 2.1 (ORM declarativo tipado con `Mapped[...]`, sesión **síncrona**),
  driver `psycopg[binary]` 3.3 (`postgresql+psycopg://`), y `pgvector` 0.5 (tipo `Vector` para
  SQLAlchemy).
- **Rationale**: modelo tipado y migrable, consultas explícitas para el upsert y la búsqueda
  vectorial, y es la combinación estándar con FastAPI en features posteriores. Sesión síncrona: la
  CLI es secuencial y FastAPI puede ejecutar servicios síncronos en su *threadpool*; evita
  complejidad async sin beneficio medible ahora.
- **Alternatives considered**: SQL crudo con psycopg (menos código de librería, pero repositorios y
  mapeos manuales y migraciones a mano); SQLModel (capa extra sobre SQLAlchemy/Pydantic sin valor
  aquí); asyncpg/SQLAlchemy async (complejidad prematura).

## R-03 · Migraciones

- **Decision**: **Alembic** 1.20, migraciones escritas explícitamente (autogenerate solo como ayuda),
  ejecutadas por el servicio one-shot `migrate` de Docker Compose. La migración inicial crea la
  extensión `vector`.
- **Rationale**: estándar de facto con SQLAlchemy; versionado y reproducible (RA-06); permite que
  features posteriores (MVP-13, HITL, agentes) añadan tablas sin rehacer el esquema.
- **Alternatives considered**: `CREATE TABLE` en script de arranque (no versionado); yoyo/sqitch
  (otra herramienta sin ventaja con SQLAlchemy).

## R-04 · PostgreSQL + pgvector

- **Decision**: imagen fijada `pgvector/pgvector:0.8.7-pg18-trixie` (PostgreSQL 18 + pgvector
  0.8.7). Volumen montado en `/var/lib/postgresql` (cambio de PGDATA introducido en las imágenes
  PG18). Puerto publicado solo en `127.0.0.1`.
- **Rationale**: misma instancia para datos relacionales y vectoriales (MVP-03); PG18 es la
  versión estable madura (PG19 es demasiado reciente para el MVP); fijar el tag garantiza
  reproducibilidad.
- **Alternatives considered**: `pg19` (recién publicado, menor recorrido); `pg17` (válido, sin
  ventaja); `latest` (no reproducible).

## R-05 · Validación de registros y configuración

- **Decision**: **Pydantic v2** (2.14) para los modelos de registro (`TicketRecord`,
  `HistoryRecord`, `ResolutionRecord`) y **pydantic-settings** (2.16) para la configuración por
  variables de entorno ([contracts/configuration.md](./contracts/configuration.md)).
  Los errores de Pydantic se traducen a códigos propios **sin incluir el valor de entrada**
  (Pydantic incluye `input` en sus errores por defecto; se descarta explícitamente — FR-020).
- **Rationale**: validación declarativa de tipos/fechas/longitudes; Pydantic ya es dependencia de
  FastAPI, por lo que no añade peso al proyecto global.
- **Alternatives considered**: validación manual (más código y errores); `jsonschema` en tiempo de
  ejecución (el JSON Schema se publica como contrato, pero validar con Pydantic unifica CSV y JSON).

## R-06 · CLI

- **Decision**: **`argparse`** (stdlib). Dos puntos de entrada finos en `backend/scripts/`:
  `import_tickets.py` (nombre de referencia de IMP-01 y `docs/architecture.md` §3) y `kb_query.py`
  (consulta administrativa: `search`, `resolutions`, `jobs`, `job`, `index-stats`). Ambos delegan en
  `incident_assistant.cli.*:main(argv, deps=None)`, que recibe dependencias inyectables para tests.
- **Rationale**: sin dependencia adicional; suficiente para opciones tipadas, subcomandos y ayuda;
  `main(argv)` es trivial de probar en proceso.
- **Alternatives considered**: Typer/Click (mejor ergonomía, pero añade click+rich sin valor
  funcional necesario).

## R-07 · Lectura de ficheros CSV/JSON

- **Decision**: `csv` y `json` de la stdlib. CSV: UTF-8 (se acepta BOM, `utf-8-sig`), separador
  `,`, cabecera obligatoria, opción `--encoding` y `--delimiter` para exportaciones de Excel en
  Windows. JSON: objeto con `schema_version` y `tickets[]` con historial y resoluciones anidados
  ([contracts/batch-file-format.md](./contracts/batch-file-format.md)). Límites: **10.000 tickets
  por lote** (FR-042, configurable) y **50 MB por fichero** (protección de memoria, configurable)
  ⚠ Aprobación (P-08, menor). Lectura completa en memoria (acotada por los límites).
  Las fuentes se abstraen tras un protocolo `BatchReader` → `RawBatch`, de modo que un futuro
  conector ServiceNow produzca el mismo `RawBatch` (Principio V).
- **Rationale**: formatos simples; los límites hacen innecesario el streaming; la abstracción aísla
  la fuente.
- **Alternatives considered**: pandas (dependencia pesada e inferencia de tipos implícita no
  deseada); ijson streaming (innecesario con el límite).

## R-08 · Normalización de estados

- **Decision**: conjunto cerrado `new`, `in_progress`, `on_hold`, `resolved`, `closed`, `canceled`.
  Correspondencia insensible a mayúsculas/acentos/espacios definida en código
  (`domain/status_mapping.py`), que incluye valores ServiceNow (texto y códigos numéricos `1`, `2`,
  `3`, `6`, `7`, `8`) y equivalentes en español/inglés. Estado no reconocido ⇒ registro rechazado
  (`unknown_status`). Se conservan `source_status` (original) y `status` (normalizado).

| Normalizado | Valores de origen aceptados (tras normalizar mayúsculas/acentos) |
|---|---|
| `new` | `new`, `nuevo`, `1` |
| `in_progress` | `in progress`, `in_progress`, `en curso`, `active`, `activo`, `assigned`, `asignado`, `work in progress`, `2` |
| `on_hold` | `on hold`, `on_hold`, `en espera`, `pending`, `pendiente`, `awaiting`, `3` |
| `resolved` | `resolved`, `resuelto`, `6` |
| `closed` | `closed`, `cerrado`, `closed complete`, `7` |
| `canceled` | `canceled`, `cancelled`, `cancelado`, `closed incomplete`, `8` |

- **Rationale**: cumple el supuesto de la spec ("correspondencia definida en el plan"); cubre
  exportaciones habituales de ServiceNow sin acoplar el código a él.
- **Alternatives considered**: fichero de mapeo configurable (útil más adelante; se deja como
  extensión, no se necesita ahora).

## R-09 · Protección de datos (secretos y datos personales)

- **Decision**: módulo propio `protection/` con un **catálogo de detectores por expresiones
  regulares con validadores** y sustitución determinista por marcadores de categoría.
  ✅ Aprobado por el responsable del proyecto el 2026-12-01 (P-06, opción «solo regex»).
  - **Secretos** (FR-019; se enmascaran antes de persistir en *todos* los campos de texto libre:
    `short_description`, `description`, `summary`, contenido de historial, `solution`, `diagnosis`,
    `notes`): pares clave-valor de contraseña (`password|passwd|pwd|contraseña|clave` + `=`/`:`),
    `api[_-]?key|token|secret` + valor, cabeceras `Bearer …`, JWT (`eyJ…​.…​.…`), claves privadas PEM
    (`-----BEGIN … PRIVATE KEY-----` … `END`), prefijos conocidos (`AKIA…`, `ghp_…`, `github_pat_…`,
    `sk-…`, `xox[bp]-…`), cadenas de conexión con credenciales (`AccountKey=`, `Password=`/`Pwd=` en
    connection strings, URIs `scheme://user:pass@host`). Marcador: `[SECRET:<categoría>]`.
  - **Datos personales** (FR-019a; solo en el texto indexado y en el enviado al proveedor): correo,
    teléfono (E.164 y formato español de 9 dígitos), DNI/NIE con letra de control, IBAN con
    validación mod-97, tarjeta con validación Luhn. Marcadores: `[EMAIL]`, `[PHONE]`,
    `[NATIONAL_ID]`, `[IBAN]`, `[CARD]`.
  - IPs, nombres de equipo y rutas **no** se tratan (decisión de Clarify).
  - **Nombres de personas: no se anonimizan** (fuera de las categorías de FR-019a; limitación aceptada
    en P-06). Pueden llegar al texto indexado y a la API de OpenAI; se documenta en el README como
    limitación conocida y se revisará al identificar el dataset real (RA-08).
  - Se registra en el ticket `data_protection_applied` y `protection_categories` (solo categorías) y
    el informe incluye una advertencia por clave/campo/categoría **sin el valor**.
  - El sustituto es determinista ⇒ re-importar el mismo texto produce el mismo resultado y la misma
    huella (idempotencia, SC-001).
- **Rationale**: dependencias cero, comportamiento determinista y probable con tests unitarios por
  detector, adecuado al texto en español. La limitación (recall < 100 % frente a formatos no
  catalogados) se documenta y se mide con el dataset de prueba (SC-008).
- **Alternatives considered**: Microsoft Presidio (NER con spaCy: modelos de cientos de MB, sesgo a
  inglés y no determinismo entre versiones de modelo; sería necesario para anonimizar nombres);
  híbrido determinista para nombres (diccionario + nombres del lote + patrones de contexto),
  descartado en P-06; `detect-secrets` (orientado a ficheros de
  código, sin publicación desde 2024); servicio externo de DLP (fuera de la pila aprobada).

## R-10 · Idempotencia, detección de cambios y dry-run

- **Decision**: separación **planificar / aplicar**.
  1. `ImportPlanner` (sin escrituras) compara cada ticket válido normalizado y protegido con su
     estado almacenado y produce un `TicketChangeSet` (`create` / `update` / `unchanged`, con los
     cambios de historial, resoluciones, elegibilidad e indexación previstos).
  2. `ImportApplier` aplica cada `TicketChangeSet` en una transacción por ticket.
  - **Dry-run = solo planificar** (más predicción de indexación); nunca abre transacciones de
    escritura, no consume secuencias, no crea registro de ejecución y no instancia el proveedor de
    embeddings (FR-004, SC-003). Los recuentos coinciden con la ejecución real porque comparten el
    mismo planificador.
  - Detección de cambios por **huellas SHA-256** de los campos canónicos ya normalizados y
    enmascarados: `tickets.source_fingerprint`, `content_hash` de historial y de versión de
    resolución, `source_text_hash` por unidad indexable. Canonicalización: Unicode NFC, `\r\n`→`\n`,
    *trim*, cadenas vacías → `NULL` en opcionales, fechas en UTC ISO-8601.
  - Un registro sin cambios no produce ninguna escritura (FR-008).
- **Rationale**: garantiza por construcción la equivalencia dry-run/real y evita el falso
  "rollback" (que alteraría secuencias y requeriría llamadas al proveedor).
- **Alternatives considered**: ejecutar la importación dentro de una transacción con `ROLLBACK`
  (consume secuencias, mantiene bloqueos, mezcla efectos); `INSERT … ON CONFLICT DO UPDATE` ciego
  (no distingue omitidos ni versiona resoluciones).

## R-11 · Transacciones, recuperación de errores, interrupciones y concurrencia

- **Decision**:
  - **Una transacción por ticket** (ticket + historial + resoluciones + elegibilidad + invalidación
    de índice) ⇒ FR-018. Un error de persistencia de un ticket lo rechaza (`persistence_error`) sin
    afectar al resto; un error de conexión con la base de datos es fatal y detiene la ejecución.
  - **Errores estructurales** se detectan antes de cualquier escritura de datos (FR-017b).
  - **Concurrencia** (FR-043): `pg_try_advisory_lock` de sesión con clave fija durante toda la
    ejecución real; si está tomado, la segunda ejecución termina con código 4 sin cambios. Las
    restricciones `UNIQUE` actúan como segunda barrera.
  - **Interrupción**: el job se crea en estado `running`; `Ctrl+C` lo marca `interrupted`
    (código 130); si el proceso muere, la siguiente ejecución (ya con el lock) marca como
    `interrupted` cualquier job `running` huérfano. Reimportar el lote completa el resto sin
    duplicados (idempotencia).
  - **Indexación** en fase posterior a la persistencia; un fallo deja el ticket persistido y la
    unidad en `pending`/`failed` (FR-031).
- **Rationale**: atomicidad por ticket exigida por la spec sin bloquear el lote completo; lock de
  aplicación simple sin infraestructura adicional.
- **Alternatives considered**: transacción única por lote (contradice "persistir válidos"); colas o
  brokers (fuera de alcance); `SELECT … FOR UPDATE` por ticket (no evita la doble ejecución completa).

## R-12 · Elegibilidad y recuperabilidad

- **Decision**: `EligibilityPolicy` (función pura, única fuente de verdad) calcula
  `is_search_eligible = (status ∈ {resolved, closed} ∧ description no vacía) ∨ existe resolución
  technician_confirmed`. `canceled` nunca es elegible por la vía de estado. Se persiste en
  `tickets.is_search_eligible` en la misma transacción del ticket.
  - La **recuperabilidad se decide en la consulta** (`JOIN tickets … WHERE is_search_eligible`): al
    reabrir un ticket sus chunks se conservan pero dejan de devolverse, y al volver a ser elegible
    reaparecen sin recalcular (FR-024a) — sin tocar el índice.
  - Contrato para la feature MVP-13 (Flujo D de `docs/architecture.md`): la operación de registro de
    `ResolutionService` notificará a `IngestionService.refresh_ticket(ticket_id)`, que recalcula la
    elegibilidad y delega la indexación selectiva en `EmbeddingService` (indexa solo si falta o
    cambió el texto indexable; registrar una solución no recalcula embeddings).
- **Rationale**: una sola implementación de la regla (Python) que sirve también al dry-run; la
  exclusión por JOIN es inmediata y no requiere reescribir vectores.
- **Alternatives considered**: vista SQL de elegibilidad (duplicaría la regla con la de Python
  necesaria para el dry-run); borrar chunks al reabrir (contradice FR-024a).

## R-13 · Segmentación (chunking)

- **Decision**: segmentador propio, determinista y versionado (`chunker_version = "v1"`), por
  caracteres con cortes jerárquicos: párrafo (`\n\n`) → línea → frase (`[.!?…]` + espacio) →
  espacio → corte duro. `CHUNK_MAX_CHARS = 2000`, `CHUNK_OVERLAP_CHARS = 200`. Un texto ≤ 2000
  caracteres es **una sola unidad** (FR-028; no se fragmenta lo corto). Cada chunk conserva
  `ticket_id`, `unit_type` y `chunk_no`.
- **Rationale**: ~2000 caracteres ≈ 400–600 tokens en español, muy por debajo del límite de 8192
  tokens del modelo y suficientemente focalizado; la mayoría de tickets serán una sola unidad. Sin
  dependencias (no se usa tokenizer). Los valores son parámetros iniciales, ajustables con las evals
  de RA-05, no umbrales de calidad.
- **Alternatives considered**: LangChain/LlamaIndex text splitters (dependencias grandes para ~60
  líneas de lógica); segmentación por tokens con `tiktoken` (acopla al proveedor).

## R-14 · Proveedor de embeddings

- **Decision**: interfaz `EmbeddingProvider` (Protocol) con `model_id`, `dimensions`,
  `embed_documents(texts)` y `embed_query(text)` ([contracts/service-interfaces.md](./contracts/service-interfaces.md)).
  Implementación única en el MVP: `OpenAIEmbeddingProvider` sobre el SDK oficial `openai` (3.x)
  contra la **API de OpenAI** (`EMBEDDING_PROVIDER=openai`). Configuración: **`text-embedding-3-small`,
  1536 dimensiones, distancia coseno**, lotes de 64 textos por petición, timeout 30 s, 3 reintentos
  con *backoff* del propio SDK. Se registran peticiones y tokens de entrada por ejecución (base para
  coste estimado, AC-05). `EMBEDDING_PROVIDER=none` permite persistir sin indexar (las unidades
  quedan pendientes). ✅ **Aprobado por el responsable del proyecto el 2026-12-01 (P-01, P-02)**.
  - El proveedor falso determinista existe **solo en `tests/support/`** y no es seleccionable por
    configuración en producción (Principio IV).
  - `embed_query` separado de `embed_documents` permite proveedores con prefijos asimétricos (p. ej.
    E5: `query:`/`passage:`) sin cambiar servicios.
  - Cambiar de modelo o de `chunker_version` marca las unidades como pendientes y se reindexan en la
    siguiente ejecución (operación explícita, informada en el dry-run); la búsqueda solo usa chunks
    del modelo activo. Cambiar la **dimensión** requiere una migración.
- **Rationale**: `text-embedding-3-small` (vigente a 2026-12, 8192 tokens de entrada, multilingüe)
  es barato (≈ 62.500 páginas/US$ según la documentación oficial), suficiente para textos cortos de
  incidencias y de calidad MTEB cercana a `-large`. 1536 dimensiones es compatible con índices
  pgvector (≤ 2000) si en el futuro se añade HNSW. Los modelos de embeddings de OpenAI están
  normalizados, por lo que el coseno es la métrica recomendada.
- **Alternatives considered**: Azure OpenAI (mismo modelo y SDK, residencia de datos en la UE;
  descartado para el MVP por decisión del responsable, incorporable como nueva implementación de
  `EmbeddingProvider` sin cambiar servicios); `text-embedding-3-large` (3072 dims; ~6,5× coste, supera el límite de
  dimensiones indexables de `vector`); modelo local con `fastembed`/ONNX (p. ej.
  `intfloat/multilingual-e5-large`, 1024 dims): **ningún dato sale del entorno**, sin API key, pero
  añade ~1 GB de modelo e imagen más pesada y menor calidad esperable; `sentence-transformers`
  (requiere PyTorch, imagen de varios GB).

## R-15 · Almacenamiento vectorial y búsqueda

- **Decision**: columna `vector(1536)` en `index_chunks`; distancia coseno (`<=>`, aprobada en P-02); similitud
  publicada = `1 − distancia`. **Búsqueda exacta** (sin índice ANN en el MVP) con una consulta que
  filtra `tickets.is_search_eligible`, excluye el ticket de consulta, restringe al modelo activo,
  toma el mejor chunk por ticket (`row_number() OVER (PARTITION BY ticket_id …)`) y ordena por
  similitud descendente con desempate por `ticket_id` (determinismo). `top_k` por defecto 5, máximo
  50. Umbral mínimo de similitud **opcional y desactivado por defecto** (Principio I: no se inventan
  umbrales; se calibrará con las evals). ⚠ Aprobación (P-03).
  - La consulta por texto se protege (secretos + PII) antes de enviarse al proveedor.
  - La consulta por ticket usa el texto protegido de su `summary` + `description` (truncado a
    8000 caracteres).
- **Rationale**: a la escala del MVP (≤ decenas de miles de chunks) el escaneo exacto cuesta decenas
  de ms, ofrece recall 100 % y resultados deterministas para regresión. Con HNSW + filtros podrían
  perderse resultados o variar el orden. Se documenta el umbral de revisión (≈ 100k chunks o latencia
  medida) para añadir `HNSW (vector_cosine_ops)` con `hnsw.iterative_scan`.
- **Alternatives considered**: HNSW desde el inicio (aproximado; no aporta a esta escala); IVFFlat
  (requiere datos para entrenar listas); producto interno/L2 (coseno es lo recomendado para estos
  modelos).

## R-16 · Resoluciones: identidad, versionado y recuperación por ID

- **Decision**: tabla lógica `ticket_resolutions` (procedencia `imported` | `technician_confirmed`,
  estado de validación ligado a la procedencia por `CHECK`) y `ticket_resolution_versions` con una
  única versión vigente por resolución (índice único parcial). Identidad de la importada: `external_id`
  o, si falta, `ticket + source_system + source_ordinal` (FR-014a). Un cambio de contenido crea la
  versión `n+1` vigente y marca la anterior con `superseded_at` y `superseded_by_job_id` (FR-014b).
  `ResolutionService` recupera por ID mediante SQL, devuelve estado explícito
  (`found` / `no_resolutions` / `ticket_not_found`) y expone el historial de versiones.
- **Rationale**: la restricción a nivel de base de datos hace imposible que una importada figure como
  confirmada (FR-023, SC-010); la tabla de versiones sirve también para las correcciones auditables
  de MVP-13 sin rediseño.
- **Alternatives considered**: tablas separadas para importadas y confirmadas (duplica consultas y
  el contrato de recuperación); JSONB de versiones (peor auditabilidad y restricciones).

## R-17 · Observabilidad, informe y registro de ejecución

- **Decision**: `logging` de la stdlib con formateador JSON propio a `stderr` (sin texto de tickets:
  solo `job_id`, claves de origen, campos, códigos, recuentos y latencias). Informe legible en
  `stdout` y JSON opcional (`--output json`, `--report-file`) según
  [import-report.schema.json](./contracts/import-report.schema.json). Persistencia en
  `ingestion_jobs` + `ingestion_job_issues` (FR-040). Se registra uso del proveedor (peticiones y
  tokens).
- **Rationale**: cumple FR-020/AC-05 sin dependencias; el JSON permite evidencias automatizables.
- **Alternatives considered**: `structlog` (no necesario); Logfire/OpenTelemetry (servicio externo
  no aprobado; existe `LOGFIRE_TOKEN` en `.env`, pero **no se usa en esta feature** — ver P-15).

## R-18 · Estrategia y herramientas de prueba

- **Decision**: `pytest` 9.x, con capas y marcadores:
  - `unit` — lógica pura (lectores, validación, estados, protección, chunker, elegibilidad,
    planificador, informe, CLI parsing). Sin base de datos.
  - `integration` — **PostgreSQL 18 + pgvector reales** (servicio `db` de Compose): migraciones,
    upsert, versionado, preservación, dry-run, concurrencia, índice y búsqueda. Proveedor de
    embeddings falso determinista (hashing de tokens) que registra las llamadas y los textos enviados.
  - `acceptance` — un test por escenario de aceptación de la spec, ejecutando `main(argv)` de las
    CLIs contra la base real con los datasets sintéticos de `data/samples/` (fuente única, montada en `/data`).
  - `provider` — opt-in (requiere credenciales): embeddings reales de extremo a extremo (evidencia de
    RAG real, Principio IV).
  - `regression` — salidas doradas fijadas (informe normalizado del dataset de referencia y salida del
    chunker).
  - Base de datos de pruebas: el fixture de sesión crea una base temporal `ia_test_<uuid>` en el
    servidor de Compose, aplica las migraciones de Alembic y la elimina al final; `TRUNCATE … RESTART
    IDENTITY CASCADE` entre tests. Funciona igual dentro de Compose y desde el host.
  - **Trazabilidad**: marcador `@pytest.mark.req("FR-009", "IMP-03", "SC-001")` y un plugin mínimo
    en `conftest.py` que genera `reports/traceability.json` (requisito → tests → resultado) junto al
    `--junitxml`.
  - Lint/tipos: `ruff` (lint + formato) y `mypy` sobre `src/`.
- **Rationale**: pruebas reales sobre pgvector sin infraestructura adicional; la marca `req` convierte
  la matriz de trazabilidad en un artefacto ejecutable (Principios I, VI, VII).
- **Alternatives considered**: `testcontainers` (necesita socket Docker dentro del contenedor de
  tests; innecesario con Compose); SQLite para tests (no soporta pgvector, falsea el comportamiento);
  `pytest-cov` (opcional, no requerido).

## R-19 · Evals reproducibles y regresión

- **Decision**: `backend/evals/retrieval/` con un corpus etiquetado (`corpus.json`, formato de lote
  del contrato) y `queries.jsonl` (texto de consulta o ticket de consulta + claves relevantes
  esperadas). Script `run_retrieval_eval.py` que importa el corpus en una base aislada, ejecuta las
  consultas con el **proveedor real** y publica **Recall@K, Precision@K, MRR y tasa de
  auto-recuperación (debe ser 0)** en `/reports/evals/retrieval-<timestamp>.json` (volumen `./reports`
  del host) con modelo, dimensiones,
  `chunker_version`, hash del dataset y commit. Sin umbrales de aprobación: la primera ejecución es la
  **línea base** (Principio I). El corpus inicial es sintético y controlado (SC-009a); se sustituirá
  o ampliará con el dataset real autorizado (RA-08).
- **Rationale**: cubre la parte de RA-05 relativa a retrieval y deja preparado el arnés para features
  posteriores.
- **Alternatives considered**: frameworks de eval (Ragas, DeepEval): orientados a generación con LLM,
  innecesarios para métricas de retrieval.

## R-20 · Docker Compose y Windows 11

- **Decision**: `docker-compose.yml` en la raíz con servicios `db`, `migrate` (one-shot),
  `api` y `test` (perfil `test`). Imagen backend multi-stage (`runtime` y `test`) construida con uv.
  `./data` montado como `/data:ro` y `./reports` como `/reports` (informes, JUnit, trazabilidad y
  resultados de evals; ignorado por Git) en `api` y `test`. Variables en `.env` (no versionado) a partir de
  `.env.example`. Para Windows 11 + Docker Desktop (WSL2): comandos PowerShell en el quickstart,
  sin scripts `.sh` (los *entrypoints* son comandos Python, evitando problemas de CRLF), rutas de
  fichero siempre del contenedor (`/data/...`), `tzdata` como dependencia para `zoneinfo` en
  Windows. ✅ P-04 aprobada: contenido mínimo de `api` = `GET /health` básico desde A1.
- **Rationale**: un único comando reproduce el entorno (RA-06, MVP-10); el comando
  `docker compose run --rm api python scripts/import_tickets.py …` coincide con el contrato de
  `docs/architecture.md` §3.
- **Alternatives considered**: servicio separado `cli` (desalineado con la arquitectura); Makefile
  (no nativo en Windows).

## R-21 · Contenido mínimo del servicio `api` en esta feature

- **Decision** (✅ aprobada, P-04): FastAPI 0.165 + uvicorn con **solo `GET /health`**, sin datos de
  tickets. Desde A1 devuelve un estado básico sin acceder a BD ni a migraciones; en A2 añade la
  comprobación de conexión y de revisión de migración. Ningún endpoint de búsqueda, recuperación
  ni importación (FR-038).
- **Rationale**: el servicio `api` es el ancla documentada para los comandos CLI y para las features
  siguientes; un `/health` permite verificar el arranque de Compose.
- **Alternatives considered**: definir `api` sin servidor (solo imagen para `run`) y diferir FastAPI a
  la siguiente feature — válido y aún más mínimo.

## R-22 · Tecnologías explícitamente descartadas

Redis, Celery/RQ, brokers, microservicios, SSO, LangChain/LlamaIndex, bases vectoriales externas
(Qdrant, Chroma…), Presidio, pandas, Typer/Click, testcontainers, índice HNSW inicial y tokenizers de
proveedor. Motivo común: fuera del alcance aprobado (Principios II y VIII) o sin valor proporcional.

---

## Incógnitas resueltas

Todas las entradas `NEEDS CLARIFICATION` del Technical Context quedan resueltas por R-01…R-22.
Las decisiones con ⚠ tienen un valor recomendado aplicado en el diseño y requieren confirmación del
responsable del proyecto antes de `/speckit-implement`. P-01 y P-02 (proveedor, modelo, dimensión y
métrica de embeddings), que condicionaban el esquema, están aprobadas desde el 2026-12-01.
