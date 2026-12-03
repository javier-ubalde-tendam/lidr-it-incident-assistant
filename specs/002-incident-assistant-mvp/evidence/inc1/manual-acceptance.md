# Aceptación manual de T014 — escenarios A y G (ACEPTADA, 2026-12-03)

> **Estado: aceptada.** El responsable confirmó uno por uno los 12 puntos del escenario A y los 4
> pasos del escenario G tras revisarlos manualmente en la UI (confirmación recibida el 2026-12-03,
> primera por el resumen general y después punto a punto). Las pruebas automatizadas no sustituyen
> esta aceptación.
>
> Leyenda: ☑ confirmado por el responsable · «[log]» corroboración objetiva (logs de la API, solo
> rutas y códigos; no sustituye la confirmación). El usuario usado fue `demo.javi` (no
> `demo.tecnico`, que figura en los pasos).

**Responsable**: javier-ubalde-tendam · **Fecha**: 2026-12-03 · **Resultado global**: ☑ aceptado ☐ rechazado

## 0. Preparación

La BD de desarrollo ya está migrada (`0002`) y contiene los 355 tickets de Mendeley; **no** se
reimporta. No hay usuarios: se crea uno de demostración.

```powershell
cd C:\Workspaces\lidr-it-incident-assistant
docker compose up -d --build api ui      # arranca (y reconstruye) API y UI; db ya está en marcha
docker compose run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
```

Salida esperada: `created user id=1`. Pide la contraseña por la entrada interactiva (≥ 12 caracteres;
no se guarda en el repositorio). Si ya existe, usar `list` o `set-password`.

Comprobaciones previas: `curl.exe -s http://127.0.0.1:8000/health` ⇒ `"status":"ok"` y
`"revision":"0002"`; abrir **http://127.0.0.1:8501** ⇒ pantalla de identificación en español.

☐ Preparación correcta

## A. Identificación y consulta sin LLM ni proveedores de IA

Antes de las consultas, anotar la marca de tiempo y los recuentos de las tablas existentes:

```powershell
$mark = (Get-Date).ToUniversalTime().ToString("o")
$q = "SELECT (SELECT count(*) FROM tickets), (SELECT count(*) FROM ticket_journal_entries), (SELECT count(*) FROM ticket_resolutions), (SELECT count(*) FROM ticket_resolution_versions), (SELECT count(*) FROM index_documents), (SELECT count(*) FROM index_chunks);"
docker compose exec -T db psql -U incidents -d incidents -tA -c $q     # esperado: 355|7779|303|303|355|355
```

Recuentos **antes**: `355|7779|303|303|355|355` (`evidence/inc2-a/counts-before.txt`, capturados
antes de I2-A con la BD en revisión `0002`; no se anotó la marca `$mark` del recorrido).

En la UI (http://127.0.0.1:8501):

1. ☑ Usuario `demo.tecnico` con contraseña errónea ⇒ mensaje genérico («Credenciales no válidas.»), sin
   indicar qué dato falla. [log]: `POST /auth/login` ⇒ 401 registrados.
2. ☑ Un usuario con formato no permitido (p. ej. `Demo.Tecnico`) ⇒ mensaje de formato; no se envía ni se
   cambia a minúsculas. La pantalla indica el formato permitido.
3. ☑ Credenciales correctas ⇒ acceso; la barra lateral muestra «Técnico Demo» y «Cerrar sesión».
   [log]: `POST /auth/login` ⇒ 200 registrados.
4. ☑ Listado: «355 incidencias», «Página 1 de 15», filas con identificador, estado, título, prioridad,
   categoría, equipo («No disponible»), apertura e indicador «Sin análisis».
5. ☑ Paginación: «Siguiente» ⇒ página 2 (INC distintos); «Anterior» vuelve; en la página 15 «Siguiente»
   está desactivado.
6. ☑ Filtros: Prioridad `High` ⇒ 122; Categoría `Deployment` ⇒ 9; Estado «Cerrado» ⇒ 355; Estado «Nuevo»
   ⇒ «No hay incidencias que coincidan…»; «Limpiar filtros» restaura 355. Búsqueda por un identificador
   concreto ⇒ 1 resultado. El filtro «Equipo» está desactivado con la nota «Sin valores en el catálogo
   para: equipo».
7. ☑ «Ver detalle» de un ticket con resolución: se ven **Datos originales** (con «Este ticket no tiene
   resumen…», marcadores `ph_*` literales y la nota explicativa), el **Historial** (comentarios y eventos
   del sistema, más recientes primero; aviso de 50 entradas si es largo), **Resoluciones históricas**
   (recuadro amarillo «Resolución importada · No validada por un técnico…», sin presentarse como
   confirmada), y las secciones reservadas **Resultados de IA** y **Decisión humana**.
8. ☑ Un ticket sin resolución muestra «Este ticket no tiene resoluciones registradas.».
9. ☑ «Volver al listado» conserva los filtros y la página.
10. ☑ Recargar el navegador (F5) ⇒ vuelve a pedir identificación (el token vive solo en la sesión).
11. ☑ «Cerrar sesión» ⇒ pantalla de identificación con aviso; no se ven datos. [log]:
    `POST /auth/logout` ⇒ 204 registrados.
12. ☑ Sin sesión, la API rechaza: `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8000/api/v1/tickets`
    ⇒ `401`.

Al terminar, repetir los recuentos y comprobar los logs:

```powershell
docker compose exec -T db psql -U incidents -d incidents -tA -c $q     # después: idéntico al de antes
docker compose logs api --since $mark | Select-String "llm_call|embedding_call"   # sin coincidencias
```

Recuentos **después** (comprobados por el asistente, solo lectura, 2026-12-03, tras el recorrido de A
y G): `355|7779|303|303|355|355` · ☑ idénticos a los de antes · ☑ 0 coincidencias de
`llm_call|embedding_call` en los registros de la API desde su arranque (con `EMBEDDING_PROVIDER=openai`
por defecto; no se anotó `$mark`, así que el rango cubre todo el recorrido y más) · las tablas de
análisis no existen (0 de 4), por lo que no se consultó `agent_runs`.

☑ Escenario A aceptado · Observaciones: ninguna del responsable. [log] compatible con el recorrido:
`login` 200 y 401, `logout` 204, listados, catálogos y detalles ⇒ 200 (solo rutas y códigos).

## G. Usuario desactivado

1. ☑ Con la sesión de `demo.tecnico` abierta en la UI (listado visible), en otra terminal:

```powershell
docker compose run --rm api python scripts/manage_users.py deactivate --username demo.tecnico
```

   [log/BD]: `demo.javi` figura con `is_active = false` y `deactivated_at = 2026-12-03 11:44:43 UTC`.

2. ☑ En la UI, realizar cualquier acción (p. ej. «Siguiente» o «Ver detalle») ⇒ vuelve a la pantalla de
   identificación con el aviso «Su sesión ha caducado o ya no es válida…», sin datos visibles.
   [log]: `GET /catalog` ⇒ 401 y `GET /tickets` ⇒ 401 tras la desactivación.
3. ☑ Intentar acceder de nuevo con `demo.tecnico` ⇒ credenciales no válidas (mensaje genérico).
   [log]: `POST /auth/login` ⇒ 401.
4. ☑ (Opcional) Reactivar: `docker compose run --rm api python scripts/manage_users.py activate --username demo.tecnico`.
   El responsable confirmó «ok»; **observación**: a las 12:45 locales la BD seguía mostrando al
   usuario desactivado (el paso es opcional y no condiciona la aceptación). Para reactivarlo:
   `docker compose run --rm api python scripts/manage_users.py activate --username demo.javi`.

☑ Escenario G aceptado · Observaciones: ninguna del responsable.

## Cierre

A y G aceptados el 2026-12-03: T014 se marca como `[X]` en `tasks.md`. La parte automatizada del
checkpoint está en `evidence/inc1/{offline,frontend}/` (véase `resumen.md`).
