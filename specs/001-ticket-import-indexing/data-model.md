# Data Model — 001 Importación, almacenamiento e indexación de incidencias IT

**Fecha**: 2026-12-01 · **Spec**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)

Modelo físico para PostgreSQL 18 + pgvector 0.8.7 (una única instancia, MVP-03). Las migraciones
Alembic crean exactamente estas tablas. Convenciones:

- Claves primarias `BIGINT GENERATED ALWAYS AS IDENTITY` salvo `ingestion_jobs.id` (`UUID`).
- Fechas `TIMESTAMPTZ` en UTC. Enumeraciones como `VARCHAR` + `CHECK` (más fáciles de migrar que los
  `ENUM` nativos).
- Claves foráneas `ON DELETE RESTRICT` sobre datos originales: la importación **nunca borra**
  tickets ni sus datos asociados (FR-010). Solo los datos derivados del índice usan `CASCADE`.
- Los textos persistidos ya tienen los **secretos enmascarados** (FR-019). Los datos personales se
  conservan en el texto original local y solo se anonimizan en `index_chunks.content` y en el texto
  enviado al proveedor (FR-019a).

## 1. Vista general

```mermaid
erDiagram
    ingestion_jobs ||--o{ ingestion_job_issues : "registra"
    tickets ||--o{ ticket_journal_entries : "tiene"
    tickets ||--o{ ticket_resolutions : "tiene"
    ticket_resolutions ||--|{ ticket_resolution_versions : "versiona"
    tickets ||--o{ index_documents : "deriva (solo si es/fue elegible)"
    index_documents ||--o{ index_chunks : "fragmenta"
    ingestion_jobs ||--o{ tickets : "crea/actualiza"
    ingestion_jobs ||--o{ ticket_resolution_versions : "introduce/sustituye"
```

| Capa | Tablas | Origen |
|---|---|---|
| Datos originales (fuente) | `tickets`, `ticket_journal_entries`, `ticket_resolutions` (`imported`), `ticket_resolution_versions` | Lotes CSV/JSON |
| Datos humanos locales (solo lectura en esta feature) | `ticket_resolutions` (`technician_confirmed`) y sus versiones | Feature MVP-13 (futura) |
| Datos derivados | `index_documents`, `index_chunks` | `EmbeddingService` |
| Trazabilidad de importación | `ingestion_jobs`, `ingestion_job_issues` | `IngestionService` |

Correspondencia con el modelo conceptual de `docs/architecture.md` §5: `ticket_journals` →
`ticket_journal_entries`; `documents` → `index_documents`; `chunks` → `index_chunks`. Las entidades
`support_groups`, `analyses`, `approval_decisions`, `agent_runs`, `tool_calls` y `users` **no se crean
en esta feature**; las añadirán sus features mediante nuevas migraciones.

## 2. Tablas

### 2.1 `tickets` — Ticket (incidencia)

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | Identidad interna estable; nunca cambia en actualizaciones (FR-007). |
| `source_system` | VARCHAR(64) | No | Sistema de origen. Patrón `^[A-Za-z0-9._-]{1,64}$`. |
| `external_id` | VARCHAR(128) | No | Identificador externo (p. ej. `INC0012345`). |
| `short_description` | TEXT | No | Título / descripción breve (≤ 1.000 caracteres). |
| `description` | TEXT | No | Descripción (no vacía, ≤ 100.000 caracteres). |
| `summary` | TEXT | Sí | Resumen **de origen** (FR-027). Vacío ⇒ `NULL`. |
| `source_status` | VARCHAR(64) | No | Estado original tal como llega. |
| `status` | VARCHAR(16) | No | Normalizado: `new`, `in_progress`, `on_hold`, `resolved`, `closed`, `canceled` (research R-08). |
| `category` | VARCHAR(255) | Sí | Texto de origen. |
| `priority` | VARCHAR(64) | Sí | Texto de origen (p. ej. `2 - High`). |
| `assignment_group` | VARCHAR(255) | Sí | Equipo de origen (sin catálogo en esta feature). |
| `opened_at`, `resolved_at`, `closed_at` | TIMESTAMPTZ | Sí | Fechas de origen. |
| `source_fingerprint` | CHAR(64) | No | SHA-256 de los campos de origen canonicalizados (detección de "sin cambios", FR-008). |
| `data_protection_applied` | BOOLEAN | No | `true` si se enmascaró algún secreto o se detectaron datos personales. |
| `protection_categories` | TEXT[] | No | Categorías detectadas (p. ej. `{secret:password,pii:email}`), **nunca valores**. |
| `is_search_eligible` | BOOLEAN | No | Calculado por `EligibilityPolicy` (FR-024). |
| `eligibility_changed_at` | TIMESTAMPTZ | Sí | Último cambio de elegibilidad. |
| `created_at`, `updated_at` | TIMESTAMPTZ | No | Auditoría técnica. |
| `created_by_job_id`, `updated_by_job_id` | UUID → `ingestion_jobs` | Sí | Lote que creó / actualizó por última vez. |

Restricciones e índices: `UNIQUE (source_system, external_id)` (FR-006);
`CHECK (status IN (…))`; `CHECK (btrim(description) <> '')`; índice parcial
`(id) WHERE is_search_eligible`.

### 2.2 `ticket_journal_entries` — Entrada de historial (no se indexa)

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `ticket_id` | BIGINT → `tickets` | No | `ON DELETE RESTRICT`. |
| `external_id` | VARCHAR(128) | Sí | Identificador de la entrada en el origen. |
| `entry_type` | VARCHAR(16) | Sí | `comment` \| `work_note`. |
| `author` | VARCHAR(255) | Sí | Autor en el origen. |
| `entry_at` | TIMESTAMPTZ | No | Fecha de la entrada. |
| `content` | TEXT | No | Contenido (secretos enmascarados). |
| `content_hash` | CHAR(64) | No | SHA-256 del contenido canonicalizado. |
| `created_at`, `updated_at` | TIMESTAMPTZ | No | |
| `created_by_job_id`, `updated_by_job_id` | UUID | Sí | |

Identidad sin duplicados entre lotes (FR-012):
`UNIQUE (ticket_id, external_id) WHERE external_id IS NOT NULL` y
`UNIQUE (ticket_id, entry_at, content_hash) WHERE external_id IS NULL`.
Una entrada con `external_id` existente y contenido distinto se actualiza en el sitio (⚠ P-09).

### 2.3 `ticket_resolutions` — Resolución (identidad lógica, no se indexa)

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `ticket_id` | BIGINT → `tickets` | No | `ON DELETE RESTRICT`. |
| `provenance` | VARCHAR(32) | No | `imported` \| `technician_confirmed`. |
| `validation_status` | VARCHAR(32) | No | `not_validated_by_technician` \| `technician_confirmed`. |
| `source_system` | VARCHAR(64) | Sí | Obligatorio si `imported`. |
| `external_id` | VARCHAR(128) | Sí | Identificador de la resolución en el origen. |
| `source_ordinal` | INTEGER | Sí | Orden de aparición dentro del ticket (1..n) si falta `external_id` (FR-014a). |
| `confirmed_by_user_id` | BIGINT | Sí | Autor de la confirmación (MVP-13). La FK a `users` la añadirá esa feature. |
| `confirmed_at` | TIMESTAMPTZ | Sí | Instante de confirmación (MVP-13). |
| `created_at` | TIMESTAMPTZ | No | |
| `created_by_job_id` | UUID | Sí | Lote que la introdujo (solo importadas). |

Restricciones (garantías de base de datos para FR-014, FR-023, SC-010):

- `CHECK ((provenance = 'imported' AND validation_status = 'not_validated_by_technician'
  AND source_system IS NOT NULL AND (external_id IS NOT NULL OR source_ordinal IS NOT NULL)
  AND confirmed_by_user_id IS NULL AND confirmed_at IS NULL)
  OR (provenance = 'technician_confirmed' AND validation_status = 'technician_confirmed'
  AND confirmed_by_user_id IS NOT NULL AND confirmed_at IS NOT NULL))`
- `UNIQUE (ticket_id, source_system, external_id) WHERE provenance = 'imported' AND external_id IS NOT NULL`
- `UNIQUE (ticket_id, source_system, source_ordinal) WHERE provenance = 'imported' AND external_id IS NULL`

La importación **solo** inserta filas `imported` y **nunca** actualiza ni borra filas
`technician_confirmed` (FR-022). Las filas `technician_confirmed` se crean en esta feature únicamente
como datos de prueba.

### 2.4 `ticket_resolution_versions` — Versiones de resolución

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `resolution_id` | BIGINT → `ticket_resolutions` | No | `ON DELETE RESTRICT`. |
| `version_no` | INTEGER | No | 1..n; `UNIQUE (resolution_id, version_no)`. |
| `solution_text` | TEXT | No | Texto de solución (secretos enmascarados). |
| `diagnosis` | TEXT | Sí | Diagnóstico / causa. |
| `notes` | TEXT | Sí | Notas de resolución. |
| `resolved_at_source` | TIMESTAMPTZ | Sí | Fecha en el origen. |
| `resolved_by_source` | VARCHAR(255) | Sí | Responsable en el origen (informativo). |
| `source_validation_status` | VARCHAR(64) | Sí | Estado de validación declarado por el origen; **solo informativo** (nunca equivale a confirmación). |
| `content_hash` | CHAR(64) | No | Huella del contenido de la versión. |
| `is_current` | BOOLEAN | No | `UNIQUE (resolution_id) WHERE is_current` ⇒ una única vigente. |
| `created_at` | TIMESTAMPTZ | No | Instante en que pasó a existir. |
| `created_by_job_id` | UUID | Sí | Lote que la introdujo. |
| `superseded_at` | TIMESTAMPTZ | Sí | Instante de sustitución (FR-014b). |
| `superseded_by_job_id` | UUID | Sí | Lote que la sustituyó. |

`CHECK ((is_current AND superseded_at IS NULL) OR (NOT is_current AND superseded_at IS NOT NULL))`.

### 2.5 `index_documents` — Unidad lógica indexable (dato derivado)

Una fila por ticket y tipo de unidad, creada la primera vez que el ticket es elegible.

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `ticket_id` | BIGINT → `tickets` | No | `ON DELETE CASCADE`. |
| `unit_type` | VARCHAR(16) | No | `CHECK (unit_type IN ('description','summary'))` — MVP-04 garantizado por la base de datos. |
| `source_text_hash` | CHAR(64) | Sí | Huella del texto **protegido** actual de la unidad (`NULL` si vacío). |
| `status` | VARCHAR(16) | No | `pending` \| `indexed` \| `failed` \| `empty`. |
| `embedding_model` | VARCHAR(128) | Sí | Modelo con el que están generados sus chunks (`<provider>:<model>@<dims>`). |
| `chunker_version` | VARCHAR(16) | Sí | Versión del segmentador. |
| `chunk_count` | INTEGER | No | Nº de chunks vigentes. |
| `last_attempt_at` | TIMESTAMPTZ | Sí | |
| `indexed_at` | TIMESTAMPTZ | Sí | |
| `last_error_code` | VARCHAR(64) | Sí | Código del último fallo (sin texto). |
| `last_job_id` | UUID | Sí | |
| `created_at`, `updated_at` | TIMESTAMPTZ | No | |

`UNIQUE (ticket_id, unit_type)`. Índice parcial `(status) WHERE status IN ('pending','failed')`.

### 2.6 `index_chunks` — Fragmento vectorizado (dato derivado)

| Columna | Tipo | Nulo | Descripción / regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `document_id` | BIGINT → `index_documents` | No | `ON DELETE CASCADE`. |
| `ticket_id` | BIGINT → `tickets` | No | Desnormalizado para la búsqueda. |
| `unit_type` | VARCHAR(16) | No | `CHECK (unit_type IN ('description','summary'))`. |
| `chunk_no` | INTEGER | No | 0..n-1; `UNIQUE (document_id, chunk_no)`. |
| `content` | TEXT | No | Texto **protegido** (sin secretos ni datos personales); fuente de los extractos. |
| `content_hash` | CHAR(64) | No | |
| `embedding` | VECTOR(1536) | No | `text-embedding-3-small`, 1536 dims, distancia coseno (aprobado, P-02). |
| `embedding_model` | VARCHAR(128) | No | |
| `created_at` | TIMESTAMPTZ | No | |
| `created_by_job_id` | UUID | Sí | |

Índices: `(ticket_id)`, `(embedding_model)`. **Sin índice ANN** en el MVP (búsqueda exacta, R-15).

### 2.7 `ingestion_jobs` — Ejecución de importación (solo ejecuciones reales)

| Columna | Tipo | Nulo | Descripción |
|---|---|---|---|
| `id` | UUID | No | Identificador de ejecución. |
| `status` | VARCHAR(32) | No | `running`, `completed`, `completed_with_errors`, `failed`, `interrupted`. |
| `started_at`, `finished_at` | TIMESTAMPTZ | No / Sí | |
| `duration_ms` | BIGINT | Sí | Línea base de SC-011. |
| `inputs` | JSONB | No | `[{role, file_name, format, sha256, size_bytes}]` (sin contenido; `role` ∈ `batch`, `tickets`, `history`, `resolutions`). |
| `source_system_param` | VARCHAR(64) | Sí | Valor de `--source-system`. |
| `records_read` | INTEGER | No | Total de registros leídos (tickets + historial + resoluciones). |
| `tickets_created`, `tickets_updated`, `tickets_unchanged`, `records_rejected` | INTEGER | No | Recuentos principales (FR-039). |
| `tickets_indexed`, `index_failures` | INTEGER | No | |
| `warnings_count` | INTEGER | No | |
| `counts_detail` | JSONB | No | Desglose completo según `import-report.schema.json#/$defs/counts`. |
| `embedding_model` | VARCHAR(128) | Sí | |
| `embedding_requests`, `embedding_input_tokens` | INTEGER | No | Uso del proveedor (coste estimado, AC-05). |
| `fatal_error_code` | VARCHAR(64) | Sí | |
| `app_version` | VARCHAR(32) | No | |

### 2.8 `ingestion_job_issues` — Errores y advertencias por registro

| Columna | Tipo | Nulo | Descripción |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `job_id` | UUID → `ingestion_jobs` | No | `ON DELETE CASCADE`. |
| `severity` | VARCHAR(8) | No | `error` \| `warning`. |
| `code` | VARCHAR(64) | No | Catálogo en [contracts/cli-import-tickets.md](./contracts/cli-import-tickets.md#catálogo-de-códigos). |
| `entity` | VARCHAR(16) | No | `file`, `ticket`, `history`, `resolution`, `indexing`. |
| `file_role` | VARCHAR(16) | Sí | `batch` (JSON), `tickets`, `history`, `resolutions` (CSV). |
| `position` | INTEGER | Sí | Fila CSV (1 = primera fila de datos) o índice JSON (1-based). |
| `source_key` | VARCHAR(200) | Sí | `source_system:external_id` del ticket afectado. |
| `field` | VARCHAR(64) | Sí | Campo afectado. |
| `message` | VARCHAR(500) | No | Motivo legible **sin valores** del registro (FR-020). |

## 3. Reglas de validación (FR-016, FR-017)

| Entidad | Obligatorios | Reglas |
|---|---|---|
| Ticket | `source_system` (o `--source-system`), `external_id`, `short_description`, `description`, `status` | Longitudes máximas; `status` reconocible; fechas ISO-8601 o `YYYY-MM-DD HH:MM:SS` (sin zona ⇒ `IMPORT_DEFAULT_TIMEZONE`); clave duplicada en el lote ⇒ todas sus apariciones rechazadas (FR-017a). |
| Historial | clave del ticket, `entry_at`, `content` | `entry_type ∈ {comment, work_note}` si viene; debe referenciar ticket del lote o almacenado (FR-002b); duplicados idénticos se colapsan; mismo `external_id` con contenido distinto en el lote ⇒ ambos rechazados. |
| Resolución | clave del ticket, `solution` | Debe referenciar ticket del lote o almacenado; `external_id` repetido en el mismo ticket ⇒ todas las apariciones rechazadas; cualquier valor de `source_validation_status` se guarda como informativo. |

Un ticket rechazado arrastra su historial y resoluciones del lote (`parent_ticket_rejected`); un
hijo inválido se rechaza individualmente. Campos desconocidos ⇒ advertencia `unknown_field` (una por
fichero y campo).

## 4. Transiciones de estado

### 4.1 Elegibilidad del ticket (FR-024, FR-024a)

```mermaid
stateDiagram-v2
    [*] --> NoElegible: alta con estado abierto/cancelado
    [*] --> Elegible: alta resuelto/cerrado con descripción
    NoElegible --> Elegible: pasa a resuelto/cerrado o recibe resolución confirmada
    Elegible --> NoElegible: reabierto o cancelado (sin resolución confirmada)
    note right of NoElegible
      chunks conservados (si existían)
      pero no recuperables
    end note
```

### 4.2 Unidad indexable (`index_documents.status`)

```mermaid
stateDiagram-v2
    [*] --> pending: ticket elegible por primera vez
    pending --> indexed: embeddings guardados (misma transacción que los chunks)
    pending --> failed: error del proveedor
    failed --> indexed: reintento en una ejecución posterior
    pending --> empty: texto vacío tras protección
    indexed --> pending: cambia el texto (se borran sus chunks) o cambia modelo/chunker
    empty --> pending: el texto vuelve a tener contenido
```

Reglas: sustitución atómica (borrado de chunks antiguos + inserción de nuevos + `status = indexed` en
una transacción, FR-030). Un cambio de texto con el ticket no elegible borra los chunks obsoletos y
deja la unidad en `pending` sin llamar al proveedor; se indexará cuando vuelva a ser elegible.

### 4.3 Resolución importada (FR-014b)

`v1 (vigente)` → contenido distinto en lote posterior → `v1 (superseded_at, superseded_by_job_id)` +
`v2 (vigente)`. Contenido igual ⇒ sin nueva versión. Ausente del lote ⇒ sin cambios.

### 4.4 Ejecución (`ingestion_jobs.status`)

`running` → `completed` | `completed_with_errors` (rechazos o fallos de indexación) | `failed`
(error fatal) | `interrupted` (Ctrl+C o proceso huérfano detectado por la siguiente ejecución).

## 5. Conjunto de escritura permitido a la importación

La importación solo puede escribir en: `tickets`, `ticket_journal_entries`, `ticket_resolutions`
(`provenance = 'imported'`), `ticket_resolution_versions` (de resoluciones importadas),
`index_documents`, `index_chunks`, `ingestion_jobs` e `ingestion_job_issues`. Un test de guarda
verifica este conjunto interceptando las sentencias SQL emitidas (FR-022, ✅ P-07). Las decisiones
humanas y análisis, cuyas tablas aún no existen, se simulan con una tabla sintética con FK a
`tickets` creada **solo en la base de pruebas**, que debe permanecer idéntica tras reimportar.

## 6. Puntos de extensión para features posteriores (no implementados)

| Feature futura | Extensión prevista |
|---|---|
| MVP-13 Registro de resoluciones | Tabla `users`; FK `ticket_resolutions.confirmed_by_user_id`; columnas de motivo/autor de corrección en `ticket_resolution_versions`; notificación a `IngestionService.refresh_ticket`. |
| HITL / análisis / agentes | Tablas `analyses`, `approval_decisions`, `agent_runs`, `tool_calls` con FK `RESTRICT` a `tickets` (la importación nunca borra tickets). |
| ServiceNow | Nuevo `BatchReader` que produce el mismo `RawBatch`; `source_system = 'servicenow'`. |
| Escala | Índice `HNSW (embedding vector_cosine_ops)` y `hnsw.iterative_scan`. |
| Permisos | Metadatos/ACL en `index_chunks` cuando exista control de acceso corporativo. |
