# Data Model — 002 Asistente de incidencias IT (MVP extremo a extremo)

**Fecha**: 2026-12-02 · **Spec**: [spec.md](./spec.md) · **Research**: [research.md](./research.md)
· **Base**: [001 data-model.md](../001-ticket-import-indexing/data-model.md)

Se parte del modelo físico de la feature 001 (8 tablas, sin cambios de semántica) y se añaden solo
las ampliaciones necesarias. Se mantienen sus convenciones: PK `BIGINT GENERATED ALWAYS AS
IDENTITY`; `TIMESTAMPTZ` en UTC; enumeraciones como `VARCHAR` + `CHECK`; FK `ON DELETE RESTRICT`
hacia datos originales y humanos (nunca se borran); `CASCADE` solo en datos de traza derivados.

## 1. Vista general

```mermaid
erDiagram
    users ||--o{ user_sessions : "inicia"
    users ||--o{ analyses : "solicita"
    users ||--o{ approval_decisions : "decide"
    users ||--o{ ticket_resolutions : "confirma (technician_confirmed)"
    users ||--o{ ticket_resolution_versions : "crea / corrige"
    tickets ||--o{ analyses : "se analiza"
    analyses ||--|{ agent_runs : "ejecuta etapa"
    agent_runs ||--o{ tool_calls : "invoca"
    analyses ||--o{ analysis_sources : "usa / cita"
    tickets ||--o{ analysis_sources : "es fuente"
    ticket_resolution_versions ||--o{ analysis_sources : "versión citada"
    analyses ||--o| approval_decisions : "recibe (máx. 1)"
    tickets ||--o{ ticket_resolutions : "tiene (001)"
    ticket_resolutions ||--|{ ticket_resolution_versions : "versiona (001)"
```

| Capa | Tablas | Escribe |
|---|---|---|
| Datos originales (001) | `tickets`, `ticket_journal_entries`, `ticket_resolutions` (`imported`), `ticket_resolution_versions` | Solo la importación (001) |
| Identidad | `users`, `user_sessions` | CLI `manage_users`, `AuthService` |
| Datos derivados de IA | `analyses`, `analysis_sources` | `AnalysisOrchestrator` |
| Trazas | `agent_runs`, `tool_calls` | `AuditRepository` (vía orquestador / `ToolExecutor`) |
| Datos humanos | `approval_decisions`, `ticket_resolutions` (`technician_confirmed`) y sus versiones | `ApprovalService`, `ResolutionService` |
| Índice (001) | `index_documents`, `index_chunks` | `EmbeddingService` |

Correspondencia con `docs/architecture.md` §5: `analyses` ✔; `approval_decisions` ✔;
`agent_runs` / `tool_calls` ✔ (las llamadas al LLM se guardan en `agent_runs.llm_calls`); `users` ✔
(+ `user_sessions`, necesaria para sesiones revocables); `analysis_sources` es nueva (fuentes y
citas con FK). Sin `support_groups` (catálogo derivado, FR-018).

**Conjunto de escritura de la importación**: sin cambios (8 tablas de 001, P-07). Ninguna tabla nueva
es escribible por la importación; todas referencian `tickets` con `RESTRICT`.

## 2. Tablas nuevas

### 2.1 `users` — Usuario de demostración (FR-001–FR-004)

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `username` | VARCHAR(64) | No | `UNIQUE`; `CHECK (username ~ '^[a-z0-9._-]{3,64}$')` (minúsculas). |
| `display_name` | VARCHAR(128) | No | `CHECK (btrim(display_name) <> '')`. |
| `password_hash` | VARCHAR(255) | No | `scrypt$n$r$p$salt$hash` (R-13). Nunca se devuelve ni se registra. |
| `is_active` | BOOLEAN | No | Defecto `true`. |
| `created_at`, `updated_at` | TIMESTAMPTZ | No | |
| `deactivated_at` | TIMESTAMPTZ | Sí | `CHECK (is_active = (deactivated_at IS NULL))`. |

Sin borrado: un usuario con autoría registrada solo se desactiva.

### 2.2 `user_sessions` — Sesión autenticada

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `user_id` | BIGINT → `users` | No | `ON DELETE CASCADE`. |
| `token_hash` | CHAR(64) | No | SHA-256 del token opaco; `UNIQUE`. El token nunca se persiste. |
| `created_at` | TIMESTAMPTZ | No | |
| `expires_at` | TIMESTAMPTZ | No | `created_at + AUTH_SESSION_TTL_MINUTES`; `CHECK (expires_at > created_at)`. |
| `revoked_at` | TIMESTAMPTZ | Sí | `logout`. |

Índice `(user_id)`. Sesión válida ⇔ `revoked_at IS NULL AND expires_at > now() AND users.is_active`.

### 2.3 `analyses` — Análisis (FR-008–FR-012, FR-016, FR-019, FR-021, FR-024)

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `ticket_id` | BIGINT → `tickets` | No | `RESTRICT`. |
| `requested_by_user_id` | BIGINT → `users` | No | `RESTRICT` (FR-002). |
| `status` | VARCHAR(24) | No | `running`, `completed`, `partially_completed`, `limit_reached`, `failed`. |
| `status_reason` | VARCHAR(64) | Sí | Código fijo (`interrupted`, `analysis_timeout`, `llm_unavailable`, `database_error`, …). |
| `requested_at` | TIMESTAMPTZ | No | **Único instante de inicio** (alta = arranque, ejecución síncrona); base de duración, plazos y recuperación. |
| `finished_at` | TIMESTAMPTZ | Sí | `CHECK ((status = 'running') = (finished_at IS NULL))`. |
| `duration_ms` | BIGINT | Sí | Línea base de latencia (SC-001). |
| `execution_token` | UUID | No | Identifica la ejecución propietaria; toda escritura de la ejecución exige `execution_token` igual y `status = 'running'` (evita que una ejecución antigua sobrescriba un análisis interrumpido o terminado). |
| `ticket_fingerprint` | CHAR(64) | No | `tickets.source_fingerprint` al analizar (versión de los campos de origen, FR-012). Semántica de 001: **no incluye el historial**. |
| `history_fingerprint` | CHAR(64) | No | SHA-256 de la lista ordenada `(id, content_hash)` de `ticket_journal_entries` del ticket al iniciar (versión del historial consultado). |
| `catalog_sha256` | CHAR(64) | Sí | Huella del catálogo usado por el Triage (FR-018). |
| `triage_status` | VARCHAR(16) | No | `pending`, `running`, `completed`, `limit_reached`, `failed`, `skipped`. |
| `triage_reason` | VARCHAR(64) | Sí | |
| `triage_result` | JSONB | Sí | `TriageResult` **validado** ([agents-and-tools.md §4](./contracts/agents-and-tools.md#4-salida-del-triage)); solo si `triage_status = 'completed'`. |
| `has_valid_team_proposal` | BOOLEAN | No | Defecto `false`; habilita HITL (FR-030). |
| `investigation_status` | VARCHAR(16) | No | Mismos valores que `triage_status`. |
| `investigation_reason` | VARCHAR(64) | Sí | Incluye `incomplete_evidence` (precondiciones de R-08 no cumplidas tras la reparación). |
| `investigation_result` | JSONB | Sí | `InvestigationResult` validado (§5 del contrato); solo si `completed`. |
| `evidence_situation` | VARCHAR(32) | Sí | `relevant_with_resolutions`, `no_results`, `insufficient_relevance`, `relevant_without_resolutions`, `search_failed` (R-08); `NULL` si la investigación no se completó (nunca se infiere). |
| `config_snapshot` | JSONB | No | **Por agente**: modelo solicitado, razonamiento y límites; además `top_k`, versiones de prompts, modelo de embeddings y `app_version` (FR-045). |
| `input_tokens`, `output_tokens` | INTEGER | No | Totales (defecto 0). |
| `estimated_cost_usd` | NUMERIC(12,6) | Sí | `NULL` si no hay precios configurados. |

Restricciones e índices:

- `CREATE UNIQUE INDEX uq_analyses_running_per_ticket ON analyses (ticket_id) WHERE status = 'running'`
  (un análisis en curso por ticket, FR-012).
- `(ticket_id, requested_at DESC)` (último análisis por ticket).
- `CHECK (triage_result IS NULL OR triage_status = 'completed')`; ídem investigación.
- `CHECK (evidence_situation IS NULL OR investigation_status = 'completed')`.
- `CHECK (NOT has_valid_team_proposal OR triage_status = 'completed')`.

El resumen generado vive **solo** en `triage_result.summary` (FR-019): nunca se copia a
`tickets.summary` ni se indexa (garantizado por diseño y por `CHECK unit_type` de 001).

### 2.4 `agent_runs` — Ejecución de etapa (FR-010, FR-011, FR-042)

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `analysis_id` | BIGINT → `analyses` | No | `CASCADE`. `UNIQUE (analysis_id, agent)`. |
| `agent` | VARCHAR(16) | No | `triage`, `investigator`. |
| `status` | VARCHAR(16) | No | Igual que el estado de etapa. |
| `reason` | VARCHAR(64) | Sí | Código fijo: `invalid_output`, `incomplete_evidence`, `max_iterations`, `max_tool_calls`, `stage_timeout`, `context_budget`, `llm_unavailable`, `llm_rejected`, `interrupted`, … |
| `started_at` / `finished_at` | TIMESTAMPTZ | No / Sí | Inicio y fin de la **etapa**. |
| `duration_ms` | BIGINT | Sí | |
| `iterations`, `tool_calls_count`, `repair_attempts` | INTEGER | No | |
| `model_requested` / `model_returned` | VARCHAR(128) | No / Sí | Reproducibilidad (R-01); configurable por agente. |
| `reasoning_effort` | VARCHAR(16) | No | Razonamiento solicitado (`none`, `low`, `medium`, `high`). |
| `prompt_version` | VARCHAR(32) | No | SHA-256 (12) del prompt. |
| `limits` | JSONB | No | Límites aplicados a la etapa. |
| `context_composition` | JSONB | No | `[{section, chars, items, truncated}]`, **sin texto**. |
| `llm_calls` | JSONB | No | Un elemento **por intento**: `[{seq, attempt, model_returned, status, latency_ms, input_tokens, cached_input_tokens, output_tokens, reasoning_tokens, error_code}]`; `error_code` de catálogo fijo. |
| `validation_summary` | JSONB | Sí | Recuentos: elementos descartados, citas inválidas, fuera de catálogo, comandos generados, `resolution_lookup_missing`, precondiciones R-08 incumplidas. |
| `input_tokens`, `output_tokens` | INTEGER | No | |
| `estimated_cost_usd` | NUMERIC(12,6) | Sí | |

### 2.5 `tool_calls` — Invocación de herramienta (FR-013, FR-015, SC-002)

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `agent_run_id` | BIGINT → `agent_runs` | No | `CASCADE`. `UNIQUE (agent_run_id, seq)`. |
| `seq` | INTEGER | No | Orden dentro de la etapa. |
| `tool_name` | VARCHAR(32) | No | `CHECK (tool_name IN ('get_ticket','get_ticket_history','get_catalog','search_similar_tickets','get_ticket_resolutions','unknown'))`: nunca se guarda literalmente un nombre arbitrario pedido por el modelo. |
| `outcome` | VARCHAR(32) | No | `executed`, `rejected_unknown_tool`, `rejected_unauthorized`, `rejected_out_of_scope`, `rejected_invalid_arguments`, `rejected_limit`, `failed`. |
| `error_code` | VARCHAR(64) | Sí | Catálogo cerrado (`ticket_not_found`, `search_unavailable`, `embedding_timeout`, `db_timeout`, `invalid_arguments`, …); nunca mensajes libres. |
| `arguments` | JSONB | Sí | Solo si los argumentos **validaron**: enteros, booleanos y enumeraciones; los textos se sustituyen por `{"chars": n}`. `NULL` en cualquier rechazo previo a la validación o con argumentos inválidos. |
| `result_status` | VARCHAR(16) | Sí | Estado funcional devuelto: `found`, `not_found`, `results`, `no_results`, `no_resolutions`, `unavailable` (distingue ausencia de datos de fallo, R-08). |
| `result_count` | INTEGER | Sí | |
| `cache_hit` | BOOLEAN | No | Búsqueda reutilizada (R-07). |
| `embedding_requests` | INTEGER | No | Defecto 0. |
| `started_at` | TIMESTAMPTZ | No | |
| `duration_ms` | INTEGER | No | |

### 2.6 `analysis_sources` — Evidencia recuperada y citada (FR-020–FR-024, SC-004, SC-008)

Una fila por ticket antecedente y por versión de resolución **entregados al modelo** por herramientas
en el análisis (tras protección y truncado). Lo recuperado internamente y no entregado no se registra
ni puede citarse.

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `analysis_id` | BIGINT → `analyses` | No | `CASCADE`. |
| `source_kind` | VARCHAR(16) | No | `precedent` \| `resolution`. |
| `ticket_id` | BIGINT → `tickets` | No | `RESTRICT`. Nunca igual a `analyses.ticket_id` (validado en servicio y test). |
| `resolution_id` | BIGINT → `ticket_resolutions` | Sí | `RESTRICT`. |
| `resolution_version_id` | BIGINT → `ticket_resolution_versions` | Sí | `RESTRICT`: la versión citada se conserva aunque se corrija. |
| `version_no` | INTEGER | Sí | |
| `provenance`, `validation_status` | VARCHAR(32) | Sí | Instantánea al recuperar; validada contra la BD al citar. |
| `delivered_to` | VARCHAR(16)[] | No | Agentes a los que se entregó (`triage`, `investigator`). |
| `delivered_truncated` | BOOLEAN | No | El texto entregado se truncó; las citas literales se validan contra lo entregado. |
| `similarity` | NUMERIC(5,4) | Sí | Solo `precedent`. |
| `matched_unit_type` | VARCHAR(16) | Sí | `description` \| `summary`. |
| `excerpt` | TEXT | Sí | Extracto **protegido** del índice para mostrar (resultado de análisis, no traza). |
| `historical_team`, `historical_category`, `historical_priority` | VARCHAR(255/255/64) | Sí | Asignación histórica devuelta al Triage. |
| `relevance` | VARCHAR(16) | Sí | `relevant` \| `not_relevant` (juicio del Investigador). |
| `cited` | BOOLEAN | No | Citada por ≥ 1 elemento validado. |
| `created_at` | TIMESTAMPTZ | No | |

Restricciones:

- `CHECK ((source_kind = 'precedent' AND resolution_version_id IS NULL AND resolution_id IS NULL) OR (source_kind = 'resolution' AND resolution_version_id IS NOT NULL AND resolution_id IS NOT NULL AND version_no IS NOT NULL AND provenance IS NOT NULL))`
- `UNIQUE (analysis_id, ticket_id) WHERE source_kind = 'precedent'`
- `UNIQUE (analysis_id, resolution_version_id) WHERE source_kind = 'resolution'`

Las citas dentro de `investigation_result` referencian estas filas por `(ticket_id)` o
`(resolution_id, version_no)`; `ValidationService` garantiza que toda cita persistida tiene fila
aquí (SC-004 verificable por SQL).

### 2.7 `approval_decisions` — Decisión de asignación (FR-030–FR-032)

| Columna | Tipo | Nulo | Regla |
|---|---|---|---|
| `id` | BIGINT identity | No | |
| `analysis_id` | BIGINT → `analyses` | No | `UNIQUE` (una decisión por análisis), `RESTRICT`. |
| `ticket_id` | BIGINT → `tickets` | No | `RESTRICT` (desnormalizado para consulta). |
| `decided_by_user_id` | BIGINT → `users` | No | `RESTRICT`. |
| `decided_at` | TIMESTAMPTZ | No | |
| `decision` | VARCHAR(16) | No | `approved`, `modified`, `rejected`. |
| `proposed_team` | VARCHAR(255) | No | Instantánea de la propuesta. |
| `proposed_category`, `proposed_priority` | VARCHAR(255/64) | Sí | Informativas. |
| `final_team` | VARCHAR(255) | Sí | |
| `comment` | TEXT | Sí | ≤ 2 000 caracteres; secretos enmascarados. |

Restricciones:

- `CHECK ((decision = 'approved' AND final_team IS NOT NULL AND final_team = proposed_team) OR (decision = 'modified' AND final_team IS NOT NULL AND final_team <> proposed_team AND btrim(coalesce(comment,'')) <> '') OR (decision = 'rejected' AND final_team IS NULL AND btrim(coalesce(comment,'')) <> ''))`
- **Inmutabilidad**: *trigger* `BEFORE UPDATE OR DELETE` que lanza excepción (FR-031).
- La pertenencia de `final_team` al catálogo vigente (**también al aprobar** la propuesta original) y
  la existencia de propuesta válida se validan en `ApprovalService` (dependen de datos de otras
  tablas), con la normalización de R-12.

## 3. Cambios en tablas de la feature 001

### 3.1 `ticket_resolutions`

- **FK** `confirmed_by_user_id → users(id) ON DELETE RESTRICT` (punto de extensión previsto en
  001 §6). La migración falla con mensaje explícito si existieran filas `technician_confirmed`
  huérfanas (no las crea la importación).
- **Índice único parcial** `uq_ticket_resolutions_one_confirmed ON (ticket_id) WHERE provenance =
  'technician_confirmed'` (FR-035: máximo una confirmada vigente; protege del doble envío).
- El `CHECK provenance_validation_consistent` de 001 no cambia.

### 3.2 `ticket_resolution_versions`

| Columna nueva | Tipo | Nulo | Regla |
|---|---|---|---|
| `steps_text` | TEXT | Sí | Pasos realizados (FR-033). Nulo en importadas. |
| `references_text` | TEXT | Sí | Referencias (FR-033). Nulo en importadas. |
| `created_by_user_id` | BIGINT → `users` | Sí | Autor de la versión técnica (FR-035). `RESTRICT`. |
| `change_reason` | VARCHAR(500) | Sí | Motivo de corrección; obligatorio en versiones técnicas `version_no > 1` (servicio + test). |

`content_hash` pasa a cubrir también `steps_text` y `references_text` (sin efecto en importadas,
donde son nulas). `diagnosis` (001) se usa para «diagnóstico o causa»; `notes` sigue reservado a
importadas.

**Vistas de 001 ampliadas de forma compatible**: `ResolutionView` y `ResolutionVersionView` añaden,
al final y con valor por defecto, `version_id`, `steps_text`, `references_text`,
`created_by_user_id` y `change_reason`; los consumidores existentes no cambian.
`ResolutionService.get_resolution_version(resolution_id, version_no)` devuelve una versión concreta
(vigente o histórica), que es la que se muestra para una cita aunque la vigente haya cambiado.

### 3.3 Sin cambios

`tickets`, `ticket_journal_entries`, `index_documents`, `index_chunks`, `ingestion_jobs`,
`ingestion_job_issues`. `tickets.source_fingerprint` se reutiliza con su semántica de 001 (campos de
origen, sin historial); la versión del historial se identifica con `analyses.history_fingerprint`.

## 4. Catálogo derivado (sin tabla)

Vista lógica calculada por `CatalogService` (R-12):

```text
CatalogEntry { dimension: category|priority|team, value: str (btrim), ticket_count: int }
Catalog { categories, priorities, teams, sha256 }
```

Vacíos excluidos; variantes de escritura no se fusionan. Se recalcula en cada consulta (refleja
nuevas importaciones sin pasos manuales). La misma normalización (`btrim`) se aplica en filtros de
consulta, enriquecimiento de antecedentes y validaciones de propuestas y decisiones.

## 5. Reglas de validación

| Entidad | Regla | Requisito |
|---|---|---|
| Login | `username` 3–64 `[a-z0-9._-]`; `password` 1–256 caracteres; error genérico | FR-001 |
| Análisis | Ticket existente; sin otro `running`; proveedor LLM configurado | FR-008, FR-012 |
| Triage | Esquema estricto; valores ∈ catálogo o `null`; ≥ 1 herramienta ejecutada | FR-013, FR-016, FR-017 |
| Investigador | Esquema estricto; P1–P4 de R-08; citas a contenido entregado y coherentes; situación determinista; 0 pasos si insuficiente; comandos solo literales de fuentes entregadas | FR-021–FR-025 |
| Herramientas | Nombre conocido y autorizado; argumentos válidos; IDs dentro del alcance del `EvidenceRegistry`; sin etiquetas del ticket analizado | FR-014, FR-015 |
| Decisión | Análisis con `has_valid_team_proposal`; sin decisión previa; `approved` ⇒ equipo propuesto ∈ catálogo vigente; `modified` ⇒ equipo ∈ catálogo vigente y ≠ propuesto + comentario; `rejected` ⇒ comentario; comentario ≤ 2 000 | FR-030, FR-031 |
| Resolución (alta) | `solution_text` 1–20 000; `diagnosis`, `steps`, `references` ≤ 20 000; secretos enmascarados; sin confirmada previa | FR-033–FR-035 |
| Resolución (corrección) | Igual + `change_reason` 1–500 + `expected_version_no` = vigente | FR-035 |

## 6. Transiciones de estado

### 6.1 Análisis y etapas

```mermaid
stateDiagram-v2
    [*] --> running: POST analyze (alta, triage=pending, investigación=pending)
    running --> completed: triage y investigación completed
    running --> partially_completed: solo una etapa completed
    running --> limit_reached: plazo global agotado
    running --> failed: ninguna etapa completed / error de BD
    running --> failed: interrupted (recuperación tras caída)
```

Etapa: `pending → running → completed | limit_reached | failed`; `pending → skipped` (Investigador
sin texto útil). El Triage validado se persiste antes de iniciar la investigación. Una vez que el
análisis sale de `running` (terminado o `interrupted`), las escrituras de una ejecución anterior se
descartan por la condición `execution_token` + `status = 'running'`.

### 6.2 Decisión

`(sin decisión) → approved | modified | rejected` (terminal, inmutable). Nuevo análisis ⇒ nueva
decisión posible.

### 6.3 Resolución confirmada

`(ninguna) → v1 vigente` (alta) → `v1 superseded` + `v2 vigente` (corrección con motivo y autor).
Efecto colateral: `tickets.is_search_eligible` recalculado en la misma transacción; indexación
selectiva después del commit (`pending` si falla).

### 6.4 Sesión

`activa → revocada (logout) | caducada (expires_at) | inválida (usuario desactivado)`.

## 7. Migraciones

| Revisión | Incremento | Contenido |
|---|---|---|
| `0002_users_sessions` | 1 | `users`, `user_sessions`, FK `ticket_resolutions.confirmed_by_user_id` |
| `0003_analyses_traces` | 2 | `analyses`, `agent_runs`, `tool_calls`, `analysis_sources` |
| `0004_approval_decisions` | 3 | `approval_decisions` + *trigger* de inmutabilidad |
| `0005_confirmed_resolutions` | 4 | Columnas de §3.2 e índice único parcial de §3.1 |

Todas reversibles (`downgrade`); el test de migraciones de 001 (deriva tablas de los modelos ORM)
cubre las nuevas sin cambios.
