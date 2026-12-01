# Contract — CLI de importación `scripts/import_tickets.py`

**Requisitos**: FR-001–FR-005, FR-016–FR-021, FR-039–FR-044 · IMP-01, IMP-02, IMP-04, IMP-07 · MVP-14

Operación administrativa independiente (Constitution III): invoca servicios directamente y **no** es
una tool de agente ni un endpoint REST.

## Invocación

```powershell
# Windows 11 / PowerShell, desde la raíz del repositorio (las rutas son las del contenedor)
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json --dry-run
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose run --rm api python scripts/import_tickets.py --file /data/lote2/tickets.csv `
    --history-file /data/lote2/history.csv --resolutions-file /data/lote2/resolutions.csv `
    --source-system servicenow-demo
```

El mismo comando sirve para la carga inicial y para cualquier lote posterior (FR-003).

## Opciones

| Opción | Obligatoria | Defecto | Descripción |
|---|---|---|---|
| `--file PATH` | Condicional¹ | — | Fichero principal: lote JSON o CSV de tickets. |
| `--history-file PATH` | No | — | CSV de historial (solo en modo CSV). |
| `--resolutions-file PATH` | No | — | CSV de resoluciones (solo en modo CSV). |
| `--format {auto,csv,json}` | No | `auto` | `auto` deduce por extensión (`.csv`, `.json`). |
| `--source-system NAME` | No | — | Sistema de origen para los registros que no lo indiquen. |
| `--dry-run` | No | `false` | Valida y calcula el informe sin escribir nada ni llamar al proveedor (FR-004). |
| `--encoding NAME` | No | `utf-8-sig` | Codificación de los CSV (p. ej. `cp1252` para exportaciones de Excel). |
| `--delimiter CHAR` | No | `,` | Separador CSV (p. ej. `;`). |
| `--max-records N` | No | `IMPORT_MAX_RECORDS` (10000) | Límite de tickets del lote (FR-042). |
| `--output {text,json}` | No | `text` | Formato del informe en `stdout`. |
| `--report-file PATH` | No | — | Escribe además el informe JSON en esa ruta. |
| `--no-index` | No | `false` | Persiste sin indexar; las unidades quedan `pending` (p. ej. sin proveedor configurado). |
| `-v` / `--verbose` | No | — | Nivel de log `DEBUG` (los logs nunca contienen texto de tickets). |

¹ Se exige al menos uno de `--file`, `--history-file` o `--resolutions-file`. Un lote solo con
historial/resoluciones es válido si sus filas referencian tickets ya almacenados (edge case de la
spec). `--history-file`/`--resolutions-file` con un `--file` JSON es un error de uso.

## Flujo de ejecución

1. Validar argumentos (error de uso ⇒ código 2).
2. **Solo ejecución real**: adquirir `pg_try_advisory_lock` (ocupado ⇒ código 4, sin cambios); marcar
   como `interrupted` los jobs `running` huérfanos; crear `ingestion_jobs` (`running`).
3. Leer y validar la estructura de todos los ficheros (error ⇒ `failed`, código 1, sin cambios de datos).
4. Comprobar límites (`batch_too_large`, `file_too_large`).
5. Validar, normalizar y proteger cada registro (secretos enmascarados).
6. Planificar cambios por ticket (`ImportPlanner`, sin escrituras).
7. **Dry-run**: emitir informe con la predicción de indexación y terminar.
8. Aplicar cada ticket en su propia transacción (`ImportApplier`).
9. Indexar (salvo `--no-index`): tickets del lote que lo requieran **y** unidades `pending`/`failed`
   de ejecuciones previas (⚠ P-05).
10. Cerrar el job (estado, recuentos, incidencias) e imprimir el informe.

## Códigos de salida (FR-041)

| Código | Estado | Significado |
|---|---|---|
| `0` | `completed` | Sin rechazos ni fallos de indexación. |
| `1` | `failed` | Error fatal: estructura de fichero, límites, base de datos o error inesperado. Sin cambios de datos si ocurre antes del paso 8. |
| `2` | — | Error de uso de la CLI (argparse). |
| `3` | `completed_with_errors` | Hubo registros rechazados o fallos de indexación (⚠ P-10). |
| `4` | — | Rechazada: otra importación está en curso (FR-043). |
| `130` | `interrupted` | Interrumpida por el usuario; los tickets ya confirmados permanecen coherentes. |

El dry-run usa los códigos `0`, `1`, `2` y `3` (3 si la importación real rechazaría registros).

## Informe

- `--output text` (por defecto): resumen legible con recuentos (leídos, creados, actualizados,
  omitidos, rechazados, indexados, fallos de indexación), cambios de elegibilidad, uso del proveedor y
  tabla de errores/advertencias (`fichero · posición · clave · campo · código · motivo`).
- `--output json` / `--report-file`: documento conforme a
  [import-report.schema.json](./import-report.schema.json).
- Ningún formato incluye textos de tickets, datos personales ni secretos (FR-020).

Ejemplo ilustrativo (texto):

```text
Importación 0193f6c2-…  modo=apply  estado=completed_with_errors  duración=4.2 s
Ficheros: tickets.csv (csv) · history.csv (csv) · resolutions.csv (csv)
Tickets       leídos 1204 · creados 1100 · actualizados 0 · omitidos 100 · rechazados 4
Historial     leídas 3880 · añadidas 3870 · actualizadas 0 · sin cambios 0 · rechazadas 10
Resoluciones  leídas 990 · creadas 985 · nuevas versiones 0 · sin cambios 0 · rechazadas 5
Indexación    tickets indexados 812 · unidades 1530 · chunks 1561 · fallos 0 · pendientes 0
Elegibilidad  pasan a elegibles 812 · dejan de serlo 0
Proveedor     openai:text-embedding-3-small@1536 · 25 peticiones · 182340 tokens
Advertencias  37 (secret_masked 12, pii_anonymized_for_index 24, unknown_field 1)
Errores:
  tickets.csv  fila 57  servicenow:INC0001057  status       unknown_status        Estado no reconocido
  tickets.csv  fila 88  servicenow:INC0001020  external_id  duplicate_ticket_key  Clave duplicada en el lote
  …
```

## Catálogo de códigos

| Código | Severidad | Entidad | Efecto |
|---|---|---|---|
| `file_not_found`, `file_unreadable`, `unsupported_format`, `empty_file`, `invalid_encoding`, `malformed_csv`, `malformed_json`, `missing_required_columns`, `unsupported_schema_version` | error (fatal) | file | Ejecución `failed`, sin cambios (FR-017b). |
| `batch_too_large`, `file_too_large` | error (fatal) | file | Rechazo previo al procesamiento (FR-042). |
| `concurrent_run_in_progress` | error (fatal) | file | Código 4, sin job persistido. |
| `missing_required_field`, `invalid_type`, `invalid_datetime`, `field_too_long`, `invalid_source_system`, `source_system_missing`, `unknown_status`, `invalid_entry_type` | error | ticket/history/resolution | Registro rechazado (FR-016, FR-017). |
| `duplicate_ticket_key` | error | ticket | Todas las apariciones rechazadas (FR-017a). |
| `duplicate_child_key` | error | history/resolution | Todas las apariciones de ese hijo rechazadas. |
| `orphan_child_record` | error | history/resolution | Hijo sin ticket en el lote ni en el almacén (FR-002b). |
| `parent_ticket_rejected` | error | history/resolution | Hijo rechazado por rechazo de su ticket (FR-017). |
| `persistence_error` | error | ticket | Fallo al persistir ese ticket; el resto continúa (FR-018). |
| `embedding_provider_unavailable`, `embedding_provider_error`, `embedding_provider_not_configured` | error | indexing | Unidad `failed`/`pending`; se completa en ejecuciones posteriores (FR-031). |
| `secret_masked` | warning | ticket/history/resolution | Secreto enmascarado; se indica categoría, nunca valor (FR-019). |
| `pii_anonymized_for_index` | warning | ticket | Datos personales anonimizados en el texto indexado (FR-019a). |
| `unknown_field` | warning | file | Columna/propiedad ignorada (una vez por fichero y campo). |
| `duplicate_history_collapsed` | warning | history | Entradas idénticas repetidas en el lote colapsadas en una. |
| `indexable_text_empty_after_protection` | warning | indexing | Unidad `empty`; ticket almacenado sin esa unidad. |

Los mensajes son plantillas fijas por código y nunca interpolan valores del registro.
