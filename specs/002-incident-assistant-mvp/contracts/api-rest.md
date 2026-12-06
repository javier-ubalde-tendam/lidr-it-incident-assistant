# Contract — API REST (FastAPI)

**Requisitos**: FR-001–FR-012, FR-030–FR-036, FR-039–FR-043 · RA-02, MVP-02, MVP-15 · Constitution III

Contrato funcional de la API consumida exclusivamente por Streamlit. FastAPI publica además el
esquema OpenAPI generado (`/openapi.json`), que debe coincidir con este documento. Todas las rutas
de negocio llevan el prefijo `/api/v1`, aceptan y devuelven JSON UTF-8 y exigen
`Authorization: Bearer <token>` salvo `POST /auth/login` y `GET /health`.

Reglas generales:

- **Sin LLM** en todas las rutas salvo `POST /tickets/{ticket_id}/analyze` (Flujo B). Las demás
  invocan servicios deterministas directamente (Constitution III). **Sin LLM no implica sin
  proveedores de IA**: `POST`/`PUT /tickets/{ticket_id}/resolution` pueden invocar el proveedor de
  embeddings para refrescar el índice (Flujo D). Consultas, catálogo, autenticación y decisiones no
  invocan ningún proveedor.
- El **autor** de cualquier escritura es siempre el usuario autenticado; ningún cuerpo acepta
  campos de autoría (FR-002).
- **Sin** endpoints de chat, preguntas libres, búsqueda semántica libre ni importación (FR-041).
  Lista blanca exacta en §9 (guarda R-21).
- Fechas ISO-8601 con zona (UTC). IDs internos enteros; `source_key = "source_system:external_id"`.

## 1. Errores

Formato único (también para errores de validación de FastAPI, reescritos):

```json
{"error": {"code": "ticket_not_found", "message": "El ticket no existe.", "details": []}}
```

`details`: lista de `{"field": "body.comment", "code": "required"}`; nunca incluye valores
recibidos.

| HTTP | `code` | Cuándo |
|---|---|---|
| 401 | `invalid_credentials` | Login incorrecto (mensaje genérico, no indica qué dato falla). |
| 401 | `not_authenticated` | Token ausente, inválido, caducado, revocado o usuario desactivado (mensaje único). |
| 404 | `ticket_not_found`, `analysis_not_found`, `resolution_not_found` | Recurso inexistente. |
| 409 | `analysis_in_progress` | Ya hay un análisis `running` del ticket (`details` incluye `analysis_id`). |
| 409 | `decision_already_exists` | El análisis ya tiene decisión (`details` incluye `decision_id`). |
| 409 | `no_valid_proposal` | El análisis no tiene propuesta de equipo válida. |
| 409 | `confirmed_resolution_exists` | Alta de resolución cuando ya existe una confirmada. |
| 409 | `version_conflict` | `expected_version_no` ≠ versión vigente. |
| 422 | `validation_error` | Cuerpo/consulta inválidos; comentario obligatorio ausente; equipo fuera del catálogo vigente (`details[].code = team_not_in_catalog`, también al aprobar). |
| 503 | `llm_not_configured` | `LLM_PROVIDER=none` al solicitar un análisis. |
| 503 | `database_unavailable` | Almacén no disponible (sin estados parciales). |
| 500 | `internal_error` | Error inesperado (sin detalles internos). |

## 2. Autenticación

### `POST /api/v1/auth/login`

```json
// petición
{"username": "ana.tecnica", "password": "••••••••••••"}
// 200
{"access_token": "<opaco>", "token_type": "bearer", "expires_at": "2026-12-02T19:00:00Z",
 "user": {"id": 1, "username": "ana.tecnica", "display_name": "Ana Técnica"}}
```

### `POST /api/v1/auth/logout` → `204` (revoca la sesión actual)

### `GET /api/v1/auth/me` → `200 {"id", "username", "display_name"}`

## 3. Catálogo

### `GET /api/v1/catalog`

```json
{"categories": [{"value": "Red", "ticket_count": 41}],
 "priorities": [{"value": "2 - High", "ticket_count": 12}],
 "teams": [{"value": "Network Support", "ticket_count": 33}],
 "sha256": "…"}
```

Derivado de los tickets almacenados (FR-018). Usado por los filtros y por el formulario de
modificación HITL.

## 4. Tickets (Flujo A, sin LLM ni proveedores de IA)

### `GET /api/v1/tickets`

Consulta: `q` (≤ 200; coincide con `external_id` o `short_description`, sin distinguir mayúsculas,
comodines escapados), `status` (normalizado de 001), `priority`, `category`, `team` (valores del
catálogo; se comparan con `btrim(columna)`, misma normalización que el catálogo, research R-12),
`has_analysis` (bool; `true` ⇒ tickets con ≥ 1 análisis —ninguno mientras no existan análisis, en el incremento 1—; `false` ⇒ el resto, combinado con los demás filtros; nunca se ignora), `page` (≥ 1), `page_size` (1–100, defecto 25). Orden:
`opened_at DESC NULLS LAST, id DESC`.

```json
{"items": [{"id": 17, "source_key": "demo:INC0001017", "external_id": "INC0001017",
            "short_description": "VPN no conecta", "status": "new", "priority": "2 - High",
            "category": "Red", "assignment_group": "Network Support", "opened_at": "…",
            "has_analysis": true}],
 "page": 1, "page_size": 25, "total": 134}
```

### `GET /api/v1/tickets/{ticket_id}`

```json
{"ticket": {"id": 17, "source_key": "…", "external_id": "…", "short_description": "…",
            "description": "…", "summary": "…", "source_status": "…", "status": "new",
            "category": "…", "priority": "…", "assignment_group": "…",
            "opened_at": "…", "resolved_at": null, "closed_at": null,
            "is_search_eligible": false, "data_protection_applied": true},
 "history": [{"entry_type": "work_note", "author": "…", "entry_at": "…", "content": "…"}],
 "history_truncated": false,
 "resolutions": [{"resolution_id": 5, "provenance": "imported",
                  "validation_status": "not_validated_by_technician", "version_no": 1,
                  "solution_text": "…", "diagnosis": "…", "steps_text": null,
                  "references_text": null, "confirmed_by": null, "confirmed_at": null}],
 "latest_analysis": {"id": 9, "status": "completed", "requested_at": "…",
                     "triage_status": "completed", "investigation_status": "completed",
                     "evidence_situation": "relevant_with_resolutions",
                     "ticket_changed_since_analysis": false, "changed_parts": []},
 "latest_decision": {"decision": "modified", "final_team": "…", "decided_at": "…",
                     "decided_by": {"id": 2, "display_name": "…"}}}
```

`history`: las 50 entradas más recientes. `resolutions`: versiones vigentes, confirmadas primero
(orden de `ResolutionService` de 001); `confirmed_by` = `{"id", "display_name"}`. `latest_*` son
`null` si no existen. `ticket_changed_since_analysis` es `true` si cambió `tickets.source_fingerprint`
(campos de origen) **o** la huella del historial respecto a `analyses.ticket_fingerprint` /
`analyses.history_fingerprint`; se acompaña de `changed_parts: ["ticket" | "history"]` (lista vacía si no hubo cambios; también
presente en `AnalysisSummary` y `AnalysisDetail`).

## 5. Análisis (Flujo B, IA)

### `POST /api/v1/tickets/{ticket_id}/analyze`

Sin cuerpo. Ejecuta el workflow de forma **síncrona** y acotada (research R-05) y responde al
terminar con `201` y el `AnalysisDetail` (también si el estado final es `partially_completed`,
`limit_reached` o `failed`: el análisis existe y se describe). Errores previos al alta: `404`,
`409 analysis_in_progress`, `503 llm_not_configured`.

**Ejecución que pierde la propiedad** (`StaleExecution`): si mientras se ejecuta la
recuperación cierra ese análisis como `failed`/`interrupted`, la ejecución se aborta sin
escribir más y la ruta responde igualmente `201` con el `AnalysisDetail` **de ese
análisis** (creado y posteriormente cerrado: `status = failed`, `status_reason =
interrupted`), nunca el de otro análisis posterior del mismo ticket.

### `GET /api/v1/tickets/{ticket_id}/analyses?latest=<bool>`

Lista de `AnalysisSummary` (más reciente primero); `latest=true` devuelve como máximo uno.

### `GET /api/v1/analyses/{analysis_id}` → `AnalysisDetail`

```json
{"id": 9, "ticket_id": 17, "status": "partially_completed", "status_reason": null,
 "requested_by": {"id": 1, "display_name": "…"}, "requested_at": "…", "finished_at": "…",
 "duration_ms": 41230, "ticket_changed_since_analysis": false, "changed_parts": [],
 "triage": {"status": "completed", "reason": null,
            "result": {"summary": "…",
                       "category": {"value": "Red", "justification": "…"},
                       "priority": {"value": "2 - High", "justification": "…"},
                       "team": {"value": "Network Support", "justification": "…"},
                       "precedent_ticket_ids": [41, 52],
                       "uncertainties": ["…"], "missing_information": []},
            "has_valid_team_proposal": true},
 "investigation": {"status": "failed", "reason": "llm_unavailable", "result": null,
                   "evidence_situation": null, "evidence_level": null},
 "sources": [{"source_kind": "precedent", "ticket_id": 41, "source_key": "…",
              "similarity": 0.8123, "matched_unit_type": "description", "excerpt": "…",
              "relevance": "relevant", "cited": true, "delivered_to": ["triage", "investigator"]},
             {"source_kind": "resolution", "ticket_id": 41, "resolution_id": 5,
              "version_no": 2, "provenance": "technician_confirmed",
              "validation_status": "technician_confirmed", "cited": true,
              "origin": "technician_confirmed", "is_current_version": false,
              "version": {"solution_text": "…", "diagnosis": "…", "steps_text": "…",
                          "references_text": null, "created_at": "…"}}],
 "decision": null,
 "usage": {"input_tokens": 9120, "output_tokens": 1430, "estimated_cost_usd": 0.016}}
```

`investigation.result` (cuando `completed`):

```json
{"precedents": [{"ticket_id": 41, "relevance": "relevant", "relevance_reason": "…"}],
 "possible_causes": [{"description": "…", "citations": [{"kind": "ticket", "ticket_id": 41}]}],
 "steps": [{"description": "…",
            "citations": [{"kind": "resolution", "ticket_id": 41, "resolution_id": 5, "version_no": 2}],
            "quoted_reference": "ipconfig /flushdns"}],
 "insufficient_evidence_explanation": null}
```

`evidence_level` = `sufficient` solo con `relevant_with_resolutions`; `evidence_situation` es `null`
si la investigación no se completó (p. ej. `reason = incomplete_evidence`). Cada fuente de tipo `resolution` incluye `origin ∈ {technician_confirmed, imported,
synthetic_unreviewed}`, derivado de la procedencia y de `source_validation_status` de la versión
citada: es lo que permite a la UI identificar explícitamente las resoluciones sintéticas sin
revisar. Para cada resolución
citada, `version` contiene el texto de **esa versión concreta** (vigente o histórica, obtenido con
`ResolutionService.get_resolution_version`). La UI muestra estos textos como resultados de IA
(FR-040) y `quoted_reference` como «referencia histórica citada», nunca como comando a ejecutar.

### `GET /api/v1/analyses/{analysis_id}/trace` → `AnalysisTrace` (US6, FR-042)

```json
{"analysis_id": 9, "status": "…",
 "config": {"agents": {"triage": {"model": "gpt-6-luna", "reasoning_effort": "low", "limits": {}},
                       "investigator": {"model": "gpt-6-luna", "reasoning_effort": "low", "limits": {}}},
            "prompt_versions": {"triage": "…", "investigator": "…"},
            "embedding_model": "openai:text-embedding-3-small@1536", "app_version": "0.2.0"},
 "stages": [{"agent": "triage", "status": "completed", "reason": null, "duration_ms": 9100,
             "iterations": 2, "repair_attempts": 0, "model_requested": "gpt-6-luna",
             "model_returned": "…", "reasoning_effort": "low",
             "context_composition": [{"section": "ticket", "chars": 1840, "items": 1, "truncated": false}],
             "llm_calls": [{"seq": 1, "attempt": 1, "model_returned": "…", "status": "ok",
                            "latency_ms": 2100, "input_tokens": 2100, "cached_input_tokens": 0,
                            "output_tokens": 120, "reasoning_tokens": 64, "error_code": null}],
             "tool_calls": [{"seq": 1, "tool_name": "search_similar_tickets", "outcome": "executed",
                             "result_status": "results",
                             "arguments": {"query_source": "analyzed_ticket", "top_k": 5},
                             "result_count": 5, "cache_hit": false, "embedding_requests": 1,
                             "duration_ms": 420, "error_code": null}],
             "validation_summary": {"invalid_citations": 0, "out_of_catalog": 0},
             "input_tokens": 2100, "output_tokens": 120, "estimated_cost_usd": null}]}
```

Sin textos libres, prompts ni respuestas del proveedor (FR-029); `tool_name` es siempre un nombre de
herramienta existente o `unknown`, y `error_code` pertenece a un catálogo fijo. La protección es
**por clave y por valor**: solo se publican claves de un conjunto fijo y, de sus valores, números,
booleanos o códigos cortos sin espacios (p. ej. `gpt-6-luna`, `openai:text-embedding-3-small@1536`);
cualquier otro texto almacenado se sustituye por `null`.

## 6. Decisión de asignación (HITL, sin LLM ni proveedores de IA)

### `POST /api/v1/analyses/{analysis_id}/decision`

```json
{"decision": "modified", "final_team": "Service Desk", "comment": "Primero lo valida Service Desk."}
```

`decision ∈ {approved, modified, rejected}`. `approved`: `final_team` ausente o igual al propuesto,
y el equipo propuesto **debe seguir en el catálogo vigente**; `comment` opcional. `modified`:
`final_team` ∈ catálogo vigente y distinto del propuesto; `comment` obligatorio. `rejected`: sin
`final_team`; `comment` obligatorio. `comment` ≤ 2 000. Comparaciones con la normalización del
catálogo (`btrim`). Respuesta `201`:

```json
{"id": 3, "analysis_id": 9, "ticket_id": 17, "decision": "modified",
 "proposed": {"team": "Network Support", "category": "Red", "priority": "2 - High"},
 "final_team": "Service Desk", "comment": "…",
 "decided_by": {"id": 1, "display_name": "…"}, "decided_at": "…"}
```

Errores: `404`, `409 no_valid_proposal`, `409 decision_already_exists`, `422`. No modifica el ticket
ni escribe en sistemas externos (FR-032).

## 7. Resoluciones confirmadas (Flujo D, sin LLM; puede usar el proveedor de embeddings)

### `GET /api/v1/tickets/{ticket_id}/resolution`

Resolución `technician_confirmed` con **todas** sus versiones (vigente primero); `404
resolution_not_found` si no existe.

```json
{"resolution_id": 12, "ticket_id": 17, "provenance": "technician_confirmed",
 "validation_status": "technician_confirmed", "current_version_no": 2,
 "versions": [{"version_no": 2, "is_current": true, "solution_text": "…", "diagnosis": "…",
               "steps_text": "…", "references_text": null, "change_reason": "…",
               "created_by": {"id": 1, "display_name": "…"}, "created_at": "…",
               "superseded_at": null}]}
```

### `POST /api/v1/tickets/{ticket_id}/resolution` (alta)

```json
{"solution_text": "…", "diagnosis": "…", "steps_text": "…", "references_text": "…"}
```

Solo `solution_text` obligatorio (1–20 000); resto opcionales (≤ 20 000). Respuesta `201`:

```json
{"resolution": {"…": "igual que GET"},
 "indexing": {"status": "indexed", "eligible": true, "code": null}}
```

`indexing.status ∈ {indexed, unchanged, pending, disabled}`: `pending` si el proveedor de
embeddings falló (la resolución **está** persistida, FR-036); `disabled` con
`EMBEDDING_PROVIDER=none`. Errores: `404`, `409 confirmed_resolution_exists`, `422`.

### `PUT /api/v1/tickets/{ticket_id}/resolution` (corrección)

```json
{"expected_version_no": 1, "change_reason": "Faltaba el paso de reinicio.",
 "solution_text": "…", "diagnosis": null, "steps_text": "…", "references_text": null}
```

Crea la versión `expected_version_no + 1` como vigente y conserva la anterior. `change_reason`
obligatorio (1–500). Respuesta `200` con el mismo formato que el alta. Errores: `404`,
`409 version_conflict`, `422`.

## 8. Salud

`GET /health` (sin autenticación): sin cambios de contrato respecto a 001 (estado técnico, sin datos
de tickets).

## 9. Lista blanca exacta de rutas (guarda R-21)

Pares **método + ruta** del estado final. La lista blanca del test evoluciona con los incrementos:
cada incremento añade solo sus pares (inc. 1: salud, auth, catálogo y tickets; inc. 2: análisis y
traza; inc. 3: decisión; inc. 4: resolución).

| Método | Ruta |
|---|---|
| GET | `/health` |
| POST | `/api/v1/auth/login` |
| POST | `/api/v1/auth/logout` |
| GET | `/api/v1/auth/me` |
| GET | `/api/v1/catalog` |
| GET | `/api/v1/tickets` |
| GET | `/api/v1/tickets/{ticket_id}` |
| POST | `/api/v1/tickets/{ticket_id}/analyze` |
| GET | `/api/v1/tickets/{ticket_id}/analyses` |
| GET | `/api/v1/analyses/{analysis_id}` |
| GET | `/api/v1/analyses/{analysis_id}/trace` |
| POST | `/api/v1/analyses/{analysis_id}/decision` |
| GET | `/api/v1/tickets/{ticket_id}/resolution` |
| POST | `/api/v1/tickets/{ticket_id}/resolution` |
| PUT | `/api/v1/tickets/{ticket_id}/resolution` |

Más las rutas de documentación de FastAPI (`/openapi.json`, `/docs`); la API solo se publica en
`127.0.0.1`.
