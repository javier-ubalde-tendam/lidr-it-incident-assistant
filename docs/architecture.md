# Arquitectura de referencia — Asistente de incidencias IT (MVP)

> **Estado:** propuesta de alto nivel aprobada como punto de partida para GitHub Spec Kit. Las secciones 1 y 3–9 conservan el planteamiento original (orientativo); la sección 2 se actualizó el 2026-12-20 con los diagramas del estado implementado; el estado **realmente implementado** por la feature 002 está recogido en la [sección 10](#10-estado-implementado-feature-002), contrastado con el código y las migraciones.  
> **Referencias:** `product-vision.md` (qué se construye) y `academic-requirements.md` (qué debe demostrarse).  
> **Objetivo de diseño:** satisfacer la entrega del máster sin bloquear una evolución posterior hacia ServiceNow empresarial.

## 1. Decisiones arquitectónicas

| Área | Decisión inicial | Motivación |
|---|---|---|
| UI | **Streamlit**, sin chat | Funcionalidad demostrable mediante acciones fijas, poco overhead de frontend. |
| API | **Python + FastAPI** | Requisito académico de servicio IA y separación de responsabilidades. |
| Orquestación | **Workflow determinista** | Coordina etapas, límites de ejecución y decisiones, sin un tercer agente LLM innecesario. |
| Agentes | **Triage** e **Investigador** | Separar clasificación/asignación de búsqueda/soporte guiado. |
| Function calling | Tools de alcance limitado que delegan en servicios | LLM decide qué herramientas consultar, pero no ejecuta SQL ni comandos arbitrarios. |
| Persistencia | **PostgreSQL + extensión pgvector**, misma instancia | Datos estructurados, fragmentos vectorizados y búsquedas con filtros. |
| RAG | **Solo** descripción y resumen de incidentes históricos | Buscar problemas similares; recuperar resoluciones por ID en SQL. |
| Base de conocimiento de resoluciones | **Resolución técnica confirmada por humano** y **resolución histórica importada**, asociadas al ticket en PostgreSQL relacional con procedencia y estado de validación diferenciados | Reutilizar conocimiento real sin vectorizar el texto de la solución ni publicarlo desde una propuesta de IA. |
| CAG | Construcción del contexto **por ejecución** | Ticket, historial, restricciones y resultados; no memoria de chat ni conversación libre. |
| LLM | `LLMProvider` / `EmbeddingProvider` abstractos | Desacoplar proveedor y configuración; uno por modalidad basta en MVP. |
| Ejecución | **Docker Compose** | Reproducción local y vídeo demostrativo. |
| Datos fuente | CSV/JSON inicialmente; ServiceNow después | No bloquear MVP por accesos corporativos. |
| Herramienta de carga | **Script CLI reutilizable** para carga inicial y lotes nuevos, ejecutable en Docker Compose | Evitar depender de UI o llamadas REST manuales; permitir cargas idempotentes, validación y reindexación selectiva. |
| Escrituras externas | No permitidas | El sistema recomienda; el humano decide; el MVP solo registra decisión local. |
| Autenticación | **Local y sencilla**, con usuarios de demostración gestionados y validados por FastAPI; sin SSO corporativo | Identificar al autor de decisiones HITL y resoluciones sin bloquear el MVP por integraciones corporativas. |
| Acceso API → servicios | FastAPI invoca **directamente** servicios deterministas; solo los flujos con IA pasan por orquestador, agentes y tools | Evitar latencia y coste de LLM en operaciones que no lo necesitan. |

## 2. Diagrama de componentes y flujos

> **Actualizado el 2026-12-20** con el estado implementado (features 001 y 002). El diagrama original, previo al flujo SDD, se conserva en el [Anexo A](#anexo-a-diagrama-original-previo-a-sdd).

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

**Nota:** `pgvector` no es un servidor separado: es una extensión del **mismo PostgreSQL**. Los conectores al proveedor LLM y al modelo de embeddings pueden utilizar el mismo proveedor real o proveedores distintos, según se configure.

## 3. Flujos funcionales del MVP

### Flujo A — Consulta sin IA

1. El técnico selecciona un ticket en Streamlit.
2. FastAPI consulta `TicketService`.
3. El servicio recupera el registro e historial autorizados desde PostgreSQL.
4. Streamlit muestra los datos, sin pasar por agentes ni generar llamadas al LLM.

### Flujo B — Análisis y propuesta mediante IA

1. El técnico selecciona **Analizar incidencia**.
2. FastAPI valida parámetros y el usuario autenticado; el orquestador obtiene el ticket y construye el contexto CAG.
3. El agente de **Triage** genera resumen, categoría, prioridad orientativa y equipo propuesto mediante function calling real a herramientas autorizadas. Su resumen se guarda como **resultado del análisis** (`analyses`) y no sustituye ni indexa el `summary` del ticket.
4. El agente **Investigador** utiliza function calling real para buscar tickets históricos similares con pgvector y recuperar por ID sus diagnósticos/soluciones desde tablas relacionales, con su procedencia y estado de validación.
5. El LLM propone hipótesis y pasos de investigación **sin ejecutar comandos**, junto con enlaces/referencias a tickets fuente.
6. `ValidationService` valida esquema, citas, límites y tratamiento de información insuficiente.
7. Streamlit muestra el resultado; el humano **aprueba, modifica o rechaza** la asignación propuesta. Categoría y prioridad se muestran como sugerencias informativas, sin modificación automática.
8. FastAPI persiste la decisión, el usuario autenticado y la auditoría en PostgreSQL. **No actualiza ServiceNow**.

El MVP no tiene chat, preguntas libres ni memoria de conversación. **CAG** significa aquí construir y controlar explícitamente el contexto utilizado en cada ejecución.

### Flujo C — Ingesta e indexación

0. Se ejecuta un **script CLI reutilizable** (nombre propuesto: `scripts/import_tickets.py`) desde Docker Compose sobre un archivo CSV/JSON, tanto para la carga inicial como para nuevas cargas manuales. Ofrece validación previa (`--dry-run`) y un reporte de ejecución.
1. Se reciben ficheros CSV/JSON de incidencias **autorizadas**; se conservan identificadores de origen estables para evitar duplicaciones.
2. Se valida el esquema, se normalizan campos y se reducen/anonimizan datos personales o secretos **antes de enviar texto a proveedores externos**.
3. El `IngestionService` realiza **upsert por clave de origen**: inserta tickets nuevos, actualiza datos autorizados de los existentes y no duplica tickets ni embeddings en reimportaciones. No sobrescribe resoluciones humanas locales confirmadas ni decisiones HITL. Se guardan registros y soluciones originales autorizadas en las tablas relacionales como **resoluciones importadas**, conservando su procedencia y estado de validación sin atribuirles falsamente confirmación humana. El `summary` del ticket proviene del dataset; un resumen derivado por LLM solo puede indexarse si existe una **política explícita de validación** aprobada, conservando su origen.
4. Se prepara el texto indexable en **unidades lógicas**: `description` y `summary`. Si un campo es largo se divide en fragmentos coherentes; no se fragmenta arbitrariamente una descripción corta solo por aparentar chunking.
5. `EmbeddingService` calcula embeddings **solo** de esas unidades y los almacena vinculados al `ticket_id`, **solo cuando el ticket sea elegible como antecedente histórico**. Un ticket abierto añadido al sistema puede almacenarse sin entrar aún en el índice de casos históricos; la condición de elegibilidad se definirá en `spec.md`.
6. El índice RAG queda disponible para búsquedas. Los embeddings se generan o actualizan **solo si faltan o cambia** descripción/resumen; cambios únicamente de prioridad/estado no los requieren.
7. La CLI devuelve contadores de **creados, actualizados, sin cambios, indexados y fallidos**, y conserva errores por registro en `ingestion_jobs` o registro equivalente. Los registros inválidos no deben corromper otros tickets.

**Prohibido en MVP:** embeddings de solución, diagnóstico, notas, manuales y artículos de conocimiento. Esos textos pueden estar en PostgreSQL para recuperarlos **mediante ID**, pero no entran en la búsqueda vectorial.

**Contrato operativo esperado para la CLI (propuesto; nombre y flags definitivos en `plan.md`):**

```bash
# El fichero debe estar disponible en el contenedor (por ejemplo, con un volumen /data).
docker compose run --rm api python scripts/import_tickets.py --file /data/tickets.csv --dry-run
docker compose run --rm api python scripts/import_tickets.py --file /data/tickets.csv
# Más adelante, se usa exactamente el mismo comando para otro lote JSON:
docker compose run --rm api python scripts/import_tickets.py --file /data/new-tickets.json
```

La importación **no es una tool de agente**. Es una operación administrativa separada del análisis de incidencias; la alternativa HTTP puede existir, pero el script CLI será el mecanismo exigido en el MVP. El origen/ID externo y el alcance de las actualizaciones se definen en el contrato de datos. Se probará importar el mismo lote dos veces y un lote posterior con tickets nuevos y existentes.

### Flujo D — Registro de resolución técnica y reutilización como KB (MVP)

1. Tras resolver realmente un problema, el **técnico humano** pulsa **Registrar resolución** en Streamlit sobre un ticket identificado. Es una acción normal de la interfaz, **no** una tool autónoma de agente.
2. Registra como mínimo la solución efectivamente aplicada; puede añadir diagnóstico/causa raíz, pasos realizados y evidencias o referencias. Deben conservarse `ticket_id`, autor y fecha de confirmación.
3. FastAPI valida la petición y el usuario autenticado. `ResolutionService` registra una **resolución confirmada por humano** en `ticket_resolutions`, con el usuario autenticado como autor, mantiene trazabilidad y evita convertir recomendaciones o borradores de IA en conocimiento confirmado. Las correcciones posteriores deben ser auditables.
4. El ticket pasa a formar parte de los casos **resueltos y reutilizables**. `ResolutionService` notifica su elegibilidad y `IngestionService` coordina la indexación selectiva: si faltan embeddings de su descripción/resumen, se generan; si el índice existe y el texto indexable no cambió, guardar una solución **no** recalcula embeddings.
5. En análisis futuros, `RetrievalService` busca casos por similitud en descripción/resumen y filtra casos históricos elegibles. La tool `get_ticket_resolution(ticket_id)` recupera mediante consulta relacional las resoluciones confirmadas por técnicos y las resoluciones históricas importadas, cada una con su procedencia y estado de validación; nunca borradores de IA.
6. El Agente Investigador utiliza esas resoluciones como **evidencia histórica**, citando el ticket y la procedencia; no presenta una resolución importada como confirmada, no declara que una solución sugerida se haya ejecutado ni actualiza ServiceNow.

**Aclaración de alcance:** la base de conocimiento del MVP es el historial de tickets resueltos y sus resoluciones relacionales (confirmadas por técnicos o importadas); no existe una segunda colección vectorial de soluciones ni un gestor independiente de artículos de conocimiento. El registro local no equivale al estado oficial de ServiceNow cuando exista integración real: habrá que definir reconciliación y autoridad sobre esos datos.

## 4. Responsabilidades: agentes, tools y services

### Agentes

| Agente | Objetivo | Salida esperada |
|---|---|---|
| **Triage** | Entender el incidente y proponer clasificación, prioridad y equipo adecuado | Resumen, categoría, prioridad propuesta, equipo, justificación, evidencia e incertidumbres |
| **Investigador** | Encontrar precedentes y ofrecer soporte de diagnóstico | Tickets similares, causas/soluciones históricas, pasos recomendados y fuentes trazables |

El **orquestador no es necesariamente otro agente de IA**: ejecuta el workflow predecible, transporta contexto y resultados y establece criterios de finalización.

### Herramientas autorizadas (function calling)

| Tool orientativa | Consumidor | Función y origen de datos |
|---|---|---|
| `get_ticket(ticket_id)` | Ambos | Ticket actual o histórico mediante servicio relacional. |
| `get_ticket_history(ticket_id)` | Ambos | Notas e historial relevantes con controles de permisos. |
| `get_catalog()` | Triage | Categorías, prioridades y equipos válidos **derivados automáticamente** de los valores distintos presentes en `tickets` (sin descripciones de responsabilidades ni gestión manual en el MVP). |
| `search_similar_tickets(query, top_k, filters)` | Ambos | Retrieval de `description` y `summary` mediante pgvector; devuelve IDs y evidencias de coincidencia. |
| `get_ticket_resolution(ticket_id)` | Investigador | **Consulta SQL por ID**: resolución confirmada por técnico y/o resolución histórica importada, cada una con procedencia (`technician_confirmed` / `imported`), estado de validación, diagnóstico y responsable si están disponibles; no incluye borradores de IA. |

**No exponer al agente:** SQL arbitrario, ejecución de scripts, escritura de tickets, acceso directo a la API de ServiceNow ni herramientas inexistentes como búsqueda vectorial de diagnósticos.

### Servicios internos sugeridos

| Servicio | Responsabilidad |
|---|---|
| `TicketService` | Consultas relacionales de tickets, notas, resoluciones y del catálogo derivado de categorías, prioridades y equipos. |
| `ResolutionService` | Registro validado y auditable de resoluciones efectivamente aplicadas por técnicos humanos; consulta de resoluciones con su procedencia; notificación de elegibilidad como conocimiento histórico. |
| `IngestionService` | Importación desde CLI, validación, normalización, **upsert idempotente**, seguimiento de trabajos y **coordinación de la indexación selectiva**, también cuando un ticket pasa a ser elegible tras registrar su resolución. |
| `EmbeddingService` | Segmentación lógica, generación y actualización de embeddings. |
| `RetrievalService` | Búsqueda semántica con filtros y exclusión del ticket actual. |
| `ContextService` | Ensamblaje acotado del contexto CAG, sin gestión de chat. |
| `AgentOrchestrator` | Secuencia de agentes, herramientas y estados de ejecución. |
| `ValidationService` | Validar salidas estructuradas, fuentes, permisos y condiciones de error. |
| `ApprovalService` | Decisiones humanas y su persistencia. |
| `AuditService` | Logs y trazas de ejecuciones, tools, errores, latencias y costes. |
| `AuthService` | Autenticación local de usuarios de demostración e identidad del autor de decisiones y resoluciones. |

Estos nombres **orientan el plan**: Spec Kit/Copilot puede proponer agrupar o dividir clases manteniendo las responsabilidades, justificándolo antes de modificar la arquitectura.

## 5. Modelo de datos conceptual

Todos los datos residen en un PostgreSQL lógico, con tablas relacionales y una extensión pgvector.

| Entidad lógica | Contenido principal | Vectorizada |
|---|---|---|
| `tickets` | ID interno, ID/number de origen, short description, description, summary, categoría, estado, prioridad, equipo, fechas | No como fila entera |
| `ticket_journals` | Comentarios y notas históricas | **No** |
| `ticket_resolutions` | `ticket_id`, texto de solución, diagnóstico/pasos opcionales, procedencia (`technician_confirmed` / `imported`), estado de validación, autor (`resolved_by`) y fecha de confirmación cuando es humana, y auditoría/versionado de correcciones | **No** |
| `documents` | Referencia a ticket, procedencia, versión y clase de unidad indexable | No |
| `chunks` | Texto de tipo `description` o `summary`, embedding, `ticket_id`, metadatos/ACL | **Sí, solamente estos dos tipos** |
| `analyses` | Propuestas (incluido el resumen generado por Triage), fuentes, estado y resultado de agentes | No |
| `approval_decisions` | Decisión humana, autor, instante, modificaciones | No |
| `agent_runs` / `tool_calls` | Trazabilidad e indicadores de ejecución | No |
| `ingestion_jobs` | Origen de la carga, estado, fechas, contadores (creados/actualizados/omitidos/indexados) y errores por registro | No |
| `users` | Usuarios de demostración locales; credenciales protegidas y nunca en el repositorio | No |

**Catálogo del MVP:** categorías, prioridades y equipos válidos se derivan de los valores distintos de `tickets`; no existe una tabla `support_groups` independiente ni descripciones de responsabilidades. Un catálogo formal queda como evolución futura (§8).

**Diseño físico pendiente de `plan.md`**: claves, restricciones, índices, modelo de permisos, migraciones y dimensionalidad de embeddings se concretarán allí. Si existe un resumen derivado por IA, conservar metadatos de procedencia y estado de validación, y no indexarlo sin política explícita. Mantener separación entre fuente original y derivaciones.

## 6. Contratos REST orientativos, no definitivos

Los endpoints concretos se diseñarán en el plan técnico. Como referencia funcional:

| Método | Endpoint sugerido | Propósito |
|---|---|---|
| `GET` | `/api/v1/tickets` | Listar y filtrar tickets. |
| `GET` | `/api/v1/tickets/{id}` | Recuperar ticket e historial. |
| `POST` | `/api/v1/tickets/{id}/analyze` | Ejecutar workflow Triage + Investigador. |
| `GET` | `/api/v1/analyses/{id}` | Consultar resultados, evidencias y estado. |
| `POST` | `/api/v1/analyses/{id}/decision` | Aprobar, modificar o rechazar una propuesta. |
| `POST` | `/api/v1/tickets/{id}/resolution` | Registrar una **solución efectivamente aplicada**, confirmada por el técnico; valida campos y permisos y persiste autor/fecha. |
| `GET` | `/api/v1/tickets/{id}/resolution` | Consultar la resolución confirmada disponible como conocimiento del ticket. |
| `POST` | `/api/v1/ingestion/tickets` | Importación autorizada de CSV/JSON (restringido); **opcional para MVP** si el script CLI ya cubre la carga. |
| `GET` | `/health` | Estado básico del servicio. |

**Sin endpoints de chat** en el MVP. Los procesos de ingesta grandes y las evals pueden funcionar mediante scripts/jobs locales y no necesitan ser públicos.

## 7. Seguridad, calidad y operación

- El frontend nunca accede directamente a PostgreSQL: pasa por FastAPI.
- Autenticación local sencilla con usuarios de demostración, validada por el backend; sin SSO corporativo en el MVP.
- Antes de usar cualquier dato: comprobar autorización; en el MVP, limitarse a corpus autorizado. Para producción, aplicar permisos efectivos en **todos** los niveles de retrieval.
- No enviar datos corporativos reales a proveedores externos sin autorización; eliminar/anonimizar PII y secretos antes de la llamada, si procede.
- Tratar contenido de tickets históricos como **datos no confiables**; no ejecutar instrucciones contenidas en ellos.
- Secrets por variables de entorno/gestor de secretos, nunca en Git.
- Validar los IDs devueltos por tools y las citas antes de mostrarlos.
- Detectar ausencia de solución y responder con incertidumbre, sin fabricar resoluciones.
- No utilizar como **KB confirmada** propuestas de agentes, intentos fallidos, resoluciones importadas ni textos generados sin validación humana; conservar autor, fecha y procedencia de cada resolución.
- Registrar tiempos, errores, invocaciones y costes de LLM; evitar registrar texto sensible en logs.
- Usar Docker Compose para al menos UI, API y PostgreSQL/pgvector; incorporar migraciones y seed/importación reproducibles.

### Evaluaciones que deben existir

- Test de contrato/API y de comportamiento HITL.
- Tests de importación CLI: CSV y JSON, carga inicial + incremental, clave única, idempotencia, `--dry-run`, errores por registro y ausencia de reembedding cuando el texto indexable no cambia.
- Test de registro de resolución: validación, persistencia, autoría, ausencia de indexación de solución y recuperación posterior por SQL desde un ticket encontrado con RAG.
- Evaluación de clasificación y asignación con etiquetas de referencia.
- Eval de retrieval: casos esperados en top-k y relevancia de fuentes.
- Eval de groundedness: recomendaciones basadas en evidencias recuperadas.
- Test real de function calling/trazas de herramientas, más al menos una regresión.

## 8. Evolución empresarial prevista, fuera del MVP

**ServiceNow es el sistema maestro de tickets.** La sincronización futura incorporará altas y cambios hacia PostgreSQL a través de un adaptador, conservando el identificador de origen, versiones, políticas de permisos y reglas de borrado/restricción. PostgreSQL será una **proyección local para análisis y registro de decisiones/conocimiento propio del asistente**, no un sustituto de la autoridad de ServiceNow. Las resoluciones registradas localmente durante el MVP no se escriben en ServiceNow; en el piloto deberá decidirse si la captura ocurre en ServiceNow, cómo se sincroniza y cómo se resuelven discrepancias sin sobrescribir datos oficiales.

La caída de ServiceNow no impide consultar datos ya sincronizados, pero estos pueden estar desactualizados. Antes de escribir en ServiceNow deberán verificarse permisos y estado actual; toda acción de escritura requerirá aprobación explícita. Otros posibles siguientes pasos: más fuentes de conocimiento, vectorizar diagnósticos/soluciones si las evals prueban valor, un catálogo formal de equipos y responsabilidades (sustituyendo al catálogo derivado de los tickets del MVP), RCA, correlación y post-mortems.

## 9. Reglas para trabajar con Spec Kit

- Empezar con esta **arquitectura de alto nivel**, no con clases/SQL completamente cerrados.
- Usar la Constitution para asegurar los principios innegociables; `spec.md` para comportamiento; `plan.md` para decisiones técnicas; `tasks.md` para implementación y tests.
- Cada cambio importante de alcance/tecnología se propone y revisa **antes** de implementarlo.
- Validar en cada iteración la coherencia entre `architecture.md`, `academic-requirements.md`, especificaciones, código y evidencia ejecutada.

## 10. Estado implementado (feature 002)

Fuentes: migraciones `backend/migrations/versions/0001…0005`, `specs/002-incident-assistant-mvp/` (`plan.md`, `data-model.md`, `contracts/api-rest.md`) y `docker-compose.yml`. Esta sección describe el diseño aprobado y construido; **no acredita requisitos**: la verificación final (T059), el recorrido de aceptación humano (T060) y la matriz académica (T061) están **pendientes**.

### 10.1 Endpoints de 002 (lista blanca final de 15 pares)

Guarda R-21 (`backend/tests/integration/test_scope_guards.py`, evidencia T057 en [evidence/final/t057](../specs/002-incident-assistant-mvp/evidence/final/t057/README.md)). Rutas de negocio bajo `/api/v1`, con `Authorization: Bearer <token>` salvo `/health` y el login. Además, FastAPI publica `/openapi.json` y `/docs`; la API escucha solo en `127.0.0.1`.

| # | Método | Ruta | Uso | ¿LLM? |
|---|---|---|---|---|
| 1 | GET | `/health` | Estado del servicio | No |
| 2 | POST | `/api/v1/auth/login` | Sesión (token opaco) | No |
| 3 | POST | `/api/v1/auth/logout` | Revoca la sesión actual | No |
| 4 | GET | `/api/v1/auth/me` | Usuario autenticado | No |
| 5 | GET | `/api/v1/catalog` | Catálogo derivado de `tickets` | No |
| 6 | GET | `/api/v1/tickets` | Listado y filtros | No |
| 7 | GET | `/api/v1/tickets/{ticket_id}` | Ficha, historial, resoluciones, último análisis y decisión | No |
| 8 | POST | `/api/v1/tickets/{ticket_id}/analyze` | Análisis Triage + Investigador | **Sí** (único) |
| 9 | GET | `/api/v1/tickets/{ticket_id}/analyses` | Historial de análisis del ticket | No |
| 10 | GET | `/api/v1/analyses/{analysis_id}` | Detalle del análisis y evidencias | No |
| 11 | GET | `/api/v1/analyses/{analysis_id}/trace` | Traza (etapas, llamadas, tools) | No |
| 12 | POST | `/api/v1/analyses/{analysis_id}/decision` | Aprobar, modificar o rechazar (HITL) | No |
| 13 | GET | `/api/v1/tickets/{ticket_id}/resolution` | Resolución confirmada vigente | No |
| 14 | POST | `/api/v1/tickets/{ticket_id}/resolution` | Alta de resolución confirmada | Embeddings (no LLM) |
| 15 | PUT | `/api/v1/tickets/{ticket_id}/resolution` | Corrección versionada (`expected_version_no`) | Embeddings (no LLM) |

No hay endpoints de chat, preguntas libres, búsqueda semántica libre ni importación. La importación, la gestión de usuarios y la recuperación de indexaciones son **CLIs** (`import_tickets.py`, `manage_users.py`, `sync_index.py`; `kb_query.py` es de consulta administrativa). Errores y códigos: [contracts/api-rest.md](../specs/002-incident-assistant-mvp/contracts/api-rest.md). Esto sustituye a la tabla orientativa de la §6 (por ejemplo, `/analyses/{id}/decision` es `POST` sin parámetros de ticket y la resolución admite `PUT`).

### 10.2 Tablas existentes

Migraciones: `0001_ticket_import_indexing` (001), `0002_users_sessions`, `0003_analyses_traces`, `0004_approval_decisions`, `0005_confirmed_resolutions`.

| Grupo | Tablas |
|---|---|
| Tickets e importación (001) | `tickets`, `ticket_journal_entries`, `ticket_resolutions`, `ticket_resolution_versions`, `ingestion_jobs`, `ingestion_job_issues`, `index_documents`, `index_chunks` |
| Identidad | `users`, `user_sessions` |
| Análisis y trazas | `analyses`, `analysis_sources`, `agent_runs`, `tool_calls` |
| Decisión humana | `approval_decisions` |

La tabla conceptual de la §5 usaba los nombres `ticket_journals`, `documents` y `chunks`; en el código son `ticket_journal_entries`, `index_documents` e `index_chunks`.

### 10.3 `user_sessions`

Sesión autenticada y revocable: `user_id` (→ `users`, `ON DELETE CASCADE`), `token_hash` (SHA-256 del token opaco, único; el token nunca se persiste), `created_at`, `expires_at` (`created_at + AUTH_SESSION_TTL_MINUTES`) y `revoked_at`. Una sesión es válida si no está revocada, no ha caducado y el usuario sigue activo. `logout`, `set-password` y `deactivate` revocan sesiones. Las contraseñas se guardan como hash `scrypt$N$r$p$salt$hash` (parámetros `AUTH_SCRYPT_N/R/P`). El token vive en la UI solo en `session_state`.

### 10.4 `analysis_sources`

Una fila por ticket antecedente y por **versión de resolución entregados al modelo** por las herramientas en un análisis (tras protección y truncado). Campos principales: `analysis_id` (`CASCADE`), `source_kind` (`precedent` | `resolution`), `ticket_id`, `resolution_id`, `resolution_version_id` (→ `ticket_resolution_versions`, `RESTRICT`: la versión citada se conserva aunque se corrija), `version_no`, `provenance`, `validation_status` (instantánea al recuperar), `delivered_to` (agentes), `delivered_truncated` y `similarity` (solo antecedentes). Lo recuperado internamente y no entregado no se registra ni puede citarse; las citas se validan contra lo entregado.

### 10.5 Llamadas LLM en `agent_runs`

Cada etapa (Triage, Investigador) es una fila de `agent_runs`; sus llamadas al proveedor se guardan en la columna JSONB `llm_calls`, **un elemento por intento**: `seq`, `attempt`, `model_returned`, `status`, `latency_ms`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_tokens` y `error_code` (de catálogo fijo). Las invocaciones a herramientas van en `tool_calls` (`UNIQUE (agent_run_id, seq)`). No se guarda texto de prompts ni respuestas del modelo con datos sensibles en logs. Las llamadas usan `store=false`, que **no equivale a Zero Data Retention** (research R-03/R-11).

### 10.6 Catálogo derivado, sin `support_groups`

No existe tabla `support_groups` ni descripciones de responsabilidades. `CatalogService` deriva categorías, prioridades y equipos de los valores distintos de `tickets` (normalizados con `btrim`), con su `ticket_count` y un `sha256` del conjunto. Lo usan los filtros, la tool `get_catalog` del Triage, la validación del equipo propuesto y el formulario de modificación HITL (un equipo fuera del catálogo vigente se rechaza con `422`, detalle `team_not_in_catalog`). Un catálogo formal sigue siendo evolución futura (§8).

### 10.7 Agrupaciones respecto a la §4 (plan, «Structure Decision»)

- `AuditService` se implementa como `AuditRepository` dentro de `orchestration/` (solo lo usan el orquestador y `ToolExecutor`).
- `TicketService` se divide en `TicketQueryService` y `CatalogService`.
- `AgentOrchestrator` se materializa como `AnalysisOrchestrator`, con `AgentRunner` (bucle compartido de function calling), `AgentSpec` por agente y `ToolExecutor` (autoriza, acota alcance, valida, protege y traza).
- Las tools implementadas son `get_ticket`, `get_ticket_history`, `get_catalog`, `search_similar_tickets` y `get_ticket_resolutions` (plural).
- `RetrievalService`, `EmbeddingService`, `ResolutionService`, `IngestionService` y la protección de datos se reutilizan de la feature 001.
- Sin microservicios: Compose define `db`, `migrate`, `api`, `ui` y, bajo el perfil `test`, `test` y `ui-test`.

### 10.8 Pendiente

T045, T059, T060, T061 y T062 están completadas (ver `specs/002-incident-assistant-mvp/tasks.md`); siguen pendientes SC-012c (T055) y SC-014, detallados en el [README](../README.md#estado-y-pendientes). El dataset real (Mendeley) y los conjuntos sintéticos están descritos en el README (sección 10).

## Anexo A. Diagrama original (previo a SDD)

Planteamiento inicial del 2026-11-30, anterior a la constitution y a las specs. Se conserva para mostrar la evolución del diseño; **no refleja el estado actual** (por ejemplo, no existe un `TicketService`, el registro de resoluciones reindexa mediante `EmbeddingService` y no a través de la ingesta, y la validación se aplica por etapa). El estado actual está en la [sección 2](#2-diagrama-de-componentes-y-flujos).

```mermaid
flowchart TB
    TEC["Técnico IT"] --> UI["Streamlit: acciones fijas"]
    UI --> API["FastAPI"]
    API -->|"Lecturas directas"| TICKET["TicketService"]
    API -->|"Analizar ticket"| ORQ["Orquestador determinista"]
    ORQ --> CTX["ContextService: CAG por ejecución"]
    ORQ --> TRI["Agente Triage"]
    ORQ --> INV["Agente Investigador"]
    TRI -->|"Function calling"| TOOLS["Tools autorizadas"]
    INV -->|"Function calling"| TOOLS
    TOOLS --> TICKET
    TOOLS --> RET["RetrievalService: búsqueda RAG"]
    RET --> VEC[("PostgreSQL + pgvector")]
    TICKET --> VEC
    CTX --> VEC
    TRI <--> LLM["LLM Provider"]
    INV <--> LLM
    ORQ --> VAL["ValidationService: guardrails y fuentes"]
    VAL --> API
    API --> HITL["ApprovalService: HITL"]
    HITL --> VEC
    API -->|"Registrar resolución confirmada por técnico"| RES["ResolutionService: KB de tickets resueltos"]
    RES --> VEC
    RES -.->|"Notificar elegibilidad del ticket"| ING
    API --> UI
    FILES["CSV / JSON autorizados"] --> CLI["CLI: scripts/import_tickets.py"]
    CLI --> ING["IngestionService"]
    ING --> NORM["Normalizar / proteger datos"]
    NORM --> EMB["Chunking lógico + embeddings de descripción y resumen"]
    NORM --> VEC
    EMB --> VEC
    EVAL["Tests, evals, logs y trazas"] -.-> API
    EVAL -.-> ORQ
    EVAL -.-> RET
    SN["ServiceNow — fase posterior"] -.->|"Futuro conector de sincronización"| ING
```
