# Evidencias del grupo I1-C (T012–T014) — checkpoint del incremento 1

**Fecha**: 2026-12-03 · **Estado**: T012–T014 completadas; **T014 aceptada manualmente por el
responsable el 2026-12-03** (escenarios A y G del quickstart, véase `manual-acceptance.md`). La parte
automatizada del checkpoint está ejecutada y verde, pero no sustituye a la aceptación humana.

Los informes de cada ejecución se conservan por separado (`REPORTS_DIR`) y también en
`reports/inc1-c/` (ignorado por Git).

## Contenido

| Ruta | Contenido |
|---|---|
| `tdd-red/junit-red.xml` | Fase roja: los 5 módulos de test nuevos fallan en la recogida antes de implementar (`ImportError`) |
| `frontend/` | Suite completa del frontend (82 tests): `junit.xml`, `traceability-frontend.json` |
| `offline/` | Suite offline completa del backend, incluida la regresión de 001 (1055 tests): `junit.xml`, `traceability.json` |
| `acceptance-us1/` | Aceptación US1 (7 tests) |
| `scope-guards/` | Guardas de alcance de la API (lista blanca de rutas y guardas R-21; 6 tests) |
| `static/static-checks.log` | `ruff check`, `ruff format --check` y `mypy` de backend y frontend (códigos de salida incluidos) |
| `exploration/` | Recorrido exploratorio con la API real y los 355 tickets de Mendeley: `explore.py`, `exploration-summary.json` (solo contadores) y recuentos de tablas antes/después |
| `manual-acceptance.md` | Guion y plantilla de la aceptación manual de T014 (**sin completar**) |

## Comandos ejecutados (Docker Compose; el código de salida real se contrastó con JUnit)

```powershell
# Frontend completo (exit 0; JUnit: 82 tests, 0 fallos, 0 errores, 0 omitidos)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc1-c/frontend `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-c/frontend/junit.xml" ui-test pytest
# Backend offline completo con la regresión de 001 (exit 0; JUnit: 1055 tests, 0 fallos, 0 errores, 0 omitidos; 6 `provider` deseleccionados)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc1-c/offline `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-c/offline/junit.xml" test pytest -m "not provider"
# Aceptación US1 (exit 0; 7 tests) y guardas de alcance (exit 0; 6 tests)
docker compose --profile test run --rm -e REPORTS_DIR=/reports/inc1-c/acceptance-us1 `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-c/acceptance-us1/junit.xml" test pytest tests/acceptance/test_us1_auth_query.py
docker compose --profile test run --rm -e REPORTS_DIR=/reports/inc1-c/scope-guards `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc1-c/scope-guards/junit.xml" test pytest tests/unit/test_api_surface.py tests/integration/test_scope_guards.py
# Calidad estática (todos exit 0)
docker compose --profile test run --rm test ruff check .          # backend: All checks passed
docker compose --profile test run --rm test ruff format --check . # backend: 203 ficheros ya formateados
docker compose --profile test run --rm test mypy                  # backend: 93 ficheros, sin errores
docker compose --profile test run --rm ui-test ruff check .       # frontend: All checks passed
docker compose --profile test run --rm ui-test ruff format --check .  # frontend: 19 ficheros
docker compose --profile test run --rm ui-test mypy               # frontend: 11 ficheros, sin errores
```

Las pruebas automatizadas usan bases de datos temporales y *fixtures* sintéticos; ninguna depende de
Mendeley ni de la BD de desarrollo. El frontend se prueba con `httpx.MockTransport` y `AppTest`
(unit; sin red ni PostgreSQL).

## Entorno de desarrollo (preparación)

- La BD de desarrollo estaba en la revisión `0001` (sin `users`). Se hizo una copia previa
  (`reports/inc1-c/env/pre-0002.dump`, ignorada por Git) y se aplicó **solo** la migración `0002`
  existente (I1-A) tras reconstruir las imágenes `migrate`/`api`/`ui`. Recuentos de
  `tickets`, `ticket_journal_entries`, `ticket_resolutions`, `ticket_resolution_versions`,
  `index_documents` e `index_chunks` antes y después: `355|7779|303|303|355|355` (idénticos; también
  tras el recorrido exploratorio, `exploration/counts-*.txt`).
- Para el recorrido exploratorio se creó un usuario temporal (`inc1c.exploracion`, contraseña
  aleatoria) y se **eliminó** después junto con sus sesiones; la BD queda sin usuarios.
- `api` y `ui` se levantaron con `EMBEDDING_PROVIDER=none` durante la exploración y se detuvieron al
  terminar; `db` sigue en ejecución con sus datos.

## Recorrido exploratorio (API real + 355 tickets de Mendeley, `AppTest` con el cliente HTTP real)

Resultado: **0 problemas** (`exploration/exploration-summary.json`).

- Login erróneo ⇒ mensaje genérico del backend («Credenciales no válidas.»); login correcto ⇒ nombre
  visible en la barra lateral; logout ⇒ vuelve a la identificación y el token queda revocado.
- Listado: 355 incidencias, 15 páginas de 25; la paginación recorre los 355 tickets sin duplicados.
- Filtros con valores existentes: cada categoría (`Deployment` 9, `HD Service` 9, `Ticket` 337) y
  prioridad (`Blocker` 21, `High` 122, `Highest` 51, `Low` 9, `Medium` 152) devuelve exactamente el
  recuento del catálogo; `closed` ⇒ 355; `new` y «con análisis» ⇒ vacío con mensaje y «Limpiar
  filtros» restaura el listado; la búsqueda por identificador devuelve 1 resultado.
- Catálogo de equipos **vacío** (`assignment_group` nulo en los 355): el filtro «Equipo» aparece
  desactivado, con la nota «Sin valores en el catálogo para: equipo», y no se inventa ningún valor.
- Detalle de **los 355 tickets**: todos renderizan sin errores, con las cuatro secciones separadas
  (Datos originales · Resoluciones históricas · Resultados de IA · Decisión humana); 303 con
  resolución (303 avisos «no validada por un técnico»), 52 sin resolución (mensaje explícito),
  0 resoluciones presentadas como confirmadas; 355 sin resumen (mensaje «no tiene resumen»), 355 con
  equipo «No disponible»; 35 con el historial truncado (aviso de 50 entradas); 355 con marcadores
  `ph_*` (se muestran literales con una nota); ningún «None»/«null» técnico añadido por la UI.
- Comprobación visual en el navegador integrado (login, listado y detalle) sin errores de renderizado.

## Procedencia de las resoluciones de Mendeley (hallazgo y limitación)

Consultas de solo lectura sobre la BD de desarrollo:

- 303 filas en `ticket_resolutions`, todas `provenance = imported` y
  `validation_status = not_validated_by_technician`.
- Las 303 versiones vigentes conservan `ticket_resolution_versions.source_validation_status =
  'synthetic_unreviewed'` y en `notes` la leyenda «SYNTHETIC: generated by … Not reviewed by a
  technician».

**La marca sintética existe en los datos, pero la API no la devuelve**: `ResolutionOut`
(`backend/src/incident_assistant/api/schemas/tickets.py`) y el contrato `api-rest.md` §4 solo exponen
`provenance`, `validation_status`, textos y confirmación; ni `source_validation_status` ni `notes`
llegan al frontend (el servicio ya los tiene en `ResolutionView`). Con el modelo/contrato actuales la UI
**no puede distinguir inequívocamente** una resolución sintética de una importada real, y no debe
inferirlo por pertenecer a Mendeley. Por tanto la UI muestra, para toda resolución `imported`:
«Importada · No validada por un técnico», un aviso de que no debe interpretarse como solución aplicada
ni confirmada y una nota de que la API no informa de si el texto fue redactado por una persona o generado
automáticamente. **No** afirma que sea sintética.

**Corrección mínima propuesta (no aplicada; requiere autorización, Principio X)**:

1. Añadir `source_validation_status: str | None` a `ResolutionSummary`
   (`backend/src/incident_assistant/tickets/views.py`), mapearlo en `TicketQueryService._summaries`
   desde `ResolutionView.source_validation_status` y exponerlo en `ResolutionOut`.
2. Documentarlo en `contracts/api-rest.md` §4 (campo opcional, nulo si no se conoce) y cubrirlo con una
   prueba de contrato/aceptación.
3. En la UI, mostrar «Sintética, generada por IA y sin revisar por un técnico» cuando valga
   `synthetic_unreviewed` (sin inferir nada del `source_system`). No requiere migración ni cambios en
   datos.

## Índice vectorial (comprobación de solo lectura; no se modificó ni reconstruyó)

- `index_documents`: 355 filas, todas `unit_type = description`, `status = indexed`,
  `embedding_model = openai:text-embedding-3-small@1536`, `chunker_version = v1`, 355 chunks en total.
- `index_chunks`: 355 chunks, todos `unit_type = description`, 355 tickets distintos; **0** chunks cuyo
  contenido no esté en la `description` del ticket; **0** chunks que contengan texto de resoluciones;
  no hay documentos `summary` (el `summary` está vacío en los 355 tickets) ni chunks de historial o
  diagnósticos.
- 0 tickets sin documento indexado. Anomalías: ninguna. Observaciones informativas: 1 ticket con
  `data_protection_applied`; la longitud de los chunks va de 10 a 1546 caracteres.
- La indexación es la realizada durante la ingesta de Mendeley; este checkpoint no generó embeddings
  ni resoluciones ni llamó a ningún proveedor de IA (`api` con `EMBEDDING_PROVIDER=none` y 0 eventos
  `llm_call`/`embedding_call` en 6 314 líneas de log). Con `none` esa comprobación de logs es
  necesariamente trivial; la garantía de que las consultas no invocan proveedores descansa en la
  aceptación automática US1 (T011: logs capturados solo durante las consultas, 0 eventos) y en la
  ejecución que hará el responsable con la configuración por defecto (escenario A).
- `analyses`, `agent_runs` y `tool_calls` no existen (se comprobó solo su ausencia en el catálogo con
  `to_regclass`; no se consultaron sus filas).

## Decisiones de implementación a validar

- `frontend/src/incident_ui/`: `config.py`, `models.py`, `api_client.py` (httpx; errores tipados; 401 ⇒
  cierre de sesión local), `state.py` (token y selección solo en `st.session_state`; sin
  `st.cache_*`), `formatting.py` (texto de ticket mostrado literal, sin Markdown activo), vistas
  `login.py`, `tickets.py`, `detail.py` y navegación en `app.py`. Ficheros no listados literalmente en
  T012 (`config.py`, `models.py`, `formatting.py`) son soporte interno del mismo alcance.
- El formato del usuario se valida en cliente con la misma expresión que el backend y se rechaza con un
  mensaje explícito; nunca se normaliza (ni minúsculas ni *trim*).
- El detalle muestra el historial tal como lo devuelve la API (más reciente primero, máximo 50).
- Las secciones «Resultados de IA» y «Decisión humana» están reservadas (sin acciones) y solo leen
  `latest_analysis`/`latest_decision`, que en el incremento 1 son siempre `null`.
