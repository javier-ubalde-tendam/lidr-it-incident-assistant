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
5. **Resoluciones sintéticas** (opcional, ver §4.1): si el origen no trae soluciones, se pueden generar
   resoluciones sintéticas con `synthesize_resolutions.py`, volver a preparar el conjunto con
   `--reviewed-resolutions` e importarlo de nuevo.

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
| `common/resolutions.py` | Incorporación opcional de resoluciones revisadas manualmente o sintéticas (`manual_review_unconfirmed` o `synthetic_unreviewed`; nunca `technician_confirmed`). |
| [`synthesize_resolutions.py`](../scripts/data_pipeline/synthesize_resolutions.py) | Genera resoluciones **sintéticas** con un LLM de OpenAI para tickets de un conjunto ya preparado (ver §4.1). |
| [`import_batches.ps1`](../scripts/data_pipeline/import_batches.ps1) | Wrapper de la CLI de 001 (Docker Compose): dry-run por defecto, `-Apply`, `-Index`, `-AllowRejections`. |
| `backend/scripts/import_tickets.py` | CLI existente de 001 (no modificada): valida, planifica, persiste e indexa. |
| `tests/` | 59 pruebas unitarias con fixtures sintéticos. |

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

### 4.1 Generación de resoluciones sintéticas (`synthesize_resolutions.py`)

Los datasets de origen suelen no traer soluciones técnicas (p. ej. Mendeley: `issue_resolution` solo
indica Done, Duplicate, Won't Do…). Este script genera, **con fines de prueba técnica**, resoluciones
**sintéticas** y coherentes con cada ticket para los que lo permitan. Es una herramienta independiente de
los adaptadores (que nunca llaman a IA) y **no acredita RA-08** (FR-047).

**Cómo funciona**

1. Lee el `manifest.json` de un conjunto ya preparado y verifica el SHA-256 de cada lote.
2. Por ticket construye la evidencia: descripción + **comentarios públicos posteriores** (los eventos de
   sistema no se envían). Del autor solo se envía el rol (`reporter`, `assignee`, `others`), no su id
   enmascarado. Antes de enviarla redacta secretos (`password=…`, Bearer, JWT) y correos; esta redacción es
   conservadora y **no sustituye** a la protección de 001, que se aplica después, al importar.
3. Los tickets **sin comentarios posteriores no se envían** al modelo y quedan sin resolución.
4. Llama a la API de OpenAI (`chat/completions`, solo `urllib`, sin dependencias nuevas) con
   `temperature=0`, `seed` fijo y salida JSON estricta. El esquema limita, **por ticket**, los
   `source_comment_ids` citables a los comentarios de ese ticket. El prompt exige no inventar sistemas,
   comandos ni valores, conservar los marcadores `ph_*` y declarar `has_resolution=false` si los
   comentarios no muestran un resultado (solo piden información, duplicado, «no se hará»…).
5. Valida la respuesta (solución no vacía, al menos un comentario citado y todos del ticket). Si falla,
   el ticket queda sin resolución.
6. Escribe un JSON en el formato de `--reviewed-resolutions`: `id` estable `synth-<ticket>`,
   `source_comment_ids`, `solution`, `diagnosis` (o `null`), `resolved_at: null`,
   `source_validation_status: synthetic_unreviewed` y una nota «SYNTHETIC: generated by <modelo> (prompt
   vN)… Not reviewed by a technician». `common/resolutions.py` rechaza cualquier otro estado, y las
   resoluciones se importan siempre como `imported` / `not_validated_by_technician`.
7. Genera un informe `<salida>-report.json` (modelo, versión de prompt, recuentos, motivos sin resolución,
   tokens, SHA-256 de la salida), **sin texto de tickets**.

Es **reanudable**: guarda cada resultado en `<salida>.progress.jsonl`; si hay errores de API no escribe la
salida final y al relanzar el mismo comando solo se procesan los tickets pendientes. No sobrescribe una
salida existente sin `--overwrite` (que además descarta el progreso). El resultado no es reproducible
bit a bit entre ejecuciones (es un LLM), por eso el **fichero generado es el artefacto** que se conserva y
versiona su `output_sha256`.

**Cómo lanzarlo** (requiere `OPENAI_API_KEY` en el entorno o en `.env`; la clave nunca se imprime):

```powershell
# 1. Generar las resoluciones sintéticas (prueba rápida: añadir --limit 5)
python scripts/data_pipeline/synthesize_resolutions.py `
    --manifest data/canonical/mendeley/full-v1/manifest.json `
    --output data/canonical/mendeley/synthetic-resolutions-v1.json

# 2. Preparar un conjunto NUEVO que las incluya (el original no se toca)
python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley `
    --output data/canonical/mendeley/full-v2 `
    --reviewed-resolutions data/canonical/mendeley/synthetic-resolutions-v1.json

# 3. Dry-run y aplicación
.\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v2\manifest.json
.\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v2\manifest.json -Apply -Index
```

Opciones: `--model` (por defecto `gpt-4o-mini`), `--workers` (6), `--limit`, `--overwrite`, `--env-file`.
Importar resoluciones es idempotente y no cambia el texto indexado, por lo que no genera nuevas
peticiones de embeddings.

**Limitaciones:** son datos inventados por un modelo a partir de comentarios cortos y enmascarados, por lo
que pueden ser genéricos o incorrectos; no hay revisión humana (`synthetic_unreviewed`); sirven para
ejercitar la recuperación y las recomendaciones, no como evidencia de calidad con datos reales.

## 5. Privacidad y Git

- `data/*` (salvo `data/samples/`) y `reports/` están en `.gitignore`: CSV originales, lotes canónicos e
  informes de importación **no se versionan**. Solo se versionan código, documentación y fixtures
  sintéticos.
- Los informes y el manifiesto contienen únicamente recuentos, nombres de fichero y hashes.
- La protección de 001 (enmascarado de secretos; anonimización de datos personales solo en el texto
  indexado) sigue aplicándose en la importación. Limitaciones: detección por expresiones regulares y
  nombres de personas no anonimizados (P-06).
- Con `-Index`, el texto protegido se envía al proveedor configurado en `.env` (OpenAI): usar solo con
  datos autorizados. Lo mismo aplica a `synthesize_resolutions.py`, que envía a OpenAI la descripción y
  los comentarios públicos (con redacción previa de secretos y correos).
- Importar un dataset **no implica** el cumplimiento de RA-08.

## 6. Orígenes

### 6.1 Mendeley Help Desk Tickets (`--adapter mendeley`)

**Procedencia.** Mendeley Data, *Help Desk Tickets*, DOI
[10.17632/btm76zndnt.3](https://doi.org/10.17632/btm76zndnt.3), versión 3
(<https://data.mendeley.com/datasets/btm76zndnt/3>), licencia **CC BY 4.0**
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
| `resolutions` | Vacías en la transformación (`issue_resolution` es un resultado administrativo, no una solución). Opcionalmente se añaden después resoluciones sintéticas (§4.1) |

Exclusiones: tickets sin conversación (66.331) y con primer comentario público que no es del reporter
(5). Los comentarios privados nunca se importan.

**Limitaciones:** solo el 0,5 % de los tickets tiene texto; todos los tickets con conversación están
cerrados; el texto está enmascarado, en inglés y con algunos caracteres mal codificados en origen
(se conservan tal cual); los eventos de sistema pueden entrar en el texto indexado; el origen no trae
soluciones técnicas (las resoluciones cargadas son sintéticas, ver más abajo).

**Importación realizada (2026-12-02).** Pasos ejecutados, desde la raíz del repositorio, en PowerShell:

1. Pruebas unitarias (42 OK en la primera ejecución; 59 tras añadir el generador de resoluciones):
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

Total tras los pasos 1–7: **355 tickets** de `mendeley-helpdesk`, indexados y sin resoluciones.

**Resoluciones sintéticas (2026-12-03).** Pasos ejecutados a continuación, con el script de §4.1:

8. Generación con `gpt-4o-mini` (prompt v2) sobre los 355 tickets de `full-v1`. Una primera pasada con el
   prompt v1 dejó 104 tickets descartados porque el modelo citaba ids sin el prefijo `comment:`; se
   corrigió restringiendo los ids citables por ticket en el esquema (v2) y se regeneró todo con
   `--overwrite`:
   ```powershell
   python scripts/data_pipeline/synthesize_resolutions.py `
       --manifest data/canonical/mendeley/full-v1/manifest.json `
       --output data/canonical/mendeley/synthetic-resolutions-v1.json --overwrite
   ```
9. Nuevo conjunto `full-v2` (mismos 355 tickets + resoluciones sintéticas) y su dry-run (303
   resoluciones nuevas, 303 tickets actualizados, 52 sin cambios, 0 rechazos):
   ```powershell
   python scripts/data_pipeline/prepare_dataset.py --adapter mendeley --input data/raw/mendeley `
       --output data/canonical/mendeley/full-v2 `
       --reviewed-resolutions data/canonical/mendeley/synthetic-resolutions-v1.json
   .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v2\manifest.json
   ```
10. Importación real de `full-v2` con indexación:
    ```powershell
    .\scripts\data_pipeline\import_batches.ps1 -Manifest data\canonical\mendeley\full-v2\manifest.json -Apply -Index
    ```

**Resultado de las resoluciones sintéticas**

| Concepto | Valor |
|---|---|
| Modelo / prompt | `gpt-4o-mini` / v2 (`temperature=0`, `seed=7`) |
| Tickets procesados | 355 (355 peticiones, 0 errores de API) |
| Resoluciones generadas | 303 (85 %) |
| Sin resolución | 52, todos `model_no_resolution` (los comentarios no muestran un resultado) |
| Tokens | 396.977 de entrada + 27.820 de salida |
| Importación (`full-v2`) | 303 resoluciones creadas, 0 rechazadas; 303 tickets actualizados y 52 sin cambios; 7.779 entradas de historial sin cambios |
| Indexación | 0 tickets reindexados, 0 peticiones de embeddings (las resoluciones no forman parte del texto indexado) |
| Estado en base de datos | 303 filas en `ticket_resolutions`, todas `imported` / `not_validated_by_technician` |
| Etiqueta de origen | `source_validation_status = synthetic_unreviewed`; notas «SYNTHETIC… Not reviewed by a technician» |

Estado final: **355 tickets** de `mendeley-helpdesk`, indexados, de los que **303 tienen una resolución
sintética** y 52 no tienen resolución.

**Ficheros generados** (fuera de Git): `data/canonical/mendeley/{pilot-v1,full-v1,full-v2}/` (lote,
manifiesto e informe de transformación),
`data/canonical/mendeley/synthetic-resolutions-v1{.json,-report.json,.progress.jsonl}` y
`reports/import/canonical-mendeley-{pilot-v1,full-v1,full-v2}/` (informes de dry-run y de importación).

**Repetir o ampliar.** Reejecutar el paso 7 o el 10 es idempotente. Para sustituir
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
