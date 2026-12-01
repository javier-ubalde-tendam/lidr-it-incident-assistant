# Datasets sintéticos de `data/samples/`

Todos los datos de esta carpeta son **ficticios** (inventados para pruebas y demostración): no
proceden de ningún sistema real ni contienen datos corporativos. Los correos, teléfonos y secretos
que aparecen en `tickets-mixed-invalid.csv` son valores de prueba (dominio `example.invalid`,
credenciales inventadas) para verificar la protección de datos (FR-019, FR-019a).

Son la **fuente única** de lotes de prueba y de demostración: los tests los leen desde esta carpeta
(`/data/samples` en el contenedor, montada en solo lectura) y los lotes pequeños específicos de un
test se generan con los *builders* de `backend/tests/support/builders.py`. El dataset real
autorizado (RA-08) se documentará por separado.

Sistema de origen de todos los datasets: `demo`.

## Ficheros

| Fichero(s) | Contenido | Comando |
|---|---|---|
| `tickets-initial.json` | Carga inicial, formato JSON (historial y resoluciones anidados). | `--file /data/samples/tickets-initial.json` |
| `tickets-initial.csv`, `history-initial.csv`, `resolutions-initial.csv` | **Mismo contenido lógico** que el JSON, en CSV. | `--file …/tickets-initial.csv --history-file …/history-initial.csv --resolutions-file …/resolutions-initial.csv` |
| `incremental/tickets.csv`, `incremental/history.csv`, `incremental/resolutions.csv` | Lote incremental sobre la carga inicial. | igual que el CSV inicial, con los ficheros de `incremental/` |
| `tickets-mixed-invalid.csv` | Lote con registros inválidos, campo extra, secretos y datos personales ficticios. | `--file /data/samples/tickets-mixed-invalid.csv --source-system demo` |

Los CSV iniciales e incrementales incluyen la columna `source_system`; el lote mixto no, por lo que
se indica con `--source-system demo`.

Ejemplo (desde la raíz del repositorio, PowerShell):

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
```

## Carga inicial (`tickets-initial.*`)

12 tickets, 9 entradas de historial y 7 resoluciones. Estados de origen: `Resolved`, `Closed`,
`Resuelto`, `Cerrado` (se normalizan), `In Progress`, `New`, `On Hold` y `Canceled`. Dos tickets
(`INC0001043`, `INC0001044`) usan estados en español.

Resultado esperado sobre un almacén vacío (CSV o JSON):

| Concepto | Valor |
|---|---|
| Tickets leídos / creados / actualizados / omitidos / rechazados | 12 / 12 / 0 / 0 / 0 |
| Historial leído / añadido | 9 / 9 |
| Resoluciones leídas / creadas | 7 / 7 |
| Pasan a elegibles | 7 (`INC0000917`, `INC0000920`, `INC0000931`, `INC0001042`, `INC0001043`, `INC0001044`, `INC0001055`) |
| No elegibles | 5: abiertos (`INC0001050`, `INC0001051`, `INC0001052`), cancelado (`INC0001053`) y reabierto (`INC0001054`) |

Reimportar el mismo fichero, o importar el equivalente en el otro formato, da **0 creados,
0 actualizados, 12 omitidos, 0 rechazados** y no modifica ninguna fila.

`INC0001042` (Outlook) coincide con el ejemplo del contrato `batch-file-format.md`. Algunas entradas
de historial y resoluciones no traen identificador externo, para ejercitar la identidad por
contenido (historial) y por orden de aparición (resoluciones).

## Lote incremental (`incremental/*`)

Se importa **después** de la carga inicial con el mismo comando. 10 filas de tickets, 4 de historial
y 5 de resoluciones:

| Ticket | Cambio | Efecto esperado |
|---|---|---|
| `INC0001060`, `INC0001061`, `INC0001062` | Nuevos (M = 3) | Creados; `INC0001060` y `INC0001062` pasan a elegibles |
| `INC0001050` | `In Progress` → `Resolved`, entrada de historial nueva y resolución nueva sin identificador | Actualizado; pasa a elegible |
| `INC0001042` | Reabierto: `Resolved` → `In Progress` | Actualizado; deja de ser elegible |
| `INC0000931` | Solo cambia la prioridad | Actualizado (sin cambio en el texto) |
| `INC0000920` | Solo cambia el estado `Resolved` → `Closed` (y `closed_at`) | Actualizado; sigue elegible |
| `INC0001043` | Cambia el texto de la descripción | Actualizado |
| `INC0000917` | Fila idéntica, pero la resolución `RES-917` cambia | Actualizado por nueva versión de resolución |
| `INC0001044` | Fila idéntica, sin cambios | Omitido |

Resultado esperado: **tickets 3 creados · 6 actualizados · 1 omitido · 0 rechazados** (K = 6);
**historial 2 añadidas · 0 actualizadas · 2 sin cambios**; **resoluciones 3 creadas · 1 nueva versión
· 1 sin cambios**; elegibilidad **3 pasan a elegibles · 1 deja de serlo**. Tras él, el almacén tiene
15 tickets y 11 entradas de historial. La versión 1 de `RES-917` queda como histórica no vigente.

## Lote mixto con registros inválidos (`tickets-mixed-invalid.csv`)

8 filas con `--source-system demo`:

| Fila | Clave | Resultado |
|---|---|---|
| 1 | `INC0009001` | Válido; contraseña enmascarada (`secret_masked`) y correo/teléfono ficticios conservados en el texto local |
| 2 | `INC0009002` | Rechazado: `unknown_status` (campo `status`) |
| 3 y 4 | `INC0009003` | Rechazados las dos apariciones: `duplicate_ticket_key` |
| 5 | `INC0009004` | Rechazado: `missing_required_field` (campo `description`) |
| 6 | `INC0009005` | Válido; clave de API y cadena de conexión ficticias enmascaradas |
| 7 | `INC0009006` | Válido |
| 8 | `INC0009007` | Válido; la fórmula `=CMD("calc")` y las «instrucciones» se almacenan como texto literal |

La columna `campo_extra` produce la advertencia `unknown_field`. Resultado esperado: **4 creados ·
4 rechazados**, estado `completed_with_errors` y código de salida **3**; 4 advertencias
(`secret_masked` ×3, `unknown_field` ×1); ningún secreto ni dato personal en el informe.
