# Contract — Formato de lotes CSV y JSON (`schema_version` 1.0)

**Requisitos**: FR-002, FR-002a, FR-002b, FR-006, FR-012, FR-014a, FR-016, FR-017b · IMP-01, IMP-03, IMP-04 · MVP-09

Modelo lógico único de tres entidades (ticket, entrada de historial, resolución). El mismo contenido
lógico en CSV y en JSON produce un resultado persistido equivalente (US1-AS2).

## Reglas comunes

- Codificación UTF-8 (BOM admitido). Nombres de campo en `snake_case`, sensibles a mayúsculas.
- Fechas: ISO-8601 (`2025-03-02T09:00:00Z`, `2025-03-02T09:00:00+01:00`) o `YYYY-MM-DD HH:MM:SS`
  (formato habitual de ServiceNow). Sin zona ⇒ `IMPORT_DEFAULT_TIMEZONE` (por defecto `UTC`).
- Cadenas vacías en campos opcionales ⇒ ausentes. Espacios iniciales/finales se eliminan.
- Campos desconocidos ⇒ se ignoran con advertencia `unknown_field`.
- Clave de origen del ticket: `source_system` + `external_id`. Si un registro no trae
  `source_system`, se usa `--source-system`; si ninguno existe ⇒ `source_system_missing`.
- Límites: 10.000 tickets por lote; 50 MB por fichero; longitudes en
  [data-model.md §2](../data-model.md#2-tablas).

## JSON

Un único fichero con historial y resoluciones anidados. Esquema formal:
[ticket-batch.schema.json](./ticket-batch.schema.json).

```json
{
  "schema_version": "1.0",
  "source_system": "servicenow-demo",
  "tickets": [
    {
      "external_id": "INC0001042",
      "short_description": "Outlook no arranca",
      "description": "Tras la actualización de Office, Outlook se cierra al abrirse…",
      "summary": "Outlook falla al iniciar tras actualización",
      "status": "Resolved",
      "category": "Software",
      "priority": "3 - Moderate",
      "assignment_group": "Service Desk L2",
      "opened_at": "2025-03-01 08:15:00",
      "resolved_at": "2025-03-02 09:00:00",
      "closed_at": null,
      "history": [
        {"external_id": "J-1", "entry_at": "2025-03-01T08:20:00Z", "author": "Agente SD", "entry_type": "comment", "content": "Se solicita captura del error."}
      ],
      "resolutions": [
        {"external_id": "RES-77", "solution": "Reparar perfil de Outlook y reinstalar complemento X.", "diagnosis": "Complemento incompatible", "notes": null,
         "resolved_at": "2025-03-02T09:00:00Z", "resolved_by": "Service Desk L2", "source_validation_status": "approved"}
      ]
    }
  ]
}
```

Errores estructurales (fatales): JSON no parseable, raíz no objeto, `schema_version` ausente o distinto
de `1.0`, `tickets` ausente, no lista o vacía. Los errores dentro de un elemento de `tickets`,
`history` o `resolutions` rechazan solo ese registro (y, si es un ticket, sus hijos).
El orden de `resolutions` define `source_ordinal` (1..n) para las que no traen `external_id`.

## CSV

Hasta tres ficheros por lote, enlazados por la clave de origen del ticket. Cabecera obligatoria.

### `tickets` (`--file`)

| Columna | Obligatoria | Notas |
|---|---|---|
| `source_system` | Condicional | Obligatoria si no se pasa `--source-system`. |
| `external_id` | Sí | |
| `short_description` | Sí | |
| `description` | Sí | No vacía. |
| `summary` | No | |
| `status` | Sí | Ver correspondencia en [research.md R-08](../research.md#r-08--normalización-de-estados). |
| `category`, `priority`, `assignment_group` | No | |
| `opened_at`, `resolved_at`, `closed_at` | No | Fechas. |

Columnas obligatorias de cabecera: `external_id`, `short_description`, `description`, `status`
(ausentes ⇒ `missing_required_columns`, fatal).

### `history` (`--history-file`)

| Columna | Obligatoria | Notas |
|---|---|---|
| `source_system` | Condicional | Igual que en tickets. |
| `ticket_external_id` | Sí | Ticket del lote o ya almacenado (FR-002b). |
| `external_id` | No | Identidad de la entrada; si falta: ticket + `entry_at` + contenido (FR-012). |
| `entry_at` | Sí | Fecha. |
| `author` | No | |
| `entry_type` | No | `comment` \| `work_note`. |
| `content` | Sí | |

### `resolutions` (`--resolutions-file`)

| Columna | Obligatoria | Notas |
|---|---|---|
| `source_system` | Condicional | Igual que en tickets. |
| `ticket_external_id` | Sí | Ticket del lote o ya almacenado (FR-002b). |
| `external_id` | No | Si falta, identidad = ticket + sistema + orden de aparición de la fila entre las del mismo ticket (FR-014a). |
| `solution` | Sí | |
| `diagnosis`, `notes` | No | |
| `resolved_at` | No | Fecha. |
| `resolved_by` | No | Responsable en el origen (informativo). |
| `source_validation_status` | No | Informativo; nunca equivale a confirmación por técnico (FR-014). |

Los campos con saltos de línea o comas deben ir entre comillas dobles (RFC 4180).

## Equivalencia CSV ⇄ JSON

| JSON | CSV |
|---|---|
| `tickets[i].<campo>` | fila de `tickets` |
| `tickets[i].history[j]` | fila de `history` con `ticket_external_id = tickets[i].external_id` |
| `tickets[i].resolutions[k]` (posición k+1) | k-ésima fila de `resolutions` de ese ticket |
| `source_system` raíz | `--source-system` o columna `source_system` |

## Tratamiento del contenido

Todo el contenido es **dato no confiable** (FR-021): se valida y almacena como texto; nunca se
interpreta, evalúa ni ejecuta. Fórmulas tipo `=CMD(...)` en CSV se tratan como texto literal.
