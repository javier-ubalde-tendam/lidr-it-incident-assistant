# T062 — Evidencia RA-08: dataset real Mendeley *Help Desk Tickets*

> **Estado: T062 COMPLETADA (2026-12-20).** Evidencia de procedencia, ingesta, indexación y análisis con el código actual sobre el
> dataset real. Con ella, RA-08 figura como **«evidencia ejecutada con salvedades»** en `docs/academic-requirements.md` §6.1,
> `spec.md`, `README.md` y `evidence/README.md` (paso 5, autorizado por el responsable). Las salvedades están en §6. El paso 4
> (ciclo KB con datos reales) se descartó por decisión del responsable.

## 1. Procedencia y licencia

| Campo | Valor |
|---|---|
| Título | *Help Desk Tickets* |
| Contribuidor | Mohammad Abdellatif (Princess Sumaya University for Technology; Middle East Technical University) |
| Repositorio | Mendeley Data |
| Versión | 3 (publicada el 3 de agosto de 2026 según la página del dataset) |
| DOI | [10.17632/btm76zndnt.3](https://doi.org/10.17632/btm76zndnt.3) |
| Licencia | **CC BY 4.0** (uso, transformación y redistribución con atribución e indicación de cambios) |
| Comprobación | Datos de la ficha leídos en https://data.mendeley.com/datasets/btm76zndnt/3 el 2026-12-20. La página no ofrece texto de cita sugerido. |
| Integridad | Los SHA-256 de `issues.csv`, `sample_utterances.csv` e `issues_change_history.csv` coinciden con los publicados (`docs/ingestion-pipeline.md` §6.1) |
| Enmascarado | Hecho por el autor del dataset (marcadores `ph_code`, `ph_sql`, `ph_technical`, `ph_name`…); además se aplica la protección de la feature 001 al importar |

**Autorización de uso:** la licencia CC BY 4.0 permite el uso académico y la transformación con atribución. La atribución y la
descripción de los cambios están en `README.md` (§10, «Dataset real del dominio»). El envío de extractos a OpenAI para análisis
(I2-D2) y para generar resoluciones sintéticas (`synthesize_resolutions.py`) se hizo con autorización expresa del responsable.

Reglas de transformación, exclusiones, recuentos del original y limitaciones: [docs/ingestion-pipeline.md §6.1](../../../../docs/ingestion-pipeline.md).

## 2. Ingesta con la CLI de la feature 001 (`import/`)

Copias de los informes JSON generados por `scripts/import_tickets.py` (vía `scripts/data_pipeline/import_batches.ps1`), tomados de
`reports/import/canonical-mendeley-*` (fuera de Git). Contienen recuentos, hashes e incidencias, sin texto de tickets.

| Lote | Modo | Inicio (UTC) | Estado / código | Tickets leídos | Creados / actualizados / sin cambios | Resoluciones creadas | Indexados | Embeddings (peticiones / tokens) | Avisos / errores |
|---|---|---|---|---|---|---|---|---|---|
| `pilot-v1` | dry-run | 2026-12-02 17:06:41 | completed / 0 | 30 | 30 / 0 / 0 | 0 | — | 0 / 0 | 2 / 0 |
| `pilot-v1` | apply | 2026-12-02 17:13:01 | completed / 0 | 30 | 30 / 0 / 0 | 0 | 30 | 1 / 1.360 | 2 / 0 |
| `full-v1` | dry-run | 2026-12-02 17:13:59 | completed / 0 | 355 | 325 / 0 / 30 | 0 | — | 0 / 0 | 2 / 0 |
| `full-v1` | apply | 2026-12-02 17:14:10 | completed / 0 | 355 | 325 / 0 / 30 | 0 | 325 | 6 / 15.332 | 2 / 0 |
| `full-v2` | dry-run | 2026-12-03 08:25:02 | completed / 0 | 355 | 0 / 303 / 52 | 303 | — | 0 / 0 | 2 / 0 |
| `full-v2` | apply | 2026-12-03 08:25:14 | completed / 0 | 355 | 0 / 303 / 52 | 303 | 0 | 0 / 0 | 2 / 0 |

- Versión de la aplicación en la importación: 0.1.0. Modelo de embeddings: `openai:text-embedding-3-small@1536`.
- Los 2 avisos de cada lote son `secret_masked` (categoría `password`) en el historial de un ticket: la protección de 001 actuó.
- `full-v2` solo añade las 303 resoluciones **sintéticas** (`gpt-4o-mini`, `synthetic_unreviewed`); no cambia el texto indexado y por
  eso no hace peticiones de embeddings.
- No se copian los manifiestos ni los informes de transformación de `data/canonical/mendeley/` (lectura de datasets canónicos no
  autorizada); sus recuentos están en `docs/ingestion-pipeline.md` §6.1.

## 3. Estado actual en el entorno de desarrollo (`db-state.sql`, `db-state.txt`)

Consulta de solo lectura (2026-12-20, commit `64d761e`, migración 0005), sin texto de tickets. Resultado:

- **355 tickets `mendeley-helpdesk`**, todos `closed`, junto a 30 `fixture-i2d2` y 2.000 `synthetic-ops-v1` (sintéticos).
- **Índice vectorial:** 355 documentos `description` en estado `indexed` (`chunker_version` v1), 355 chunks con embedding de 1.536
  dimensiones (`text-embedding-3-small`). No hay unidades `summary` porque el origen no trae resumen. Coherente con MVP-04: solo se
  vectorizan descripción y resumen, no las resoluciones.
- **Resoluciones:** 303 vigentes, `imported` / `not_validated_by_technician` / `synthetic_unreviewed`.
- **Trabajos de importación:** los 3 `apply` de la tabla anterior, `completed`, con los mismos recuentos que los informes.
- **Análisis previos:** 3 análisis de tickets Mendeley del 2026-12-07 (ver §4).

La base procede de la consolidación del 2026-12-20 (`docs/entornos-docker.md`): los datos Mendeley son idénticos a los del entorno
de desarrollo original (comprobado con huellas MD5 de tickets y resoluciones). Copias: `data/db_backup/README.md`.

## 4. Análisis previos sobre tickets Mendeley (apoyo, no evidencia final)

Análisis 13, 14 y 15 (tickets `1004366`, `1004437`, `1004476`), ejecutados el 2026-12-07 en `db-dev-synthetic` con la app 0.2.0,
`gpt-6-luna` y `text-embedding-3-small`, con autorización expresa para enviar sus extractos (`reports/inc2-d2/db-dev-synthetic.md`).

| Análisis | Estado | Llamadas a herramientas (Triage / Investigador) | Antecedentes recuperados | Similitud máx. | Situación de evidencia | Pasos / causas |
|---|---|---|---|---|---|---|
| 13 (`1004366`) | completed | 3 / 3 | 5, todos `mendeley-helpdesk` | 0,496 | `relevant_without_resolutions` | 0 / 0 |
| 14 (`1004437`) | completed | 2 / 3 | 5, todos `mendeley-helpdesk` | 0,698 | `relevant_without_resolutions` | 0 / 0 |
| 15 (`1004476`) | completed | 1 / 4 | 10, todos `mendeley-helpdesk` | 0,720 | `relevant_without_resolutions` | 0 / 0 |

**Lectura:** el RAG recupera antecedentes reales del mismo dominio aunque la base contiene 2.030 tickets sintéticos, y los dos agentes
usan function calling real. El Investigador no propone pasos porque las resoluciones disponibles son `synthetic_unreviewed` y lo
explica (comportamiento esperado del guardarraíl). Son de una versión anterior a los incrementos 3 y 4, por lo que el paso 3 de T062
se repitieron con el código actual (§5).

## 5. Paso 3: análisis con el código actual (`analyses.sql`, `analyses.txt`)

Autorizado por el responsable el 2026-12-20 (coste). Entorno de desarrollo, commit `64d761e` (el árbol solo tenía cambios sin commit de
documentación y `scripts/db_snapshot.ps1`; el código de la aplicación es el de ese commit; `app_version` sigue declarando 0.2.0).
Snapshot previo `antes-ra08` (`scripts/db_snapshot.ps1 restore antes-ra08` vuelve al estado anterior). Ejecución por la API
(`POST /api/v1/tickets/{id}/analyze`) con el usuario `verificador.dev` (contraseña aleatoria regenerada, no conservada; sesión
cerrada al terminar). Mismos tickets que en §4 para poder comparar.

| Análisis | Ticket | HTTP / estado | Duración | Triage: iter. / herramientas | Investigador: iter. / herramientas | Antecedentes (todos `mendeley-helpdesk`) | Similitud máx. | Situación de evidencia | Pasos / causas | Equipo válido | Tokens entrada / salida | Coste estimado |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 19 | `1004366` | 201 / completed | 17,9 s | 4 / 3 | 8 / 7 | 7 | 0,515 | `relevant_without_resolutions` | 0 / 0 | no | 36.583 / 1.023 | 0,001559 USD |
| 20 | `1004437` | 201 / completed | 6,2 s | 3 / 2 | 3 / 2 | 5 | 0,698 | `relevant_without_resolutions` | 0 / 0 | no | 14.845 / 598 | 0,000677 USD |
| 21 | `1004476` | 201 / completed | 9,6 s | 4 / 3 | 5 / 4 | 5 | 0,720 | `relevant_without_resolutions` | 0 / 0 | sí | 25.450 / 959 | 0,001059 USD |

- **Configuración:** `gpt-6-luna` (devuelto por el proveedor), razonamiento `low`, prompts triage `68d40d992f9f` e investigador
  `61a5c916ff4b`, embeddings `openai:text-embedding-3-small@1536`, `top_k` 5. 0 reparaciones.
- **Function calling real en ambos agentes**, 21 llamadas `executed`: el Triage usa `search_similar_tickets` (1 petición de
  embeddings cada una, 4 en total) y `get_catalog` (31 valores); el Investigador usa `search_similar_tickets`, `get_ticket` y
  `get_ticket_resolutions` (consulta por ID en SQL, MVP-05).
- **RAG sobre datos reales:** los 17 antecedentes recuperados son tickets reales `mendeley-helpdesk`, aunque la base contiene 2.030
  sintéticos; el agente marca cada uno como relevante o no. Resoluciones entregadas: 1, 1 y 3, todas `not_validated_by_technician`.
- **Guardarraíl:** 0 citas, 0 pasos y 0 causas; nivel de evidencia `insufficient`, porque las únicas resoluciones disponibles son
  sintéticas sin revisar. Es el comportamiento esperado, no un fallo.
- **Índice sin cambios por los análisis:** 355 chunks Mendeley y 0 unidades distintas de `description`/`summary`.
- **Coste total LLM:** 0,003295 USD (según `agent_runs`; precios de `.env.example`); embeddings: 4 peticiones de consulta.
- **Comparación con §4:** misma situación de evidencia y mismo resultado (0 pasos) en los tres; el 19 recupera 7 antecedentes en vez
  de 5 (dos búsquedas del Triage) y el 21 recupera 5 en vez de 10. Variabilidad entre ejecuciones del proveedor, sin umbrales.
- **Catálogo mezclado:** el Triage propone a tickets reales categorías del catálogo sintético («Pagos» en el 19 y «Despliegue» en el
  20, junto a «Ticket»), confirmando la salvedad del catálogo.
- Las respuestas completas de la API (con texto de tickets) no se versionan; los datos de esta sección salen de la BD.

## 6. Salvedades declaradas

- Las resoluciones de Mendeley son **sintéticas** y sin revisar; RA-08 admite datos sintéticos como complemento, no como sustituto.
- Solo el 0,5 % del dataset tiene texto (355 de 66.691 tickets); todos cerrados, en inglés y enmascarados.
- El catálogo de categorías y equipos mezcla valores reales y sintéticos: el Triage puede proponer valores sintéticos a tickets reales.
- Las evaluaciones T053–T056 usan datos sintéticos y no son una línea base con datos reales (FR-047).
- No se ha demostrado el ciclo KB con datos reales: sin resoluciones confirmadas en tickets Mendeley, el asistente no propone pasos
  para ellos (paso 4 descartado).

## 7. Cierre de T062

| Paso | Estado |
|---|---|
| (1) Atribución CC BY 4.0 en `README.md` §10 | Hecho |
| (2) Evidencia de ingesta e indexación (§2, §3) | Hecho |
| (3) Análisis 19–21 con proveedores reales (§5) | Hecho (autorizado; 0,0033 USD) |
| (4) Ciclo KB con datos reales | **Descartado** por el responsable |
| (5) Actualización de matriz, spec, README e índice | Hecho (autorizado, D-14) |
