# Contract — CLI administrativa de consulta `scripts/kb_query.py`

**Requisitos**: FR-033–FR-038, FR-040 · RA-03 (parcial), MVP-04, MVP-05, FV-04, FV-05 · SC-005, SC-009a, SC-009b, SC-010

Vía administrativa de demostración y verificación (FR-038). Usa los mismos servicios
(`RetrievalService`, `ResolutionService`) que consumirán en el futuro las tools de los agentes y
FastAPI. **No** expone endpoints REST.

## Subcomandos

### `search` — antecedentes similares (FR-033–FR-035, FR-037)

```powershell
docker compose run --rm api python scripts/kb_query.py search --text "No arranca Outlook tras actualizar Office" --top-k 5
docker compose run --rm api python scripts/kb_query.py search --ticket-key servicenow-demo:INC0001042
docker compose run --rm api python scripts/kb_query.py search --ticket-id 42 --output json
```

| Opción | Descripción |
|---|---|
| `--text TEXT` \| `--text-file PATH` \| `--ticket-id N` \| `--ticket-key SYS:EXT` | Consulta (exactamente una). El texto se protege (secretos + PII) antes de enviarse al proveedor. |
| `--top-k K` | 1..`SEARCH_MAX_TOP_K` (50); por defecto `SEARCH_DEFAULT_TOP_K` (5). |
| `--min-similarity S` | Umbral opcional 0..1; por defecto `SEARCH_MIN_SIMILARITY` (desactivado). |
| `--output {text,json}` | Formato de salida. |

Salida JSON:

```json
{
  "query": {"kind": "ticket", "ticket_id": 42, "source_key": "servicenow-demo:INC0001042", "top_k": 5, "min_similarity": null},
  "embedding_model": "openai:text-embedding-3-small@1536",
  "status": "results",
  "results": [
    {"rank": 1, "ticket_id": 17, "source_key": "servicenow-demo:INC0000917", "similarity": 0.8731,
     "matched_unit_type": "description", "chunk_no": 0, "excerpt": "Outlook se cierra al iniciar … [EMAIL] …"}
  ]
}
```

- `status`: `results` | `no_results` (índice vacío, sin elegibles o ninguno ≥ umbral; `results: []`).
- Garantías: ≤ `top_k` resultados; orden por `similarity` desc (desempate `ticket_id` asc); sin tickets
  repetidos; solo tickets elegibles; nunca el ticket de consulta; extracto del texto **protegido**
  (≤ 300 caracteres).

### `resolutions` — recuperación relacional por ID (FR-036, FR-037)

```powershell
docker compose run --rm api python scripts/kb_query.py resolutions --ticket-id 17
docker compose run --rm api python scripts/kb_query.py resolutions --ticket-key servicenow-demo:INC0000917 --with-history --output json
```

Salida JSON:

```json
{
  "ticket": {"ticket_id": 17, "source_key": "servicenow-demo:INC0000917"},
  "status": "found",
  "resolutions": [
    {"resolution_id": 5, "provenance": "technician_confirmed", "validation_status": "technician_confirmed",
     "solution_text": "…", "diagnosis": "…", "notes": null, "version_no": 1,
     "confirmed_by_user_id": 3, "confirmed_at": "2026-11-30T10:12:00Z"},
    {"resolution_id": 9, "provenance": "imported", "validation_status": "not_validated_by_technician",
     "solution_text": "…", "diagnosis": null, "notes": null, "version_no": 2,
     "source_system": "servicenow-demo", "external_id": "RES-77", "source_ordinal": null,
     "source_validation_status": "approved", "resolved_at_source": "2025-03-02T09:00:00Z",
     "resolved_by_source": "Service Desk L2", "ingestion_job_id": "0193f6c2-…",
     "history": [{"version_no": 1, "superseded_at": "2026-12-01T12:00:00Z", "superseded_by_job_id": "…"}]}
  ]
}
```

- `status`: `found` | `no_resolutions` (lista vacía) | `ticket_not_found`.
- Orden: `technician_confirmed` primero (por `confirmed_at` desc), después `imported` (por
  `external_id`/`source_ordinal`). Solo versiones vigentes; `history` solo con `--with-history`.
- Una importada nunca aparece como confirmada (garantizado además por `CHECK` en base de datos).

### `jobs` / `job` — trazabilidad de ejecuciones (FR-040, US6)

```powershell
docker compose run --rm api python scripts/kb_query.py jobs --limit 10
docker compose run --rm api python scripts/kb_query.py job --id 0193f6c2-... --issues --output json
```

`job` devuelve el registro de `ingestion_jobs` y, con `--issues`, sus `ingestion_job_issues`, con la
misma forma que [import-report.schema.json](./import-report.schema.json).

### `index-stats` — inspección del índice (SC-005, SC-006)

```powershell
docker compose run --rm api python scripts/kb_query.py index-stats --output json
```

Devuelve: chunks por `unit_type`; chunks por elegibilidad del ticket (`eligible` / `not_eligible`);
unidades por `status`; chunks por `embedding_model`; nº de tickets nunca elegibles con chunks (debe ser
0). No devuelve texto.

## Códigos de salida

| Código | Significado |
|---|---|
| `0` | Éxito, incluidas las respuestas explícitas de ausencia (`no_results`, `no_resolutions`). |
| `1` | Error (base de datos, proveedor de embeddings no disponible o no configurado para `search`). |
| `2` | Error de uso. |
| `3` | `ticket_not_found` (consulta por ticket inexistente). |
