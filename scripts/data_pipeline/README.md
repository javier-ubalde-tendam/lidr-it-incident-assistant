# Pipeline de preparación e ingesta de datasets

Herramienta auxiliar (fuera de Spec Kit y del código de negocio del backend) que transforma datasets
de tickets al **modelo canónico existente** de la feature 001 (lote JSON `schema_version` 1.0,
[contrato](../../specs/001-ticket-import-indexing/contracts/batch-file-format.md)) y los importa con la
CLI ya existente `backend/scripts/import_tickets.py`. Solo biblioteca estándar de Python 3.14; no accede
a la base de datos ni a proveedores de IA durante la preparación.

```text
CSV originales ──► adapters/<origen>.py ──► selección ──► lotes JSON + manifiesto + informe
(solo lectura)       (única parte propia          (común)        (data/canonical/…)
                      de cada dataset)
                                                          import_batches.ps1 ──► import_tickets.py --dry-run | --no-index
```

| Fichero | Función |
|---|---|
| `prepare_dataset.py` | CLI común. |
| `adapters/base.py` | Interfaz (`DatasetAdapter`, `TicketCandidate`, `Extraction`). |
| `adapters/__init__.py` | Registro explícito de adaptadores (`ADAPTERS`). |
| `adapters/mendeley.py` | Adaptador de Mendeley Help Desk Tickets. |
| `common/` | Normalización, límites de 001, selección, lotes, informes, resoluciones revisadas y orquestación. |
| `import_batches.ps1` | Wrapper PowerShell de la CLI de importación (Docker Compose). |
| `synthesize_resolutions.py` | Genera resoluciones **sintéticas** (`synthetic_unreviewed`) con OpenAI; ver [docs/ingestion-pipeline.md](../../docs/ingestion-pipeline.md#41-generación-de-resoluciones-sintéticas-synthesize_resolutionspy). |
| `tests/` | Pruebas unitarias con fixtures sintéticos. |

## Uso

```powershell
# 1. Análisis del origen (no escribe nada; JSON por stdout)
python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley --analyze

# 2. Lote piloto reproducible de 30 tickets
python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley `
    --output data/canonical/mendeley/pilot-v1 --limit 30

# 3. Validación sin escribir en la base de datos (dry-run, por defecto)
.\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json

# 4. Importación real (solo con -Apply; sin indexación y sin proveedor de embeddings)
.\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json -Apply
```

Opciones de `prepare_dataset.py`: `--adapter`, `--input`, `--output`, `--limit`, `--batch-size`
(1–10.000, por defecto 500), `--seed` (por defecto 1), `--dataset-version` (por defecto, nombre del
directorio de salida), `--analyze`, `--overwrite`, `--reviewed-resolutions`.

Garantías:

- Los ficheros de entrada solo se leen.
- Mismo origen + misma configuración ⇒ mismos tickets, identificadores y bytes (no hay marcas de tiempo
  en lotes, manifiesto ni informe). Con `--limit`, la selección reparte los tickets por estratos
  (tipo, prioridad, resolución de origen) en round-robin ordenado por `sha256(seed:external_id)`, de modo
  que no depende del orden de los ficheros y cubre también los estratos poco frecuentes.
- No se sobrescriben resultados existentes: hace falta `--overwrite` (solo borra `batch-*.json`,
  `manifest.json` y `transformation-report.json`).
- Los lotes respetan 10.000 tickets y 50 MB por fichero (se parten por ambos criterios) y las longitudes
  de campo; un ticket que no cabe se excluye con el motivo `field_length_exceeded`. La validación de
  negocio **no se duplica**: la definitiva es `import_tickets --dry-run`.

### Salidas

| Fichero | Contenido |
|---|---|
| `batch-NNNN.json` | Lote canónico (UTF-8, `schema_version` 1.0, `source_system`). **Contiene texto de tickets.** |
| `manifest.json` | Dataset y versión declarada, adaptador, lotes con tamaño y SHA-256. |
| `transformation-report.json` | Fuentes (nombre, tamaño, SHA-256), recuentos leídos/seleccionados/excluidos/transformados, motivos de exclusión, comentarios reconstruidos y privados excluidos, historial incorporado, tickets con resoluciones, campos ausentes y derivados, lotes. **Sin texto de tickets.** |

### Importación (`import_batches.ps1`)

- Verifica tamaño y SHA-256 de todos los lotes antes de empezar y de cada lote justo antes de importarlo.
- Ejecuta `docker compose run --rm -e EMBEDDING_PROVIDER=none -e OPENAI_API_KEY= api python
  scripts/import_tickets.py --file /data/… --source-system … --report-file /reports/…` con `--dry-run`
  (por defecto) o `--no-index` (con `-Apply`). No toca PostgreSQL directamente ni borra volúmenes.
- Con `-Apply -Index` se quita `--no-index` y no se fuerza el proveedor: el texto protegido por 001 se
  envía al proveedor configurado en `.env` (OpenAI). Úsalo solo con datos autorizados.
- Un informe JSON por lote en `reports/import/<ruta-del-manifiesto>/` (ignorado por Git).
- Se detiene en el primer código de salida distinto de 0. El código 3 (registros rechazados o
  completada con errores) solo se admite con `-AllowRejections`.
- `docker compose run` arranca `db` y `migrate` (`alembic upgrade head`, solo migraciones ya existentes).
- **Importación parcial**: con `-Apply` y varios lotes, si el lote *n* falla, los lotes anteriores ya
  están persistidos. Repetir el comando es idempotente (FR-003): los tickets ya importados se omiten.
- La indexación queda pendiente (`--no-index`): sus unidades quedan `pending` para una ejecución posterior
  con proveedor configurado.

## Adaptador Mendeley

Fuente: *Help Desk Tickets*, Mendeley Data, DOI [10.17632/btm76zndnt](https://doi.org/10.17632/btm76zndnt)
(versión 3), autor Mohammad Abdellatif, licencia **CC BY 4.0** (requiere atribución e indicar que se han
hecho cambios). Los SHA-256 de `issues.csv`, `sample_utterances.csv` e `issues_change_history.csv`
coinciden con los publicados por Mendeley Data para esa versión.

### Recuentos verificados localmente

| Dato | Valor |
|---|---|
| Tickets en `issues.csv` | 66.691 |
| Cambios históricos | 257.508 (194.802 de estado, 62.706 de asignación) |
| Utterances | 30.104, de 360 tickets (7.286 comentarios: 5.596 públicos, 1.690 privados) |
| Tickets cuyo primer comentario público es del reporter | 355 (los 5 restantes, del assignee) |
| Tickets con conversación en estado `closed` | 360 de 360 |
| Fragmentos vacíos | 23 |

### Reglas de transformación

| Canónico | Origen / regla |
|---|---|
| `source_system` | `mendeley-helpdesk` (raíz del lote). |
| `external_id` | `issues.id` sin sufijo `.0` (sin pasar por `float`). |
| `description` | Primer comentario **público** del reporter, reconstruido: utterances por `comment_seq`, `utr_seq`; fragmentos vacíos descartados; unidos con `\n`. |
| `short_description` | Extracto de hasta 160 caracteres (espacios colapsados, `…` si se recorta). |
| `summary`, `assignment_group` | Siempre `null` (sin resúmenes de IA; `issue_assignee` e `issue_proj` no son equipos). |
| `category` | `issue_type` (naturaleza del ticket: Ticket, Deployment, HD Service…; **no** equivale a una categoría funcional de ServiceNow). |
| `priority` | `issue_priority`; `unknown` ⇒ `null`. |
| `status` | `issue_status` → estados de 001: `open`,`to_do`→`new`; `in_progress`,`in_review`,`under_review`,`validation`,`reopened`→`in_progress`; `waiting`,`pending_deployment`,`pending_customer_approval`→`on_hold`; `resolved`,`resolved_under_monitoring`,`approved`,`done`→`resolved`; `closed`→`closed`; `cancelled`,`rejected`→`canceled`. Otro valor excluye el ticket (`unmapped_status`). |
| `opened_at` / `resolved_at` | `issue_created` / `issue_resolution_date`, en UTC (`YYYY-MM-DDTHH:MM:SSZ`). |
| `closed_at` | Inicio de la racha final de cambios `status=closed` (orden por fecha e id), solo si `issue_status` es `closed` y el último cambio es `closed`; si no, `null`. |
| `history` | Comentarios públicos posteriores (`comment:<id>`, tipo `comment`, autor `<rol>:<id enmascarado>`) y cambios de `status`/`assignee` como eventos de sistema (`change:<id>`, sin autor, tipo `null`, contenido `[SYSTEM] Status changed to "x"`). Ordenados por fecha. |
| `resolutions` | Vacías. |

Se excluyen: tickets sin utterances (66.331), con primer comentario público que no es del reporter (5),
con ese comentario vacío o con autor/fecha/privacidad inconsistentes dentro del comentario, sin ningún
comentario público, con id duplicado o inválido y con estado sin correspondencia. **Comentarios privados
(`is_private=1`) nunca se importan.**

### Resoluciones

`issue_resolution` (Done, Duplicate, Won't Do, Cannot Reproduce) es el resultado administrativo del
ticket, **no una solución técnica**: no se usa como `solution` ni se toma el último comentario como
resolución. Mecanismo opcional para incorporar resoluciones redactadas y revisadas por una persona:

```json
{"resolutions": [{
  "id": "rev-0001",
  "ticket_external_id": "1004298",
  "source_comment_ids": ["comment:211718014", "comment:211718020"],
  "solution": "Texto revisado manualmente",
  "diagnosis": null, "notes": null, "resolved_at": null
}]}
```

```powershell
python scripts/data_pipeline/prepare_dataset.py ... --reviewed-resolutions data/canonical/mendeley/reviewed.json --overwrite
```

El ticket debe estar en la selección y los comentarios (`comment:<id>`, con `<id>` = columna `id` de
`sample_utterances.csv`) deben ser públicos y del propio ticket; si no, falla sin reproducir textos. La
resolución se escribe con `external_id` `reviewed:<id>`, `source_validation_status`
`manual_review_unconfirmed`, `resolved_by` nulo y los comentarios de origen en `notes`. **Nunca** equivale
a confirmación por un técnico de la aplicación (FR-014).

### Limitaciones del dataset

- Solo 360 de 66.691 tickets (0,5 %) tienen conversación; los demás carecen de texto útil y no se
  importan ni se les inventa descripción. Los 360 están cerrados: no hay tickets abiertos.
- El texto del dataset aparece enmascarado (`ph_code`, `ph_sql`, `ph_technical`, `ph_name`, `ph_path`…) y
  está en inglés, en frases cortas, con algunos caracteres mal codificados en origen (p. ej. `â€˜`, 1.509
  utterances). Se **conservan tal cual**: no se reconstruyen valores ni se corrige la codificación.
- Los autores son identificadores enmascarados; no hay nombres ni equipos reales.
- `category` (`issue_type`) no es una taxonomía funcional y `assignment_group` es siempre nulo.
- Los eventos de sistema se almacenan como entradas de historial: pueden entrar en el texto indexado.
- No hay soluciones técnicas: las resoluciones quedan vacías salvo revisión manual.
- `done` se mapea a `resolved` (no a `closed`) por no confirmar un cierre formal; solo afecta a tickets
  sin conversación, hoy no importados.

## Privacidad, procedencia y Git

- Los marcadores `ph_*` se preservan. La protección de 001 sigue aplicándose en el import
  (`secret_masked` en el dry-run piloto: 2 avisos de contraseña). Sus límites siguen vigentes: detección por
  expresiones regulares, **nombres de personas no anonimizados** (P-06), IPs/rutas no tratadas.
- Antes de enviar texto a un proveedor externo (embeddings, agentes), revisar los datos residuales y las
  condiciones de uso (CC BY 4.0, atribución). El dataset está enmascarado por su autor, pero eso no
  garantiza ausencia de datos personales.
- Descargar o importar este dataset **no implica** que RA-08 esté cumplido: la autorización de uso y el
  tratamiento previo requeridos por 001/002 deben acreditarse por separado.
- `data/*` (salvo `data/samples/`) y `reports/` están ignorados por Git, por lo que los CSV originales,
  los lotes canónicos y los informes de importación no se versionan. Solo se versionan código,
  documentación y los fixtures sintéticos de `tests/fixtures/`.

## Pruebas

```powershell
python -m unittest discover -s scripts/data_pipeline/tests -t scripts/data_pipeline
```

## Añadir un nuevo adaptador

Solo hay que escribir el adaptador y registrarlo; la CLI, la selección, los límites, los lotes, los
informes y la importación son comunes.

1. Crear `adapters/<nombre>.py` con una clase que cumpla `DatasetAdapter`: `name`, `dataset_name`,
   `source_system` (estable, `^[A-Za-z0-9._-]{1,64}$`), `transform_version`, `source_files`,
   `field_derivations` y `extract(input_dir) -> Extraction`.
2. `extract` devuelve `TicketCandidate`s (ticket canónico como `dict`, `stratum` para la selección y
   `source_refs` con los ids de origen enlazables), el recuento de leídos, los motivos de exclusión y
   estadísticas del origen. Sin acceso a base de datos ni a IA; sin inventar campos.
3. Registrarlo en `adapters/__init__.py` y añadir fixtures sintéticos y pruebas.

```python
# adapters/servicedesk.py
class ServiceDeskAdapter:
    name = "servicedesk"
    dataset_name = "ServiceDesk export"
    source_system = "servicedesk-export"
    transform_version = "1.0.0"
    source_files = ("tickets.csv",)
    field_derivations = {"summary": "siempre null"}

    def extract(self, input_dir: Path) -> Extraction:
        candidates, exclusions, read = [], Counter(), 0
        for row in csv.DictReader((input_dir / "tickets.csv").open(encoding="utf-8", newline="")):
            read += 1
            if not row["description"].strip():
                exclusions["empty_description"] += 1
                continue
            ticket = {
                "external_id": row["id"],
                "short_description": excerpt(row["description"], 160),
                "description": row["description"].strip(),
                "summary": None,
                "status": row["status"],
                "category": row["type"] or None,
                "priority": None,
                "assignment_group": None,
                "opened_at": normalize_timestamp(row["opened"]),
                "resolved_at": None,
                "closed_at": None,
                "history": [],
                "resolutions": [],
            }
            candidates.append(TicketCandidate(row["id"], ticket, (row["type"],)))
        return Extraction(read, candidates, exclusions, {"rows": read})


# adapters/__init__.py
ADAPTERS = {"mendeley": MendeleyAdapter, "servicedesk": ServiceDeskAdapter}
```

Después: `python scripts/data_pipeline/prepare_dataset.py --adapter servicedesk --input … --output …`.
