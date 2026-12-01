# Quickstart — Validación de 001 Importación, almacenamiento e indexación

Guía de validación extremo a extremo en **Windows 11 + Docker Desktop (WSL2) + PowerShell**.
Describe *cómo comprobar* que la feature funciona; los detalles de interfaz están en
[contracts/](./contracts/) y el modelo en [data-model.md](./data-model.md).

> Los datasets de `data/samples/` son **sintéticos** (solo para pruebas y demostración). El dataset
> real autorizado (RA-08) se documentará por separado.

## 1. Prerrequisitos

- Docker Desktop ≥ 4.x con backend WSL2 y `docker compose` v2+.
- Git y PowerShell 5.1 o 7.
- Opcional (desarrollo local sin contenedor): [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv`).
- Para indexar y buscar con embeddings reales: `OPENAI_API_KEY` (modelo `text-embedding-3-small`, P-01).

## 2. Preparación

```powershell
Copy-Item .env.example .env        # solo la primera vez; después edita .env
# Edita .env: POSTGRES_PASSWORD, DATABASE_URL y, si procede, OPENAI_API_KEY
# (o EMBEDDING_PROVIDER=none para validar sin proveedor). Ver contracts/configuration.md.
docker compose build
docker compose up -d db
docker compose run --rm migrate    # alembic upgrade head (crea la extensión vector y las tablas)
```

**Esperado**: `migrate` termina con código 0; repetirlo no cambia nada (migraciones idempotentes).

## 3. Escenarios de validación

Ejecuta los escenarios en orden sobre una base recién migrada. Cada uno indica requisitos cubiertos.

### A. Dry-run sin efectos (US2 · FR-004 · SC-003)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json --dry-run
docker compose run --rm api python scripts/kb_query.py jobs
docker compose run --rm api python scripts/kb_query.py index-stats
```

**Esperado**: informe con `modo=dry_run`, N tickets "creados" previstos y `would_index > 0`;
código 0; `jobs` no muestra ejecuciones; `index-stats` muestra 0 chunks; 0 peticiones al proveedor.

### B. Carga inicial (US1-AS1 · US3-AS1/AS2 · IMP-01, IMP-05)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
```

**Esperado**: mismos recuentos que el dry-run A (N creados, 0 actualizados, 0 omitidos,
0 rechazados); `tickets_indexed` = nº de tickets elegibles del dataset; código 0.

### C. Reimportación idempotente (US1-AS2/AS3 · SC-001 · IMP-03)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.csv `
    --history-file /data/samples/history-initial.csv --resolutions-file /data/samples/resolutions-initial.csv
```

**Esperado** en ambas: 0 creados, 0 actualizados, N omitidos, 0 rechazados, 0 tickets indexados y
**0 peticiones** al proveedor (la versión CSV es el mismo contenido lógico que el JSON).

### D. Lote incremental CSV (US1-AS4/AS6/AS7 · US3-AS3–AS8 · IMP-02)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/incremental/tickets.csv `
    --history-file /data/samples/incremental/history.csv --resolutions-file /data/samples/incremental/resolutions.csv
docker compose run --rm api python scripts/kb_query.py index-stats
```

**Esperado**: M creados y K actualizados según el README del dataset; tickets solo con cambios de
estado/prioridad sin reindexación; descripción modificada ⇒ solo sus unidades regeneradas; ticket
reabierto ⇒ deja de ser recuperable (`became_ineligible ≥ 1`) sin llamadas al proveedor; resolución
modificada ⇒ `new_versions ≥ 1`.

### E. Lote mixto con errores y datos sensibles (US1-AS5 · US5-AS4 · SC-004 · SC-008)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-mixed-invalid.csv `
    --source-system demo --report-file /reports/mixed.json
echo $LASTEXITCODE
```

**Esperado**: código **3** (`completed_with_errors`); cada inválido con fichero, posición o clave, campo,
código y motivo; advertencias `secret_masked`/`pii_anonymized_for_index` **sin valores**; el JSON del
informe (`.\reports\mixed.json` en el host) valida contra
[import-report.schema.json](./contracts/import-report.schema.json).

### F. Búsqueda y recuperación de soluciones (US4 · FR-033–FR-037 · SC-009b · SC-010)

```powershell
docker compose run --rm api python scripts/kb_query.py search --text "Outlook se cierra al abrir tras actualizar Office"
docker compose run --rm api python scripts/kb_query.py search --ticket-key demo:INC0001042 --output json
docker compose run --rm api python scripts/kb_query.py resolutions --ticket-key demo:INC0000917 --with-history
docker compose run --rm api python scripts/kb_query.py resolutions --ticket-id 999999
```

**Esperado**: ≤ 5 resultados ordenados por similitud, sin el ticket de consulta, sin no elegibles;
resoluciones con procedencia `imported`, `not_validated_by_technician`, versión y lote; ticket
inexistente ⇒ `ticket_not_found` y código 3.

### G. Trazabilidad de ejecuciones (US6 · FR-040/FR-041)

```powershell
docker compose run --rm api python scripts/kb_query.py jobs --limit 10
docker compose run --rm api python scripts/kb_query.py job --id <job_id> --issues
```

**Esperado**: una fila por ejecución real (B, C×2, D, E) con estado, instantes, duración y recuentos
coherentes con los informes; los dry-run no aparecen.

### H. Concurrencia (FR-043)

Lanza dos importaciones a la vez en dos terminales. **Esperado**: una termina con código 4
(`concurrent_run_in_progress`) y sin cambios; la otra finaliza normalmente.

## 4. Pruebas automatizadas

```powershell
# Suite completa sin proveedor externo (unit + integration + acceptance + regression) en Compose
docker compose --profile test run --rm test

# Por capas
docker compose --profile test run --rm test pytest -m unit
docker compose --profile test run --rm test pytest -m "integration or acceptance"
docker compose --profile test run --rm test pytest -m regression

# Evidencia de RAG con embeddings reales (requiere credenciales; opt-in)
docker compose --profile test run --rm test pytest -m provider

# Eval de retrieval (línea base; sin umbral de aprobación)
docker compose --profile test run --rm test python -m evals.retrieval.run_retrieval_eval
```

**Esperado**: suite verde; se generan `.\reports\junit.xml` y `.\reports\traceability.json`
(requisito → tests → resultado) y, para la eval, `.\reports\evals\retrieval-<timestamp>.json` con
Recall@K, Precision@K, MRR y tasa de auto-recuperación (0). Las evidencias seleccionadas se copian a
`specs/001-ticket-import-indexing/evidence/` (P-13).

Desarrollo local (opcional, con `db` de Compose en marcha):

```powershell
Set-Location backend
uv sync
$env:DATABASE_URL = "postgresql+psycopg://incidents:<pwd>@localhost:5432/incidents"
uv run pytest -m "unit or integration"
uv run ruff check . ; uv run ruff format --check . ; uv run mypy src
```

## 5. Problemas frecuentes en Windows

| Síntoma | Causa / solución |
|---|---|
| `file_not_found` con ruta `C:\...` | Las rutas son del contenedor: copia el fichero a `.\data\` y usa `/data/...`. |
| `invalid_encoding` con CSV de Excel | Exporta como "CSV UTF-8" o usa `--encoding cp1252` y `--delimiter ";"` si procede. |
| Puerto 5432 ocupado | Cambia `POSTGRES_HOST_PORT` en `.env` y el puerto de `DATABASE_URL` local. |
| Datos de PostgreSQL perdidos tras actualizar la imagen | PG18 usa el volumen en `/var/lib/postgresql`; no cambies el montaje del volumen `pgdata`. |
| `embedding_provider_not_configured` | Define las credenciales del proveedor o usa `EMBEDDING_PROVIDER=none` / `--no-index`. |
