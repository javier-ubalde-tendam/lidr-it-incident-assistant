# Aceptación manual del incremento 3 (T038) — instrucciones

**Estado: CONFIRMADA por el responsable (2026-12-07).** Todos los puntos B→D, F (decisiones), A, C y G se comprobaron OK; incidencias detectadas y corregidas durante la aceptación: aviso explícito de página obsoleta en doble envío y errores de la guía (recuento de decisiones, caso C).

## Entorno recomendado

Entorno sintético persistente `db-dev-synthetic` (Mendeley + sintéticos; solo demostración). Comprobado **sin modificarlo**:

| Elemento | Estado actual |
|---|---|
| Migración | **0003** (la tabla `approval_decisions` **no existe**) |
| Análisis reutilizables | 15 existentes; **13 con propuesta válida de equipo** (ids 1–12 y 15) y 2 sin ella (ids 13 y 14, tickets Mendeley `1004366` y `1004437`) |
| Usuarios | `demo.javi` y `verificador.dev` (activos); contraseñas no se comparten en conversaciones |
| Puertos | PostgreSQL 55436 · API 18004 · UI 18504 |

No hace falta ninguna llamada nueva a OpenAI: **no pulses «Analizar incidencia»** (consumiría API). Si se prefiriese analizar algún ticket nuevo, hay que autorizarlo antes.

### Paso previo que requiere tu autorización expresa

Aplicar `0004` (aditiva y reversible: crea solo `approval_decisions`, su función y su *trigger*) y reconstruir `api`/`ui` de ese proyecto con el código de I3. No se ha hecho nada de esto. Si lo autorizas (o lo ejecutas tú), desde la raíz del repositorio:

```powershell
$env:POSTGRES_HOST_PORT = "55436"; $env:API_HOST_PORT = "18004"; $env:UI_HOST_PORT = "18504"
docker compose -p db-dev-synthetic exec -T db pg_dump -U incidents -d incidents -Fc -f /tmp/before-0004.dump
docker compose -p db-dev-synthetic cp db:/tmp/before-0004.dump ./reports/inc3/before-0004.dump
docker compose -p db-dev-synthetic build api ui
docker compose -p db-dev-synthetic run --rm migrate
docker compose -p db-dev-synthetic up -d api ui
```

Nunca uses `down -v` en este entorno. Reversión (si fuese necesaria): `docker compose -p db-dev-synthetic run --rm api alembic downgrade 0003` (solo elimina `approval_decisions`).

Antes de empezar, anota el estado de los datos originales (se compara al final):

```powershell
$q = "SELECT md5(string_agg(t::text, '' ORDER BY id)) FROM tickets t; SELECT count(*) FROM analyses; SELECT count(*) FROM approval_decisions;"
docker compose -p db-dev-synthetic exec -T db psql -U incidents -d incidents -tA -c $q
```

UI: `http://127.0.0.1:18504`.

## Regresión A (consulta sin IA)

- [ ] Identificación errónea ⇒ mensaje genérico; correcta ⇒ acceso y nombre en la barra lateral.
- [ ] Filtrar (texto, estado, prioridad, categoría, equipo), paginar y abrir un ticket: datos originales, historial y resoluciones con su procedencia.
- [ ] Marca de tiempo antes y después: `docker compose -p db-dev-synthetic logs api --since <marca> | Select-String "llm_call|embedding_call"` sin coincidencias.

## B → D. Del ticket a la decisión humana (sin nuevas llamadas a OpenAI)

Abre cada ticket desde el listado (no analices):

1. **Aprobar**: `FX-A-04` (análisis 1, propuesta «Inventory Apps»). Comprueba que se muestran por separado *Datos originales*, *Resultados de IA* y *Decisión humana*; que antes de enviar no se ha registrado nada; elige «Aprobar el equipo propuesto» y **Registrar decisión**.
   - [ ] Aparece «Decisión registrada: Aprobada» con tu nombre, fecha/hora y la propuesta original (equipo, categoría y prioridad como sugerencias).
   - [ ] El formulario queda deshabilitado y no ofrece repetir la decisión.
2. **Modificar**: `FX-B-04` (análisis 2, «Order Management»). Elige «Modificar el equipo», otro equipo del selector (no incluye el propuesto) **y** una observación.
   - [ ] Sin observación o sin equipo el envío se rechaza en pantalla y no se registra nada.
   - [ ] Registrada: equipo final distinto del propuesto y observación visibles.
3. **Rechazar**: `FX-C-04` (análisis 3). «Rechazar la propuesta» con observación (sin ella no se envía).
   - [ ] «Decisión registrada: Rechazada» y «Sin equipo final».
4. **Sin propuesta válida**: ticket Mendeley `1004366` (análisis 13).
   - [ ] Aviso de que no hay propuesta válida y formulario deshabilitado.
5. **Decisión duplicada / doble envío**: abre `FX-E-06` (análisis 4) en dos pestañas; decide en la primera y envía también en la segunda.
   - [ ] La segunda muestra «ya tenía una decisión registrada» y la decisión guardada; no se crea otra.
6. **Original intacto**: en cada ticket decidido, «Equipo asignado» (datos originales) no cambia y la decisión aparece solo en *Decisión humana*.
   - [ ] Al terminar, `md5` de `tickets` idéntico al anotado y `analyses` = 15. `approval_decisions` = 4 (FX-A-04, FX-B-04, FX-C-04, FX-E-06) más las que añadas.
   - [ ] Logs de la API desde el inicio de esta sección sin `llm_call` ni `embedding_call`.

## F. Reimportación (parte de decisiones)

Reimporta el lote de fixture (sin OpenAI: `EMBEDDING_PROVIDER=none`; el lote no cambia, no hay nada que indexar):

```powershell
docker compose -p db-dev-synthetic run --rm -e EMBEDDING_PROVIDER=none api python scripts/import_tickets.py --file /data/samples/fixture-i2d2/batch-v2.json
```

- [ ] Las decisiones (`SELECT * FROM approval_decisions ORDER BY id`) son idénticas a las anteriores.
- [ ] En la UI siguen mostrándose con el mismo autor y fecha; el detalle del ticket sigue indicando el análisis más reciente.

## Regresión C y G

- [ ] **C**: abre `FX-F-04` (análisis 5) y el ticket Mendeley `1004366` (análisis 13). Ambos están en `relevant_without_resolutions`: la UI muestra la situación y la explicación de evidencia insuficiente y **no** muestra «Pasos sugeridos». (`FX-G-01` no sirve aquí: en este entorno mezclado quedó en `relevant_with_resolutions`; el caso puro `insufficient_relevance` se cubre en pruebas automáticas y en la evidencia de I2.)
- [ ] **G**: `docker compose -p db-dev-synthetic run --rm api python scripts/manage_users.py deactivate --username verificador.dev` (usuario técnico, no el tuyo) y comprueba con una sesión de ese usuario que la siguiente acción devuelve a la identificación; reactívalo después con `activate`.

## Confirmación formal

Cuando todo lo anterior esté comprobado, indícalo para marcar T038 como completada. Si algo falla, anótalo aquí y se corrige antes de cerrar el incremento.
