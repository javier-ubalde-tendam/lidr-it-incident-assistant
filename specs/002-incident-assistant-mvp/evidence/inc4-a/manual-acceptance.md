# Aceptación manual del incremento 4-A (US5: escenarios E y F) — instrucciones

**Estado: CONFIRMADA por el responsable (2026-12-08), con R7 (US5-AS7 en este entorno) PARCIAL
por decisión expresa.** E.1, E.1b, E.2 (con la corrección de avisos de página obsoleta), F,
`sync_index` sin y con proveedor, indexación solo de descripción y resumen y ausencia de recálculo:
OK. E.3: el antecedente X y su resolución confirmada llegan al Investigador, pero este citó la
resolución importada del mismo ticket. `0005` aplicada en `db-dev-synthetic` (copia previa
`reports/inc4-a/before-0005.dump`).

## Entorno recomendado

Entorno sintético persistente `db-dev-synthetic` (Mendeley + sintéticos; solo demostración).
Puertos: PostgreSQL 55436 · API 18004 · UI 18504. **No uses nunca `down -v`.** No se toca Mendeley
ni se reindexa ningún dataset: solo se indexan los tickets que reciban una resolución confirmada
(y únicamente en la parte con proveedor real, si se autoriza).

La aceptación se divide en dos partes:

| Parte | Proveedores | Qué acredita |
|---|---|---|
| **1. Offline** | `EMBEDDING_PROVIDER=none`, sin análisis nuevos | E.1–E.2 (alta, validación, corrección, historial, doble envío, conflicto, separación IA/humano, elegibilidad, aviso `disabled`), F (reimportación) y `sync_index` sin proveedor (código 3) |
| **2. Proveedor real** (requiere autorización y coste) | Embeddings reales y 1 análisis | Indexación efectiva solo de descripción y resumen, recuperación de pendientes con `sync_index`, E.3 (el análisis de un ticket similar cita la resolución y su versión) |

## Paso previo que requiere tu autorización expresa: aplicar `0005`

`0005` es aditiva y reversible: añade cuatro columnas nulas a `ticket_resolution_versions` y el
índice único parcial `uq_ticket_resolutions_one_confirmed`. Si existiera algún ticket con más de una
resolución `technician_confirmed`, la migración se detiene sin cambiar nada (comprobación previa
abajo). Desde la raíz del repositorio:

```powershell
$env:POSTGRES_HOST_PORT = "55436"; $env:API_HOST_PORT = "18004"; $env:UI_HOST_PORT = "18504"
docker compose -p db-dev-synthetic up -d db
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c "SELECT count(*) FROM (SELECT ticket_id FROM ticket_resolutions WHERE provenance = 'technician_confirmed' GROUP BY ticket_id HAVING count(*) > 1) d"
```

Si el resultado es `0`, copia de seguridad, reconstrucción con el código de I4-A y migración:

```powershell
docker compose -p db-dev-synthetic exec -T db pg_dump -U incidents -d incidents -Fc -f /tmp/before-0005.dump
docker compose -p db-dev-synthetic cp db:/tmp/before-0005.dump ./reports/inc4-a/before-0005.dump
docker compose -p db-dev-synthetic build api ui
docker compose -p db-dev-synthetic run --rm migrate
$env:EMBEDDING_PROVIDER = "none"
docker compose -p db-dev-synthetic up -d api ui
```

Reversión (si fuese necesaria): `docker compose -p db-dev-synthetic run --rm api alembic downgrade 0004`
(elimina solo las columnas y el índice de `0005`; los datos de esas columnas se perderían).

Estado inicial para comparar al final:

```powershell
$q = "SELECT md5(string_agg(t::text, '' ORDER BY id)) FROM tickets t; SELECT md5(string_agg(v::text, '' ORDER BY id)) FROM ticket_resolution_versions v JOIN ticket_resolutions r ON r.id = v.resolution_id WHERE r.provenance = 'imported'; SELECT count(*) FROM analyses; SELECT count(*) FROM approval_decisions;"
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c $q
```

Anota también una marca de tiempo para revisar los logs de la API. UI: `http://127.0.0.1:18504`.

## Casos concretos elegidos (estado comprobado el 2026-12-08)

| Papel | Ticket | Estado | Motivo |
|---|---|---|---|
| **X** (E.1, E.1b, E.2, E.3) | `FX-A-04` (id 2359) | Nuevo, no elegible | Abierto, sin indexar y con análisis 1 con recomendaciones de IA |
| Doble envío | `FX-H-01` (id 2382) | En curso, no elegible | Abierto sin resolución |
| **Y** (E.3, parte 2) | `FX-A-03` (id 2358) | Cerrado, indexado | Misma familia que X (stock en tienda) |

No hay unidades pendientes de indexar en el entorno (0), así que en la parte 2 `sync_index` solo
indexará X y `FX-H-01`.

## Parte 1 — Offline (sin llamadas a OpenAI)

**No pulses «Analizar incidencia».** Con `EMBEDDING_PROVIDER=none`, registrar o corregir no llama a
ningún proveedor.

### E.1 Alta en un ticket abierto (no indexado)

Filtra por estado «Nuevo» o «En curso» y abre un ticket **X** sin resolución confirmada. Anota su
`id` y comprueba `is_search_eligible = false`:

```powershell
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c "SELECT status, is_search_eligible FROM tickets WHERE id = <X>"
```

- [ ] La sección **Resolución confirmada por el técnico** aparece separada de *Datos originales*,
      *Resultados de IA* y *Decisión humana*, con el formulario **vacío**.
- [ ] Enviar sin solución (o solo espacios) ⇒ «La solución es obligatoria.» y no se registra nada.
- [ ] Registra solución y pasos (diagnóstico y referencias opcionales) ⇒ «Confirmada por técnico ·
      versión 1», tu nombre y fecha/hora; aviso de que **la indexación está desactivada**.
- [ ] La consulta anterior devuelve el **mismo estado** y `is_search_eligible = true`.
- [ ] *Resoluciones históricas* muestra la resolución como confirmada, con pasos y referencias.

### E.1b Separación respecto de la IA (ticket ya analizado)

Abre un ticket con análisis y recomendaciones de IA (p. ej. `FX-B-04`, análisis 2).

- [ ] El formulario de resolución está **vacío** y no hay ningún botón para copiar o usar las
      recomendaciones del Investigador.
- [ ] Registra una resolución redactada por ti ⇒ el texto guardado es solo el tuyo; *Resultados de
      IA* no cambia.

### E.2 Corrección, historial, doble envío y conflicto

- [ ] En X, «Corregir la resolución» sin motivo ⇒ «El motivo de la corrección es obligatorio.».
- [ ] Con motivo ⇒ versión 2 vigente; «Historial de versiones (2)» muestra la v1 «sustituida» con
      su autor, fecha y la v2 con el motivo.
- [ ] **Doble envío del alta**: abre otro ticket abierto en dos pestañas y registra en ambas ⇒ la
      segunda muestra «ya tenía una resolución confirmada» y la guardada; solo hay una.
- [ ] **Conflicto de versión**: abre X en dos pestañas; corrige en la primera y después en la
      segunda ⇒ «La resolución ha cambiado desde que la consultó» y se muestra la vigente; no se
      crea ninguna versión sobre la antigua.
- [ ] Logs de la API desde la marca: ninguna línea `llm_call` ni `embedding_call`:
      `docker compose -p db-dev-synthetic logs api --since <marca> | Select-String "llm_call|embedding_call"`.

### F. Reimportación (resoluciones, versiones y decisiones)

```powershell
$q = "SELECT md5(string_agg(x::text, '' ORDER BY x.id)) FROM (SELECT v.* FROM ticket_resolution_versions v JOIN ticket_resolutions r ON r.id = v.resolution_id WHERE r.provenance = 'technician_confirmed') x; SELECT md5(string_agg(d::text, '' ORDER BY id)) FROM approval_decisions d; SELECT count(*) FROM analyses;"
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c $q
docker compose -p db-dev-synthetic run --rm -e EMBEDDING_PROVIDER=none api python scripts/import_tickets.py --file /data/samples/fixture-i2d2/batch-v2.json
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c $q
```

- [ ] Los tres valores son idénticos antes y después.
- [ ] En la UI, las resoluciones confirmadas, su historial y las decisiones siguen iguales.

### Recuperación de pendientes sin proveedor

```powershell
docker compose -p db-dev-synthetic run --rm -e EMBEDDING_PROVIDER=none api python scripts/sync_index.py --pending
```

- [ ] Imprime `tickets_indexed`, `units_indexed`, `failures` y `pending_remaining` y termina con
      código 3 (quedan pendientes; proveedor desactivado). No crea `ingestion_jobs`.

Al terminar la parte 1: `md5` de `tickets` y de las versiones **importadas** idénticos a los
iniciales.

## Parte 2 — Proveedor real (solo con autorización; consume API)

Consumo estimado: indexación de los tickets que recibieron resolución en la parte 1 (2 unidades
cortas por ticket ⇒ pocas llamadas de embeddings, < 2 000 tokens) y **un** análisis (Triage +
Investigador, ~13 000 tokens según las ejecuciones de I2-D2).

```powershell
Remove-Item Env:EMBEDDING_PROVIDER
docker compose -p db-dev-synthetic up -d api
docker compose -p db-dev-synthetic run --rm api python scripts/sync_index.py --pending --limit 20
docker compose -p db-dev-synthetic run --rm api python scripts/kb_query.py index-stats
```

- [ ] `sync_index` termina con código 0 y `pending_remaining = 0` (o 3 con los pendientes que ya
      hubiera en el entorno; revisa `pending_remaining`). X queda indexado.
- [ ] `index-stats` solo muestra unidades `description` y `summary` (ningún chunk de resoluciones).
- [ ] Corregir X sin cambiar el ticket ⇒ aviso «ya estaba al día» (`unchanged`) y ninguna línea
      `embedding_call` en los logs de esa petición.
- [ ] **E.3**: analiza un ticket **Y** con descripción similar a X ⇒ X aparece entre los
      antecedentes y la resolución se cita como «confirmada por técnico» con la **versión** vigente.

## Primera pasada (2026-12-08, responsable del proyecto)

| Paso | Resultado | Análisis |
|---|---|---|
| 1 alta X, 1b separación IA | OK | `FX-A-04` `new|t` tras el alta |
| 2 corrección / conflicto | **Parcial** | Sin versión duplicada, pero **sin aviso** en la pestaña obsoleta |
| 3 doble envío | **Parcial** | Una sola resolución (`2382|1`), pero **sin aviso** en la segunda pestaña |
| 4 logs sin proveedores | OK | Sin `llm_call` ni `embedding_call` |
| 5 F reimportación | OK (informe) | Importación: 0 tickets, historial y resoluciones modificados; la huella posterior no se llegó a calcular (repetir) |
| 6 `sync_index` sin proveedor | OK | `pending_remaining = 2`, código 3 |
| 7 `sync_index` real + `index-stats` | OK | 2 tickets, 2 unidades (`FX-*` sin resumen), 0 fallos; solo `description` |
| 8 corrección sin recálculo | **Parcial** | Versión 3 creada (correcto: toda corrección es versión); 0 `embedding_call`; el aviso «ya estaba al día» no se vio |
| 9 E.3 con `FX-A-03` | **No concluyente** | Los 10 antecedentes fueron `SYN-*` (similitud 0,68–0,72); `FX-A-04` no estaba en el top-10 de `FX-A-03`. Mal emparejamiento por la densidad de sintéticos casi duplicados, no un defecto de I4-A |
| 10 versiones importadas | OK | Huella completa idéntica a la anterior a 0005 (`f08d1857…`) |

**Corrección aplicada (T043)**: en el navegador, un envío desde una pestaña obsoleta se procesa tras
volver a pintar con el estado actual; el formulario antiguo ya no existe y el envío se descartaba
sin aviso (el AppTest anterior simulaba la carrera en el servidor y no lo detectaba). Se añade un
aviso de página obsoleta (mismo patrón que la decisión en I3) y un *toast* con el resultado de cada
envío. Tests nuevos del flujo real; frontend 152 passed, estática sin incidencias
(`reports/inc4-a/frontend-run2/`, `reports/inc4-a/lint/frontend-run2.log`). `ui` reconstruida.

**Nuevo Y para E.3**: `FX-A-01` (id 2356). Según los vectores almacenados, `FX-A-04` es su 6.º
vecino: entra en los 10 antecedentes del Investigador (no en los 5 del Triage).

## Segunda pasada (2026-12-08)

| Paso | Resultado |
|---|---|
| R1 doble envío (`FX-I-01`) | OK: aviso de página obsoleta y resolución guardada. Ajuste: el aviso salía como `info`; pasa a `warning` (amarillo) y también como *toast* |
| R2 conflicto (`FX-A-04`) | OK: aviso amarillo, sin versión nueva |
| R3 índice al día | OK |
| R4 reimportación (F) | OK: huellas idénticas antes y después (`4a0636a8…`, `2bf533f2…`, 16 análisis) |
| R5 E.3 (`FX-A-01`) | No concluyente: el Investigador pidió 5 antecedentes y `FX-A-04` era el 6.º |

**Nuevo par para E.3** (vecino n.º 1 según los vectores almacenados): X = `SYN-00457` (id 812,
cerrado e indexado, sin confirmada), Y = `FX-A-02` (id 2357); similitud 0,804, siguiente 0,778.
Además, registrar en X (ya indexado) debe dar `unchanged` sin llamadas de embeddings (US5-AS4,
segunda parte).

## Tercera pasada (2026-12-08)

| Paso | Resultado |
|---|---|
| R1 bis (`FX-J-01`) | OK: *toast* y aviso amarillo en la pestaña obsoleta |
| R6 alta en `SYN-00457` ya indexado | OK: `unchanged`, 0 `embedding_call` (US5-AS4, segunda parte) |
| R7 E.3 con `FX-A-02` (análisis 18) | **Parcial**: `SYN-00457` es antecedente entregado y citado; su resolución confirmada (v1, `technician_confirmed`) se **entregó** al Investigador, pero este citó solo la resolución **importada** del mismo ticket (`source_validation_status = ops_llm_authored`), 6 veces |

Comprobado en `analysis_sources` y `analyses.investigation_result` del análisis 18. En la prueba
controlada de T045 (X sin resolución importada) la confirmada se cita con versión exacta.

## Riesgo abierto (aceptado)

Cuando un antecedente tiene a la vez resolución confirmada e importada, el Investigador puede citar
solo la importada. No es un defecto de I4-A (la confirmada se entrega con su versión) sino de
priorización del agente, fuera del alcance de I4-A. La evidencia de US5-AS7/SC-008 es T045
(ejecución focalizada OK) y su ejecución completa en T059; la priorización se medirá en la
evaluación de US6 (T050).

## Confirmación formal

Cuando las partes autorizadas estén comprobadas, indícalo para marcar el escenario E/F del
checkpoint intermedio de US5. La ejecución focalizada de T045 y su evidencia (T059) son
independientes de esta guía.
