# Pipeline de ingesta de tickets

> **Estado:** herramienta auxiliar, fuera de Spec Kit y del código de negocio del backend.
> Código y guía de uso detallada: [`scripts/data_pipeline/`](../scripts/data_pipeline/README.md).

## 1. Qué hace y por qué

Convierte datasets de tickets de distintos orígenes al **modelo canónico existente** de la feature 001
(lote JSON `schema_version` 1.0, ver
[batch-file-format.md](../specs/001-ticket-import-indexing/contracts/batch-file-format.md)) y los carga
con la **CLI de importación ya existente** (`backend/scripts/import_tickets.py`).

No define un modelo nuevo, no duplica la validación ni la persistencia de 001 y no toca el backend.
Incorporar un origen nuevo exige únicamente escribir su **adaptador**; la preparación común, los
informes y la importación se reutilizan.

## 2. Proceso

1. **Analizar** (opcional): `--analyze` lee el origen y emite estadísticas sin escribir nada.
2. **Preparar**: el adaptador transforma el origen a tickets canónicos y el componente común aplica
   límites de 001, selección reproducible (`--limit`, `--seed`), reparto en lotes y genera informe y
   manifiesto.
3. **Validar** (dry-run, por defecto): `import_batches.ps1` verifica los hashes de los lotes y ejecuta
   `import_tickets.py --dry-run`; la validación de negocio definitiva es la de 001.
4. **Importar** (`-Apply`): persiste los lotes. Con `-Index` además se indexan (embeddings); sin él se
   usa `--no-index` y el proveedor de embeddings queda desactivado.

## 3. Diagrama

```text
 data/raw/<origen>/*.csv          (solo lectura, fuera de Git)
          │
          ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ prepare_dataset.py   (CLI común, solo stdlib de Python 3.14)       │
 │                                                                  │
 │   adapters/<origen>.py ──► límites 001 ──► selección ──► lotes     │
 │   (lo único específico       (common/      (--limit,    (≤10.000   │
 │    de cada origen)            limits)       --seed)      tickets,  │
 │                                                          ≤50 MB)   │
 └──────────────────────────────┬───────────────────────────────────┘
                                ▼
 data/canonical/<origen>/<versión>/      (fuera de Git)
   ├─ batch-NNNN.json                    lote canónico (contiene texto)
   ├─ manifest.json                      lotes, tamaños, SHA-256
   └─ transformation-report.json         recuentos y motivos (sin texto)
                                ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ import_batches.ps1   (verifica SHA-256 de cada lote)               │
 │   └─ docker compose run --rm api python scripts/import_tickets.py  │
 │          --dry-run | --no-index | (con -Index: indexa)             │
 └──────────────────────────────┬───────────────────────────────────┘
                                ▼
        PostgreSQL (vía CLI de 001)  +  reports/import/<ruta>/<modo>-<lote>.json
```

## 4. Scripts y componentes

| Componente | Función |
|---|---|
| [`prepare_dataset.py`](../scripts/data_pipeline/prepare_dataset.py) | CLI común: adaptador, entrada, salida, límite, tamaño de lote, semilla, `--analyze`, `--overwrite`, `--reviewed-resolutions`. |
| `adapters/base.py`, `adapters/__init__.py` | Interfaz del adaptador y registro explícito (`ADAPTERS`). |
| `adapters/<origen>.py` | Lectura y transformación de un origen concreto (ver §6). |
| `common/limits.py` | Límites de 001 (tickets por lote, tamaño de fichero, longitudes de campo). |
| `common/selection.py` | Selección reproducible por estratos con semilla. |
| `common/batch_writer.py` | Reparto en lotes y escritura UTF-8; no sobrescribe sin `--overwrite`. |
| `common/report.py` | Informe de transformación y manifiesto deterministas, sin texto de tickets. |
| `common/resolutions.py` | Incorporación opcional de resoluciones revisadas manualmente. |
| [`import_batches.ps1`](../scripts/data_pipeline/import_batches.ps1) | Wrapper de la CLI de 001 (Docker Compose): dry-run por defecto, `-Apply`, `-Index`, `-AllowRejections`. |
| `backend/scripts/import_tickets.py` | CLI existente de 001 (no modificada): valida, planifica, persiste e indexa. |
| `tests/` | 42 pruebas unitarias con fixtures sintéticos. |

Comportamiento del wrapper `import_batches.ps1`:

- Verifica tamaño y SHA-256 de todos los lotes antes de empezar y de cada uno antes de importarlo.
- Genera un informe JSON independiente por lote en `reports/import/<ruta-del-manifiesto>/`.
- Se detiene ante el primer código de salida distinto de 0; el código 3 (registros rechazados) solo se
  admite con `-AllowRejections`.
- No escribe directamente en PostgreSQL ni elimina bases de datos o volúmenes.
- Con varios lotes, un fallo deja persistidos los anteriores; repetir es idempotente (FR-003).
- `docker compose run` arranca `db` y `migrate` (solo migraciones existentes).

Garantías de la preparación: el origen es de solo lectura; mismo origen y configuración producen los
mismos bytes (sin marcas de tiempo); nunca se sobrescriben resultados sin `--overwrite`.

## 5. Privacidad y Git

- `data/*` (salvo `data/samples/`) y `reports/` están en `.gitignore`: CSV originales, lotes canónicos e
  informes de importación **no se versionan**. Solo se versionan código, documentación y fixtures
  sintéticos.
- Los informes y el manifiesto contienen únicamente recuentos, nombres de fichero y hashes.
- La protección de 001 (enmascarado de secretos; anonimización de datos personales solo en el texto
  indexado) sigue aplicándose en la importación. Limitaciones: detección por expresiones regulares y
  nombres de personas no anonimizados (P-06).
- Con `-Index`, el texto protegido se envía al proveedor configurado en `.env` (OpenAI): usar solo con
  datos autorizados.
- Importar un dataset **no implica** el cumplimiento de RA-08.

## 6. Orígenes

### 6.1 Mendeley Help Desk Tickets (`--adapter mendeley`)

**Procedencia.** Mendeley Data, *Help Desk Tickets*, DOI
[10.17632/btm76zndnt](https://doi.org/10.17632/btm76zndnt), versión 3, licencia **CC BY 4.0**
(atribución e indicación de cambios). Datos enmascarados por su autor (marcadores `ph_code`, `ph_sql`,
`ph_technical`, `ph_name`…). Los SHA-256 de los tres ficheros usados coinciden con los publicados.
Ubicación local: `data/raw/mendeley/`.

**Ficheros usados:** `issues.csv`, `sample_utterances.csv`, `issues_change_history.csv`.

**Recuentos verificados:**

| Dato | Valor |
|---|---|
| Tickets en `issues.csv` | 66.691 |
| Cambios históricos | 257.508 (194.802 de estado, 62.706 de asignación) |
| Utterances | 30.104, de 360 tickets (7.286 comentarios: 5.596 públicos, 1.690 privados) |
| Primer comentario público del reporter | 355 tickets (en los otros 5 es del assignee) |
| Tickets con conversación cerrados | 360 de 360 |

**Reglas de transformación**

| Canónico | Regla |
|---|---|
| `source_system` | `mendeley-helpdesk` |
| `external_id` | `issues.id` sin sufijo `.0` |
| `description` | Primer comentario **público** del reporter, reconstruido por `comment_seq` y `utr_seq` (fragmentos vacíos descartados, unidos con salto de línea). No se concatena toda la conversación. |
| `short_description` | Extracto de hasta 160 caracteres |
| `summary`, `assignment_group` | Siempre `null` |
| `category` | `issue_type` (naturaleza del ticket, no categoría funcional) |
| `priority` | `issue_priority`; `unknown` ⇒ `null` |
| `status` | Mapeo explícito de `issue_status` a los estados de 001 (ver README) |
| `opened_at`, `resolved_at` | `issue_created`, `issue_resolution_date` (UTC) |
| `closed_at` | Inicio de la racha final de cambios a `closed` si el estado final es `closed`; si no, `null` |
| `history` | Comentarios públicos posteriores (`comment:<id>`) y cambios de estado/asignación como eventos de sistema (`change:<id>`, sin autor) |
| `resolutions` | Vacías (`issue_resolution` es un resultado administrativo, no una solución) |

Exclusiones: tickets sin conversación (66.331) y con primer comentario público que no es del reporter
(5). Los comentarios privados nunca se importan.

**Limitaciones:** solo el 0,5 % de los tickets tiene texto; todos los tickets con conversación están
cerrados; el texto está enmascarado, en inglés y con algunos caracteres mal codificados en origen
(se conservan tal cual); los eventos de sistema pueden entrar en el texto indexado; sin soluciones
técnicas.

**Importación realizada (2026-12-02).** Pasos ejecutados, desde la raíz del repositorio, en PowerShell:

1. Pruebas unitarias (42 OK):
   ```powershell
   python -m unittest discover -s scripts/data_pipeline/tests -t scripts/data_pipeline
   ```
2. Análisis del origen completo (confirma los recuentos de la tabla anterior):
   ```powershell
   python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley --analyze
   ```
3. Lote piloto de 30 tickets (reproducible, estratificado por tipo, prioridad y resolución):
   ```powershell
   python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley `
       --output data/canonical/mendeley/pilot-v1 --limit 30
   ```
4. Dry-run del piloto, sin proveedor de embeddings: 30 tickets y 551 entradas de historial válidos, 0
   rechazos.
   ```powershell
   .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json
   ```
5. Importación real del piloto con indexación: 30 tickets creados e indexados, 0 fallos.
   ```powershell
   .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\pilot-v1\manifest.json -Apply -Index
   ```
6. Conjunto completo de tickets elegibles (355) y su dry-run (325 nuevos, 30 omitidos, 0 rechazos):
   ```powershell
   python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley `
       --output data/canonical/mendeley/full-v1
   .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v1\manifest.json
   ```
7. Importación real del conjunto completo con indexación:
   ```powershell
   .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v1\manifest.json -Apply -Index
   ```

**Resultado final**

| Concepto | Piloto (`pilot-v1`) | Completo (`full-v1`) |
|---|---|---|
| Tickets creados / omitidos / rechazados | 30 / 0 / 0 | 325 / 30 / 0 |
| Historial añadido | 551 | 7.228 (551 sin cambios) |
| Tickets indexados | 30 | 325 (0 fallos, 0 pendientes) |
| Proveedor | `openai:text-embedding-3-small@1536`, 1.360 tokens | ídem, 15.332 tokens (6 peticiones) |
| Avisos | 2 `secret_masked` (ticket `1009846`) | los mismos 2 |

Total en base de datos: **355 tickets** de `mendeley-helpdesk`, indexados.

**Ficheros generados** (fuera de Git): `data/canonical/mendeley/{pilot-v1,full-v1}/` (lote, manifiesto e
informe de transformación) y `reports/import/canonical-mendeley-{pilot-v1,full-v1}/` (informes de
dry-run y de importación).

**Repetir o ampliar.** Reejecutar el paso 7 es idempotente: los 355 tickets se omiten. Para sustituir
resultados ya generados hay que usar `--overwrite`. Para añadir resoluciones revisadas manualmente, ver
`--reviewed-resolutions` en el [README](../scripts/data_pipeline/README.md#resoluciones).

### 6.2 Cómo añadir un origen nuevo

1. Crear `scripts/data_pipeline/adapters/<nombre>.py` con una clase que implemente `DatasetAdapter`
   (`extract(input_dir) -> Extraction`), sin acceso a base de datos ni a proveedores de IA.
2. Registrarla en `adapters/__init__.py`.
3. Añadir fixtures sintéticos y pruebas en `scripts/data_pipeline/tests/`.
4. Añadir aquí un apartado `6.x` con procedencia, licencia, reglas de transformación, limitaciones y los
   pasos ejecutados, siguiendo la estructura de §6.1.

Ejemplo completo de adaptador en el [README](../scripts/data_pipeline/README.md#añadir-un-nuevo-adaptador).
