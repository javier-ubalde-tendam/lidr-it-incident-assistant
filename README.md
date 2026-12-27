# Asistente de incidencias IT (MVP)

Prototipo académico de un asistente para técnicos de soporte IT: analiza una incidencia, propone categoría, prioridad y equipo, busca casos históricos similares y sugiere pasos de diagnóstico **citando sus fuentes**. La decisión final siempre es del técnico (Human-in-the-Loop). El sistema **no escribe en ningún sistema externo** y no tiene chat.

**Autor:** Javier Ubalde (proyecto individual). Proyecto Final del máster LIDR AI Engineering, dominio de soporte técnico IT (triage de tickets).

**Vídeo de demostración (3 min):** [https://youtu.be/7fYRmwdgc3Y](https://youtu.be/7fYRmwdgc3Y): el sistema funcionando en local con Docker Compose (guion en [docs/guion-video.md](docs/guion-video.md)).

> **Estado de la documentación (feature 002).** Este README describe lo que existe en el código. No declara cumplido ningún requisito sin evidencia enlazada. Las tareas T001–T062 están marcadas en `tasks.md`; lo que sigue pendiente (SC-014, SC-012c y otros) y los requisitos cumplidos con salvedades (RA-08) figura en la sección [Estado y pendientes](#estado-y-pendientes).

## 1. Problema y dominio

Los técnicos de soporte reciben incidencias (tickets) con descripciones heterogéneas y deben decidir a qué equipo asignarlas y cómo diagnosticarlas, normalmente recordando casos anteriores. El asistente:

- consulta tickets e historial sin IA (listado, filtros, ficha);
- ejecuta un análisis con dos agentes (Triage e Investigador) apoyado en el historial de tickets resueltos;
- muestra el resultado con evidencias, situación de evidencia (suficiente o insuficiente) y trazas;
- registra la **decisión humana** (aprobar, modificar o rechazar la asignación propuesta);
- permite registrar la **resolución realmente aplicada**, que pasa a ser conocimiento reutilizable.

**Datos reales del dominio (RA-08, cumplido con salvedades):** el sistema trabaja sobre **355 tickets reales de help desk** del dataset *Help Desk Tickets* de Mendeley Data (CC BY 4.0), con procedencia, licencia y atribución documentadas, importados con la CLI de la feature 001 e indexados para el RAG. Detalle en la [sección 10](#10-datos-dataset-real-y-conjuntos-sintéticos) y evidencia en [evidence/ra-08/](specs/002-incident-assistant-mvp/evidence/ra-08/README.md).

Documentos de producto: [docs/product-vision.md](docs/product-vision.md), [docs/academic-requirements.md](docs/academic-requirements.md), [docs/manual-usuario.md](docs/manual-usuario.md).

## 2. Arquitectura y decisiones

Monorepo con tres piezas desplegadas con Docker Compose (`db`, `api`, `ui`) más un servicio `migrate` de un solo uso:

| Pieza | Tecnología | Notas |
|---|---|---|
| `frontend/` | Streamlit (sin chat) | Único acceso a datos: la API REST. Token solo en `session_state`. |
| `backend/` | Python + FastAPI | API bajo `/api/v1`; servicios deterministas invocados directamente; solo el análisis pasa por orquestador, agentes y tools. |
| Base de datos | PostgreSQL 18 + pgvector (misma instancia) | Datos relacionales y fragmentos vectoriales. |
| Proveedores de IA | OpenAI (embeddings y LLM mediante `LLMProvider` / `EmbeddingProvider`) | Un modelo por agente; sin *routing* ni *fallback*. |

**Flujo de análisis** (la única ruta que invoca al LLM):

```mermaid
flowchart TB
    TEC["Técnico IT"] --> UI["ui · Streamlit<br/>acciones fijas, sin chat"]
    UI -->|"REST /api/v1 + token de sesión"| API["api · FastAPI<br/>autenticación local y sesiones"]
    API -->|"consulta, filtros y ficha (sin IA)"| QRY["Consultas de tickets y catálogo"]
    API -->|"aprobar / modificar / rechazar asignación"| HITL["ApprovalService · HITL"]
    API -->|"Analizar ticket"| ORQ["AnalysisOrchestrator<br/>workflow determinista en Python"]

    subgraph S1["Etapa 1 · Triage"]
        direction TB
        C1["CAG: contexto acotado<br/>ticket protegido + catálogo"] --> A1["Agente Triage<br/>resumen, categoría, prioridad, equipo"] --> V1["Validación<br/>esquema y valores del catálogo"]
    end
    subgraph S2["Etapa 2 · Investigador"]
        direction TB
        C2["CAG: contexto acotado<br/>+ Triage validado"] --> A2["Agente Investigador<br/>antecedentes, causas y pasos"] --> V2["Validación<br/>citas y suficiencia de evidencia"]
    end

    ORQ --> C1
    V1 -->|"solo resultado validado"| C2
    A1 & A2 <-->|"function calling"| TOOLS["Tools autorizadas<br/>get_ticket · get_ticket_history · get_catalog<br/>search_similar_tickets · get_ticket_resolutions"]
    A1 & A2 <--> LLM["OpenAI LLM · gpt-6-luna"]
    TOOLS --> RET["RetrievalService<br/>búsqueda vectorial sobre descripción y resumen"]
    TOOLS --> SOL["Resoluciones por ID en SQL<br/>con procedencia y estado de validación"]
    RET <--> EMB["OpenAI embeddings · text-embedding-3-small"]

    DB[("PostgreSQL 18 + pgvector<br/>tickets · historial · resoluciones · índice<br/>análisis · fuentes · trazas · decisiones")]
    RET --> DB
    SOL --> DB
    QRY --> DB
    HITL --> DB
    V1 -->|"persistir resultado y traza"| DB
    V2 -->|"persistir resultado, fuentes y traza"| DB
```

**Flujo de datos y conocimiento** (ingesta, indexación y reutilización de resoluciones):

```mermaid
flowchart TB
    subgraph ORIG["Orígenes de datos"]
        direction LR
        MEN["Mendeley Help Desk Tickets<br/>datos reales · CC BY 4.0"]
        SYN["Conjuntos sintéticos<br/>operativo y fixtures"]
    end

    MEN --> PIPE["scripts/data_pipeline<br/>adaptador → lotes canónicos JSON<br/>+ resoluciones sintéticas opcionales"]
    PIPE --> CLI["CLI import_tickets<br/>--dry-run o importación real"]
    SYN --> CLI
    CLI --> ING["IngestionService<br/>validar · proteger datos · upsert idempotente"]
    ING --> DB[("PostgreSQL 18 + pgvector")]
    ING -->|"tickets elegibles"| EMBS["EmbeddingService<br/>chunking de descripción y resumen<br/>(las soluciones nunca se vectorizan)"]
    EMBS <--> OAI["OpenAI embeddings · text-embedding-3-small"]
    EMBS --> DB

    TEC["Técnico IT (UI)"] -->|"registrar o corregir la resolución aplicada"| RES["ResolutionService<br/>versión confirmada por técnico"]
    RES --> DB
    RES -->|"el ticket pasa a elegible: reindexar"| EMBS
    SYNC["CLI sync_index --pending"] -->|"reintentar indexaciones pendientes"| EMBS

    DB -.->|"antecedentes y resoluciones<br/>para análisis posteriores"| ANA["Flujo de análisis"]
    EVD["backend/evals/datasets<br/>synthetic-v2 versionado"] --> EVAL["Evaluaciones<br/>retrieval · asistente · juez · revisión humana · comparación"]
    EVAL -.->|"BD aisladas; mismo orquestador"| ANA
```

El técnico consulta tickets sin IA y lanza el análisis. El orquestador, escrito en Python y no delegado al modelo, ejecuta dos etapas con su propio contexto acotado (CAG) y su validación: el Investigador solo recibe el resultado del Triage si ha pasado la validación y, si el Triage falla, se ejecuta igualmente sin él. Los agentes acceden a los datos únicamente mediante tools de alcance limitado: la búsqueda vectorial cubre solo descripción y resumen, y las soluciones se leen después por ID en SQL con su procedencia. La resolución que registra el técnico se reindexa y queda disponible para los análisis siguientes.

Detalle de componentes, flujos y contratos en [docs/architecture.md](docs/architecture.md).

Decisiones principales (detalle en [docs/architecture.md](docs/architecture.md) y en [specs/002-incident-assistant-mvp/plan.md](specs/002-incident-assistant-mvp/plan.md)):

- Orquestador **determinista** (no es un tercer agente); function calling real con tools de alcance limitado; sin SQL libre ni ejecución de comandos.
- Solo la API de análisis invoca al LLM; el resto de rutas no.
- Autenticación local con usuarios gestionados por CLI y sesiones revocables; API y UI publicadas solo en `127.0.0.1`.
- El texto de solución **no se vectoriza**: se recupera por ID en SQL con su procedencia y estado de validación.

### CAG, RAG, agentes y evaluación

- **CAG** (*context-augmented generation*, en este proyecto): el contexto de cada ejecución se construye explícitamente por análisis (`ContextService`: ticket protegido, catálogo y resultados previos acotados por límites configurables). No hay memoria de chat.
- **RAG**: búsqueda vectorial (pgvector) **solo** sobre `description` y `summary` de tickets históricos elegibles; las resoluciones se leen después por ID. El índice del entorno de desarrollo contiene los 355 tickets reales de Mendeley (355 chunks con embeddings `text-embedding-3-small`) junto a los sintéticos del conjunto operativo.
- **Agentes**: *Triage* (resumen, categoría, prioridad y equipo propuestos, validados contra el catálogo) e *Investigador* (antecedentes, causas y pasos citados, situación de evidencia). Tools: `get_ticket`, `get_ticket_history`, `get_catalog`, `search_similar_tickets`, `get_ticket_resolutions`.
- **Evaluación** (US6): arnés en `backend/evals/` con evaluación de recuperación, evaluación del asistente, juez de fundamentación, revisión humana de una muestra y comparación entre ejecuciones. Ver [sección 9](#9-evaluaciones).

## 3. Requisitos previos

Windows 11 + Docker Desktop con Compose, Git y PowerShell. Para analizar con IA real, una `OPENAI_API_KEY` con acceso a los modelos configurados (coste de proveedor por su cuenta). Todos los comandos se lanzan desde la raíz del repositorio.

## 4. Arranque completo en Compose

```powershell
Copy-Item .env.example .env        # solo si no existe; completa POSTGRES_PASSWORD, DATABASE_URL y OPENAI_API_KEY
docker compose build
docker compose up -d db
docker compose run --rm migrate    # alembic upgrade head (migraciones 0001–0005)
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose up -d api ui
```

- API: `http://127.0.0.1:8000/health` y esquema en `/openapi.json`; UI: `http://127.0.0.1:8501`. Los puertos se cambian con `API_HOST_PORT`, `UI_HOST_PORT` y `POSTGRES_HOST_PORT`.
- `.env` **no se versiona** y no debe copiarse a ninguna conversación. Las variables disponibles (solo nombres) están en [.env.example](.env.example): base de datos (`POSTGRES_*`, `DATABASE_URL`), embeddings (`EMBEDDING_*`, `OPENAI_API_KEY`), importación (`IMPORT_*`), búsqueda (`SEARCH_*`), autenticación (`AUTH_*`), análisis (`LLM_PROVIDER`, `TRIAGE_*`, `INVESTIGATOR_*`, `CONTEXT_MAX_CHARS`, `TOOL_*`, `ANALYSIS_*`…), evaluación (`EVAL_JUDGE_MODEL`) y UI (`API_BASE_URL`, `UI_*`). Referencia: [specs/002-incident-assistant-mvp/contracts/configuration.md](specs/002-incident-assistant-mvp/contracts/configuration.md).
- Con `LLM_PROVIDER=none` o sin `OPENAI_API_KEY` en `api`, el análisis responde `503 llm_not_configured`; el resto de la aplicación funciona.
- Varios entornos aislados (proyectos Compose `-p`) y reglas para no perder datos: [docs/entornos-docker.md](docs/entornos-docker.md). **Nunca** ejecutes `docker compose down -v` sin `-p` sobre el entorno de desarrollo: borra su volumen.

## 5. Provisión de usuarios

No hay registro público: los usuarios se crean con la CLI administrativa (contraseña ≥ 12 caracteres, nunca como argumento):

```powershell
docker compose run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
```

Otros subcomandos: `list`, `set-password`, `deactivate`, `activate` (contrato en [contracts/cli-admin.md](specs/002-incident-assistant-mvp/contracts/cli-admin.md)). Alternativa no interactiva: `--password-stdin` con `-T`.

## 6. Recorrido de aceptación

1. Identificarse en la UI con el usuario creado.
2. Listar y filtrar tickets; abrir la ficha (sin IA).
3. Pulsar **Analizar**: triage, antecedentes, causas y pasos con citas, situación de evidencia y traza.
4. **Aprobar, modificar o rechazar** la asignación propuesta (el original del ticket no cambia).
5. Registrar la **resolución** aplicada y comprobar que el ticket pasa a ser antecedente reutilizable.

Escenarios detallados A–H y pasos de la spec: [specs/002-incident-assistant-mvp/quickstart.md](specs/002-incident-assistant-mvp/quickstart.md). **Estado:** el recorrido A–H y 1–9 se ejecutó en una única sesión sobre un entorno aislado (T060; SC-001 acreditado con salvedades, ver [t060-guion.md](specs/002-incident-assistant-mvp/evidence/final/t060-guion.md)). La prueba de SC-014 (una persona que solo dispone de este README) **no se realizó**; este README no acredita ese criterio.

## 7. CLIs

Se ejecutan en el contenedor `api` (no son tools de agente ni endpoints):

| CLI | Uso | Fuente |
|---|---|---|
| `scripts/import_tickets.py` | Importación idempotente CSV/JSON (`--file`, `--history-file`, `--resolutions-file`, `--format`, `--source-system`, `--dry-run`, `--no-index`, `--output json`, `--report-file`) | [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md) |
| `scripts/manage_users.py` | Provisión de usuarios | [contracts/cli-admin.md](specs/002-incident-assistant-mvp/contracts/cli-admin.md) |
| `scripts/sync_index.py` | `--pending [--limit N]`: recupera indexaciones pendientes | ídem |
| `scripts/kb_query.py` | Consulta de la KB: `index-stats`, `search`, `resolutions` | `backend/src/incident_assistant/cli/kb_query.py` |

Ejemplo: `docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json --dry-run`.

## 8. Pruebas por niveles

Marcadores de `pytest` (`backend/pyproject.toml`): `unit`, `integration`, `acceptance`, `regression` y `provider` (este último hace llamadas reales de pago y es opt-in). Todo se ejecuta con Compose (perfil `test`):

```powershell
docker compose --profile test run --rm --build test pytest -m "not provider"   # offline: unit + integración (PostgreSQL real) + aceptación + regresión
docker compose --profile test run --rm --build ui-test pytest                  # frontend
docker compose --profile test run --rm --build test ruff check .
docker compose --profile test run --rm --build test mypy
```

Nivel de proveedores reales (**cuesta dinero; requiere autorización explícita**): `... run --rm --build -e OPENAI_API_KEY test pytest tests/provider/<fichero>.py -m provider`. Las pruebas offline no hacen llamadas de red. Los informes JUnit de cada suite se conservan por separado en `reports/` y `specs/002-incident-assistant-mvp/evidence/`.

Evidencia existente de las guardas de alcance (T057, sin llamadas a OpenAI): [specs/002-incident-assistant-mvp/evidence/final/t057/README.md](specs/002-incident-assistant-mvp/evidence/final/t057/README.md). Allí consta que la suite completa de backend terminó con 2159 passed y **1 fallo preexistente** (`test_unchanged_indexable_text_needs_no_provider_call`, también presente en HEAD sin los cambios de T057). La suite completa final repetida y comparada (T059) consta en [evidence/final/README.md](specs/002-incident-assistant-mvp/evidence/final/README.md): offline ×2 con 2245 passed y resultados funcionales idénticos, y frontend con 159 passed; el fallo preexistente citado no apareció en esas ejecuciones.

## 9. Evaluaciones

Dataset versionado y sintético `backend/evals/datasets/synthetic-v2/` (ver su [DATASET.md](backend/evals/datasets/synthetic-v2/DATASET.md); antes, `synthetic-v1`). Comandos y formato: [contracts/evaluation.md](specs/002-incident-assistant-mvp/contracts/evaluation.md).

```powershell
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.retrieval.run --dataset evals/datasets/synthetic-v2 --out /reports/evals
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.assistant.run --dataset evals/datasets/synthetic-v2 --out /reports/evals --authorize-provider-run
docker compose --profile test run --rm test python -m evals.assistant.compare --baseline <baseline.json> --run <run.json> --out /reports/evals
```

Las ejecuciones con proveedor consumen API y deben autorizarse expresamente. Los resultados se publican como numerador/denominador, **sin umbrales ni aprobado/suspenso**. Evidencias existentes:

| Qué | Dónde |
|---|---|
| Línea base v1 y revisión humana | [evidence/evals/README.md](specs/002-incident-assistant-mvp/evidence/evals/README.md) |
| Línea base v2, juez, revisión humana y acuerdo | [evidence/evals-v2/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/README.md); informes en `reports/evals/` |
| Comparativa de modelos luna / terra (T056) | [evidence/evals-v2/t056/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/t056/README.md) y [model-selection.md](specs/002-incident-assistant-mvp/evidence/evals-v2/model-selection.md) (selección registrada: `gpt-6-luna` en Triage e Investigador) |
| Ejecución T055 con juez con procedencia | [evidence/evals-v2/t055/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/t055/README.md) |

**Estado real de T055 / SC-012c.** T055 figura como hecha en `tasks.md`, pero su propia evidencia advierte que: (a) el único cambio evaluado es el del **juez**, no el de los agentes; (b) fundamentación 78/84 (0,93) frente a 59/92 (0,64) mide el efecto del juez, no una mejora del sistema; (c) es una ejecución, un revisor y dataset sintético; (d) la revisión humana de la nueva muestra del juez estaba sin anotar en el momento de la evidencia, y la aceptación del responsable para SC-012c queda a su criterio. **Este README no declara SC-012c cumplido**; su consumo final corresponde a T061.

## 10. Datos: dataset real y conjuntos sintéticos

| Conjunto | Ubicación | Uso | Volumen orientativo |
|---|---|---|---|
| **Real (Mendeley)** | `data/raw/mendeley/` y `data/canonical/mendeley/` (fuera de Git); importado en el entorno de desarrollo | Datos reales del dominio para el RAG y la demostración (RA-08) | 355 tickets reales cerrados (ver abajo). |
| **Operativo** | `data/operational/` (fuera de Git) | Exploración y demostración con la aplicación completa | ≈ 300–500 tickets (incremento 1); ≈ 1.000–3.000, orientativo 2.000 (incremento 2). Existe `synthetic-ops-v1.json` (2.000 sintéticos). |
| **De pruebas** | `data/samples/` y fixtures de `backend/tests/` | Pruebas automatizadas y ejemplos de importación | Pequeño (p. ej. fixture `fixture-i2d2`: 30 tickets). |
| **De evaluación** | `backend/evals/datasets/synthetic-v2/` | Evaluaciones de recuperación y del asistente | Corpus de 40 tickets históricos, 31 consultas base + 12 casos de ciclo KB, versionado y revisado por humano. |

Los volúmenes son **orientativos, no criterios de aceptación**. Los conjuntos son independientes y no se mezclan salvo decisión explícita. Por decisión del responsable, el **entorno de desarrollo** combina desde el 2026-12-20 el dataset real (355), el operativo sintético (2.000) y la fixture `fixture-i2d2` (30); los tickets reales se distinguen por `source_system = mendeley-helpdesk`. El conjunto de evaluación nunca se importa en él (ver [docs/entornos-docker.md](docs/entornos-docker.md)). **Tratamiento previo exigido a datos corporativos:** solo se usan datos reales **autorizados** y **tratados previamente** (reducción/anonimización de datos personales y secretos) antes de enviar texto a OpenAI. El sistema aplica además protección automática reutilizada de la feature 001, con limitaciones conocidas (ver abajo).

### Dataset real del dominio: Mendeley *Help Desk Tickets* (atribución CC BY 4.0)

El entorno de desarrollo contiene, junto a los conjuntos sintéticos, **355 tickets reales** (`source_system = mendeley-helpdesk`) procedentes de:

> Mohammad Abdellatif (contribuidor). *Help Desk Tickets*, versión 3. Mendeley Data, 2026. DOI [10.17632/btm76zndnt.3](https://doi.org/10.17632/btm76zndnt.3). Licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Disponible en <https://data.mendeley.com/datasets/btm76zndnt/3>.

**Cambios realizados sobre el original** (exigido por CC BY 4.0): se usan solo `issues.csv`, `sample_utterances.csv` e `issues_change_history.csv`; se seleccionan los 355 tickets cuyo primer comentario público es del *reporter* (descartados los que no tienen conversación y 5 cuyo primer comentario es del *assignee*); se transforman al formato canónico de la feature 001 (descripción = primer comentario público, historial = comentarios públicos posteriores y cambios de estado/asignación; los comentarios privados no se importan); y se añaden **303 resoluciones sintéticas** generadas con `gpt-4o-mini` a partir de los comentarios públicos, marcadas `synthetic_unreviewed` y que no forman parte del dataset original. El texto ya venía enmascarado por su autor. Reglas, recuentos y pasos ejecutados: [docs/ingestion-pipeline.md §6.1](docs/ingestion-pipeline.md). Los ficheros originales y transformados están fuera de Git (`data/raw/mendeley/`, `data/canonical/mendeley/`).

Con este dataset se acredita RA-08 **con salvedades** (T062): evidencia de procedencia, ingesta, indexación y análisis con proveedores reales en [evidence/ra-08/](specs/002-incident-assistant-mvp/evidence/ra-08/README.md).

## 11. Limitaciones

- **P-06 — nombres de personas no anonimizados.** La protección de datos detecta categorías concretas, no es universal y **no anonimiza nombres de personas**; cualquier dato real debe estar autorizado y tratado antes de enviarse a OpenAI.
- **Resoluciones sin `external_id` (riesgo R5 de 001).** Si un lote trae resoluciones sin `external_id`, su identidad se basa en el orden de aparición dentro del ticket: reordenarlas en el origen crea versiones espurias en la reimportación. Se recomienda incluir `external_id` en cada resolución.
- **`store=false` no es Zero Data Retention (ZDR).** Se solicita al proveedor que no almacene las respuestas, pero eso no equivale a un acuerdo ZDR ni garantiza ausencia de retención (research R-03 y R-11; D-13).
- **Seguridad local (R-13, riesgo R8).** Autenticación local sin limitación de intentos, MFA ni TLS; solo `127.0.0.1`; contraseñas con scrypt (≥ 12 caracteres) y sesiones revocables. **No apto para implantación empresarial.**
- **RA-08 cumplido con salvedades.** Los datos reales son los 355 tickets de Mendeley (T062). Salvedades: sus resoluciones son sintéticas sin revisar, por lo que el asistente no propone pasos para esos tickets mientras no haya resoluciones confirmadas por un técnico; el dataset aporta pocos tickets con texto (cerrados, en inglés y enmascarados) y comparte catálogo con los sintéticos; las evaluaciones usan datos sintéticos y no son una línea base con datos reales (FR-047). Detalle en [evidence/ra-08/](specs/002-incident-assistant-mvp/evidence/ra-08/README.md).
- **Latencia como línea base, no SLA.** Las duraciones medidas (p. ej. p50 de análisis de 9 134 ms en la ejecución T055) son observaciones de una ejecución sintética; no son un objetivo de rendimiento.
- Resultados de evaluación: una ejecución por configuración, dataset sintético, revisión humana de una muestra; la fundamentación depende del juez (acuerdo humano-juez 70 %, κ 0,22 en T054).
- El MVP no tiene chat, no escribe en ServiceNow ni expone importación por API.

## 12. Próximos pasos

Propuestas para resolver las limitaciones actuales, de mayor a menor impacto:

1. **Evaluación con datos reales.** Construir un conjunto etiquetado con tickets reales y resoluciones validadas por técnicos (o resoluciones confirmadas registradas con el propio asistente), y repetir sobre él la línea base y una regresión de calidad con un cambio real de los agentes (SC-012c).
2. **Resoluciones reales para el dataset Mendeley.** Hoy son sintéticas sin revisar y el asistente, correctamente, no propone pasos con ellas. Registrar resoluciones confirmadas por técnicos permite ejercitar el ciclo de conocimiento completo con datos reales.
3. **Catálogo separado por origen.** Evitar que el Triage proponga a tickets reales categorías o equipos del catálogo sintético, filtrando el catálogo por `source_system` o manteniendo entornos separados.
4. **Calidad de la recuperación.** Deduplicar antecedentes casi idénticos y ajustar `top_k` (observaciones #6 y #7 del recorrido), con la evaluación de retrieval como referencia.
5. **CI/CD.** Pipeline que ejecute `ruff`, `mypy` y las suites offline en cada cambio, y publique los informes JUnit y de trazabilidad.
6. **Seguridad para un piloto.** TLS, limitación de intentos, MFA o SSO corporativo, anonimización de nombres de personas (P-06) y acuerdo de retención con el proveedor (hoy `store=false`, que no es ZDR).
7. **Integración con ServiceNow** (fase posterior de la visión de producto): conector de sincronización que proyecte tickets autorizados en PostgreSQL, sin escrituras automáticas en ServiceNow.
8. **Operación de la ingesta.** Completar la trazabilidad de ejecuciones de la feature 001 que quedó fuera de alcance: bloqueo de ejecuciones concurrentes, estado de interrupción y consulta de jobs.
9. **Validación externa del README** (SC-014 y SC-012 de 001) con una persona que no haya participado en el proyecto.

## Estado y pendientes

| Elemento | Estado |
|---|---|
| T001–T061 | Marcadas como completadas en `tasks.md`; evidencias en `specs/002-incident-assistant-mvp/evidence/` (índice: [evidence/README.md](specs/002-incident-assistant-mvp/evidence/README.md)) |
| T045 (ciclo KB con proveedores reales) | Hecha: 5 tests passed en la suite `-m provider` de T059 |
| T059 suite completa y evidencias técnicas | Hecha: [evidence/final/README.md](specs/002-incident-assistant-mvp/evidence/final/README.md) y [coverage.md](specs/002-incident-assistant-mvp/evidence/final/coverage.md) (96 de 102 acreditados) |
| T060 recorrido de aceptación (SC-001, SC-014) | Hecha con salvedades: SC-001 acreditado con salvedades (paso 9 solo con prueba dirigida, sin capturas); **SC-014 no realizada** |
| T061 matriz académica | Hecha: [docs/academic-requirements.md §6.1](docs/academic-requirements.md) |
| RA-05 (evals con regresión) | Hecho con salvedades: dataset, métricas y ejecución reproducible (T053–T056) y caso de regresión fijado T027 (golden del análisis, en verde en T059); evaluaciones sintéticas |
| SC-012c / T055 | **Pendiente**: no declarado cumplido (ver sección 9); no afecta al caso de regresión de RA-05 (T027) |
| SC-014 | **No acreditado** |
| RA-08 (datos reales autorizados) | Hecho con salvedades (T062): [evidence/ra-08/](specs/002-incident-assistant-mvp/evidence/ra-08/README.md) |
| Feature 001 | Cerrada documentando (D-C1): T134–T139, T141 y T143 por equivalencia con 002; US6 restante, T133, T140 y T142 fuera de alcance |
| Vídeo de 2–3 min (RA-06) | Hecho: [vídeo de demostración](https://youtu.be/7fYRmwdgc3Y) (3:00), grabado con el guion [docs/guion-video.md](docs/guion-video.md) |

La feature **no se declara completamente cerrada** mientras SC-012c y SC-014 sigan pendientes; RA-08 está acreditado con salvedades. Observaciones abiertas del recorrido: contadores de los filtros Estado y Análisis (#1), recuperación con duplicados sintéticos y `top_k` 5 (#6) y análisis con 0 pasos y 0 causas (#7).

Estructura de la spec: [spec](specs/002-incident-assistant-mvp/spec.md) · [plan](specs/002-incident-assistant-mvp/plan.md) · [tasks](specs/002-incident-assistant-mvp/tasks.md) · [contratos](specs/002-incident-assistant-mvp/contracts/).
