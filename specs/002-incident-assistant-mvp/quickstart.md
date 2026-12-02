# Quickstart — Validación de 002 Asistente de incidencias IT (MVP)

Guía de validación extremo a extremo en **Windows 11 + Docker Desktop (WSL2) + PowerShell**. Describe
*cómo comprobar* que la feature funciona; las interfaces están en [contracts/](./contracts/) y el
modelo en [data-model.md](./data-model.md). Parte del entorno de la feature 001
([001 quickstart](../001-ticket-import-indexing/quickstart.md)).

> `data/samples/` y `backend/evals/datasets/synthetic-v1/` son **sintéticos**. Con ellos se obtiene
> evidencia técnica; **no** acreditan RA-08 (datos reales autorizados). Solo deben enviarse a OpenAI
> datos de uso autorizado y tratados previamente (P-06: los nombres de personas no se anonimizan).

## 1. Prerrequisitos

- Los de 001 (Docker Desktop, Git, PowerShell).
- `OPENAI_API_KEY` con acceso a `text-embedding-3-small` y `gpt-6-luna` (modelo inicial de ambos
  agentes, D-01) para analizar; `gpt-6.1-terra` solo si se ejecuta la evaluación comparativa o el
  juez de fundamentación.
- Puertos libres en `127.0.0.1`: `8000` (API), `8501` (UI), `5432` (PostgreSQL).

## 2. Preparación

```powershell
Copy-Item .env.example .env   # si no existe; completa POSTGRES_PASSWORD, DATABASE_URL, OPENAI_API_KEY
docker compose build
docker compose up -d db
docker compose run --rm migrate                      # 0001 … 0005
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
docker compose up -d api ui
```

**Esperado**: migraciones en verde; importación con código 0; `created user id=1`;
`http://127.0.0.1:8000/health` → `{"status": "ok", …}`; `http://127.0.0.1:8501` muestra la pantalla
de identificación en español.

**Dataset operativo (opcional; T014, T032 y T060)**: para exploración y demostración se importa con la misma CLI de 001 un conjunto representativo ubicado en `data/operational/` (fuera de Git): ≈ 300–500 tickets en el incremento 1 y ≈ 1.000–3.000 (orientativo 2.000) en el incremento 2; son volúmenes orientativos, no criterios de aceptación. Es independiente de `data/samples/`, de los datos de las pruebas automatizadas y del dataset de evaluación `synthetic-v1`. Los datos corporativos deben estar autorizados y tratados previamente antes de enviarse a OpenAI (P-06); sin datos reales autorizados se usan datos sintéticos representativos, que no acreditan RA-08.

## 3. Escenarios de validación

Ejecutar en orden sobre una base recién migrada e importada.

### A. Identificación y consulta sin LLM ni proveedores de IA (US1 · FR-001–FR-007 · MVP-15)

1. Identificarse con credenciales erróneas ⇒ mensaje genérico; con las correctas ⇒ acceso y nombre
   visible en la barra lateral.
2. Filtrar por texto, estado, prioridad, categoría y equipo; paginar; seleccionar un ticket.
3. Ver datos originales, historial y resoluciones con su procedencia («importada»).

Antes de las consultas, anotar la marca de tiempo y los recuentos de las tablas existentes y repetirlos al terminar. La importación se ejecuta en otro contenedor, de modo que sus eventos `embedding_call` no se mezclan con los de la API (en las pruebas automáticas se importa con `EMBEDDING_PROVIDER=none`). `agent_runs` no existe hasta el incremento 2 (migración 0003) y no se consulta aquí:

```powershell
$mark = (Get-Date).ToUniversalTime().ToString("o")
$q = "SELECT (SELECT count(*) FROM tickets), (SELECT count(*) FROM ticket_journal_entries), (SELECT count(*) FROM ticket_resolutions), (SELECT count(*) FROM ticket_resolution_versions), (SELECT count(*) FROM index_documents), (SELECT count(*) FROM index_chunks);"
docker compose exec -T db psql -U incidents -d incidents -tA -c $q          # antes (usuario y BD por defecto)
# ... pasos 1–3 en la UI ...
docker compose exec -T db psql -U incidents -d incidents -tA -c $q          # después: idéntico
docker compose logs api --since $mark | Select-String "llm_call|embedding_call"   # sin coincidencias
```

```powershell
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8000/api/v1/tickets   # 401 sin token
```

**Esperado**: los datos coinciden con los importados; 0 llamadas a proveedores de IA durante las consultas
(recuentos de las tablas existentes idénticos antes y después, y ningún evento `llm_call` ni `embedding_call` en los logs de la API desde la marca de tiempo). Desde el incremento 2 se comprueba además que las consultas no crean filas en `analyses`, `agent_runs` ni `tool_calls` (T028, T032).

### B. Análisis: triage e investigación (US2, US3 · FR-008–FR-029 · RA-03, RA-04)

1. Seleccionar una incidencia abierta con antecedentes en el dataset y pulsar **Analizar incidencia**.
2. Revisar: resumen, categoría, prioridad y equipo propuestos con justificación e incertidumbres;
   antecedentes con similitud y extracto; resoluciones citadas con versión y procedencia; causas y
   pasos con citas; situación de evidencia.
3. Abrir **Traza de ejecución**.

**Esperado**: estado `completed` (o `partially_completed` con motivo); ≥ 1 invocación `executed` por
etapa; la traza muestra modelo solicitado, modelo devuelto y razonamiento por etapa; ninguna cita a
fuentes no entregadas; las resoluciones citadas muestran su versión concreta; el ticket original no
cambia; volver a pulsar mientras está en curso no crea otro análisis (409); la traza no contiene
textos de tickets ni prompts.

### C. Situaciones de evidencia insuficiente (US3-AS4, AS7 · FR-024)

- Analizar un ticket sin antecedentes recuperables ⇒ `no_results` y 0 pasos. Con
  `data/samples/` casi siempre habrá resultados (no hay umbral de similitud); este caso se verifica
  en el escenario aislado `empty_index` de la evaluación ([evaluation.md](./contracts/evaluation.md)).
- Parar el proveedor de embeddings por configuración (`EMBEDDING_PROVIDER=none`, reiniciar `api`) y
  analizar ⇒ `search_failed`, el triage se conserva si se completó (el LLM sigue operativo; no se usa `OPENAI_BASE_URL` de proceso, que también cortaría el LLM); restaurar después.

### D. Decisión de asignación (US4 · FR-030–FR-032 · AC-03)

Aprobar la propuesta de un análisis; modificar la de otro (equipo del catálogo + observación);
rechazar la de un tercero (observación). Intentar decidir de nuevo el primero.

**Esperado**: cada decisión muestra autor, instante, propuesta original y equipo final; el equipo
original del ticket no cambia; el segundo intento se rechaza con motivo explícito.

### E. Registro y reutilización de la resolución (US5 · FR-033–FR-037 · KB-01–KB-06)

1. En el ticket analizado en B, **Registrar resolución** (formulario vacío) con solución y pasos.
2. Corregirla con motivo; comprobar el historial de versiones.
3. Analizar otro ticket con descripción similar.

```powershell
docker compose run --rm api python scripts/kb_query.py index-stats
```

**Esperado**: procedencia «confirmada por técnico», autor y fecha; el registro no invoca el LLM pero
puede invocar el proveedor de embeddings (evento `embedding_call`); el ticket pasa a elegible e
indexa solo descripción y resumen (`index-stats` no muestra chunks de resoluciones); el nuevo
análisis cita el ticket y la **versión** de la resolución confirmada. Sin texto de IA en el
formulario ni en la resolución.

### F. Reimportación preserva datos humanos (US4-AS6, US5-AS8 · FR-032 · IMP-06)

```powershell
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
```

**Esperado**: decisiones, resoluciones confirmadas, versiones y análisis idénticos; el detalle del
análisis indica si el ticket (campos de origen o historial) cambió desde que se analizó.

### G. Usuario desactivado (Edge case · FR-001)

```powershell
docker compose run --rm api python scripts/manage_users.py deactivate --username demo.tecnico
```

**Esperado**: la siguiente acción en la UI devuelve a la pantalla de identificación.

### H. Recorrido de aceptación completo (SC-001, SC-014)

Pasos 1–9 de la spec en una única sesión y solo con la interfaz; registrar la duración de cada
análisis (línea base, no SLA). Se usa la copia estable del dataset operativo (`data/operational/`, fuera de Git) y los casos de demostración seleccionados en `evidence/final/demo-cases.md` (T060).

## 4. Pruebas automatizadas

```powershell
# Suite offline (unit + regresión + integración determinista con PostgreSQL real; sin proveedores)
docker compose --profile test run --rm --build test pytest -m "not provider"
docker compose --profile test run --rm --build test pytest -m "not provider"   # 2.ª ejecución: mismos resultados funcionales (SC-012a)

# En un checkpoint, cada suite con su directorio de informes (no se sobrescriben entre ejecuciones)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2/offline-1 -e PYTEST_ADDOPTS="--junitxml=/reports/inc2/offline-1/junit.xml" test pytest -m "not provider"
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2/frontend -e PYTEST_ADDOPTS="--junitxml=/reports/inc2/frontend/junit.xml" ui-test pytest

# Integración IA con proveedores reales (opt-in, consume API)
# · desarrollo: solo el fichero de la tarea (no es evidencia)
docker compose --profile test run --rm --build -e OPENAI_API_KEY test pytest tests/provider/<fichero>.py -m provider
# · checkpoint: una ejecución completa con sus informes separados
docker compose --profile test run --rm --build -e OPENAI_API_KEY -e REPORTS_DIR=/reports/inc2/provider -e PYTEST_ADDOPTS="--junitxml=/reports/inc2/provider/junit.xml" test pytest -m provider

# Calidad estática
docker compose --profile test run --rm --build test ruff check .
docker compose --profile test run --rm --build test mypy
```

**Esperado**: la suite offline no realiza llamadas de red ni puede consumir API real por accidente (sin `OPENAI_API_KEY`); `-m provider` acredita function calling,
RAG, situaciones de evidencia y guardrails con modelos reales (registrar modelo devuelto y fecha). Los informes de las suites `offline`, `provider` y `frontend` se conservan por separado en `evidence/<incN>/`; se comparan los **resultados funcionales** (mismos `nodeid` y resultados), no los informes literales; un requisito solo cuenta como cubierto con un test `passed` (`skipped` y `not_run` no acreditan) o con una referencia explícita a su evaluación o a su evidencia manual.

## 5. Evaluación académica y regresión de calidad

Comandos y formato en [contracts/evaluation.md](./contracts/evaluation.md). Ejecutar la línea base
con `gpt-6-luna`; si, y solo si, existe un cambio real justificado por los resultados de la línea base (no se introducen cambios artificiales), repetir con la misma configuración
(regresión de calidad; si aún no existe ese cambio, SC-012c queda pendiente y documentada); ejecutar la comparativa con `gpt-6.1-terra` (por agente), que es una comparación de configuración y no una regresión, para la selección
definitiva de modelos. Realizar la revisión humana de la muestra del juez. Copiar los informes
seleccionados a `specs/002-incident-assistant-mvp/evidence/`.

## 6. Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| `503 llm_not_configured` | `LLM_PROVIDER=none` o falta `OPENAI_API_KEY` en `api`. |
| Análisis `limit_reached` | Plazos/límites de [configuration.md](./contracts/configuration.md) demasiado bajos para la latencia observada. |
| `indexing.status = pending` al registrar | Proveedor de embeddings no disponible; ejecutar `scripts/sync_index.py --pending` (ver [cli-admin.md](./contracts/cli-admin.md)). |
| La UI pide identificarse tras recargar | Comportamiento esperado: el token vive solo en la sesión de Streamlit. |
