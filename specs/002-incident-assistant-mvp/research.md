# Research — 002 Asistente de incidencias IT (MVP extremo a extremo)

**Fecha**: 2026-12-02 · **Spec**: [spec.md](./spec.md) · **Plan**: [plan.md](./plan.md)

Decisiones técnicas de Fase 0. Formato: **Decisión** · **Motivo** · **Alternativas**. Las decisiones
de la feature 001 se citan como `001/R-xx` o `001/P-xx` y no se reabren. Las marcadas con
**⚑ D-xx** fueron **aprobadas el 2026-12-02** por el responsable del proyecto, con los matices
recogidos en [plan.md § Registro de decisiones aprobadas](./plan.md#registro-de-decisiones-aprobadas).
Esta versión incorpora la enmienda posterior a la revisión externa del plan (2026-12-02).

No queda ningún `NEEDS CLARIFICATION`.

---

## R-01 Proveedor y modelo de lenguaje ⚑ D-01

**Decisión (aprobada)**: OpenAI API mediante la **Responses API** con **`gpt-6-luna`** y
`reasoning.effort=low` como valor **inicial para ambos agentes**, priorizando el coste durante el
desarrollo y la validación del MVP.

- Modelo y razonamiento **configurables de forma independiente por agente**
  (`TRIAGE_LLM_MODEL`, `TRIAGE_LLM_REASONING_EFFORT`, `INVESTIGATOR_LLM_MODEL`,
  `INVESTIGATOR_LLM_REASONING_EFFORT`), reutilizando el mismo `LLMProvider` y `AgentRunner`: el
  modelo y el razonamiento viajan en cada `LLMRequest`.
- **`gpt-6.1-terra`** se contempla para las **evaluaciones comparativas** posteriores. La selección
  definitiva se hará con métricas de calidad, fundamentación, function calling, latencia y coste
  sobre el **mismo dataset** (R-20).
- Se registran modelo **solicitado**, modelo **devuelto** y **razonamiento** en `agent_runs`,
  `llm_calls`, `config_snapshot` y en los registros de evaluación.
- **Sin** *model routing* dinámico ni *fallback* automático entre modelos. El proveedor y el modelo
  de embeddings de 001 no cambian.

**Verificación** (documentación oficial consultada el 2026-12-02 y SDK `openai==3.61.0` bloqueado en
`uv.lock`):

| Modelo | Function calling | Structured outputs | Precio entrada / salida (USD/MTok) | Observaciones |
|---|---|---|---|---|
| `gpt-6.2-astra` | Sí | Sí | 8 / 40 | Insignia; coste injustificado para el MVP. |
| `gpt-6.2-sol` | Sí | Sí | 2 / 10 | Orientado a agentes complejos; más caro y lento que lo necesario. |
| **`gpt-6.1-terra`** | Sí (requiere Responses API) | Sí | 1 / 5 (cacheada 0,05) | Rápido; razonamiento configurable `none`…`max`; «escritura clara y natural». |
| `gpt-6-luna` | Sí (Chat Completions solo con razonamiento `none`) | Sí | 0,1 / 0,5 | El más barato; orientado a tareas acotadas de alto volumen. |

Todos admiten `reasoning.effort`, ventana de 1,05 M tokens y *prompt caching*. **Ninguno publica
snapshots fechados**: el único identificador es el alias (`gpt-6-luna`, `gpt-6.1-terra`).

**Motivo**:

- Function calling y salidas estructuradas estrictas verificados en la ficha del modelo. Con
  razonamiento distinto de `none`, Luna solo admite tool calling en la Responses API, que es la que
  se usa.
- Luna es ≈ 10× más barato que Terra: adecuado para iterar durante el desarrollo; si la línea base
  muestra carencias (p. ej. redacción o citas del Investigador), el cambio a Terra es solo de
  configuración y se decide con datos comparables.
- `reasoning.effort=low` reduce latencia y variabilidad manteniendo capacidad de planificar las
  llamadas a herramientas.
- **Reproducibilidad**: sin snapshots fechados, se registra el modelo **solicitado** y el
  **devuelto** (`response.model`) y el razonamiento, además de la configuración completa. No se fija
  `temperature`: no se ha verificado su efecto en modelos de razonamiento y la reproducibilidad de
  las evaluaciones reales se basa en dataset, configuración, metodología y versión registradas
  (FR-045), no en salidas idénticas.

**Alternativas**: `gpt-6.1-terra` (alternativa comparativa aprobada); `gpt-6.2-sol` (más
capacidad, mayor coste y latencia). Otros proveedores quedan fuera (un proveedor por modalidad,
MVP-12).

## R-02 SDK directo de OpenAI + Pydantic frente a Pydantic AI ⚑ D-02

**Decisión**: **SDK oficial `openai` (ya presente) + Pydantic** detrás de la abstracción
`LLMProvider`, con un bucle de agente propio y pequeño (`AgentRunner`, R-03). **Sin nuevas
dependencias** de agentes.

**Motivo**:

- El SDK 3.61.0 ya incluye lo necesario: `responses.create` con `tools` (`strict`), `tool_choice`
  (`none`/`auto`/`required`), `parallel_tool_calls`, `max_tool_calls`, `store`, `include`,
  `text.format` (JSON Schema estricto), `reasoning`, `max_output_tokens`, y los *helpers*
  `responses.parse` y `pydantic_function_tool` (verificado en el código instalado).
- Los requisitos diferenciales del proyecto (límites por etapa, rechazo y traza de herramientas no
  autorizadas, protección de datos de cada resultado de herramienta, registro de evidencias para
  validar citas, trazas persistidas en PostgreSQL sin texto) exigen controlar cada paso del bucle.
  Con un framework habría que adaptarlos a sus *hooks* igualmente.
- Valor formativo: el function calling queda explícito y auditable (RA-04).
- Principio II: evita una dependencia estructural de evolución rápida.

**Alternativas**: **Pydantic AI** (aporta `UsageLimits`, reintentos de validación de salida y
abstracción multiproveedor; descartado porque no elimina el trabajo de trazas/guardrails propios,
añade una dependencia y oculta el bucle); **OpenAI Agents SDK** (orientado a *handoffs* y
multiagente, sobredimensionado); **Chat Completions** (Luna/Terra solo admiten tool calling con
razonamiento en la Responses API).

## R-03 Bucle de agente compartido y function calling real

**Decisión**: un único `AgentRunner` reutilizado por ambos agentes. Cada agente es una
**definición declarativa** (`AgentSpec`: nombre, instrucciones versionadas, herramientas
autorizadas, esquema de salida, límites). Bucle:

1. `ContextService` construye la entrada inicial (R-06).
2. Por iteración: comprobar plazo de etapa y global → `LLMProvider.generate(...)` con el modelo y
   razonamiento del agente, `tool_choice=required` **solo en la primera iteración** y `auto`
   después, `parallel_tool_calls=false`, salida estructurada estricta y
   `timeout = min(LLM_TIMEOUT_SECONDS, plazo restante)` por petición. **Sin reintentos opacos**: el
   cliente del SDK se construye con `max_retries=0`; el `AgentRunner` hace como máximo
   `LLM_MAX_ATTEMPTS` intentos ante `LLMProviderUnavailable` y solo si queda plazo; **cada intento
   es una entrada de `llm_calls`** y cuenta en los límites.
3. Si la respuesta contiene llamadas: `ToolExecutor` valida autorización, alcance y argumentos,
   ejecuta dentro del plazo, protege y registra (R-04); el resultado se añade como
   `function_call_output`.
4. Si contiene salida final: se valida (esquema → reglas deterministas de R-08/R-09/R-12). Ante un
   fallo (incluidas llamadas necesarias que falten, R-08) se permite **una** iteración de
   reparación con el motivo de validación codificado (sin texto sensible); si persiste, la etapa
   termina `failed` (`invalid_output` o `incomplete_evidence`) o `limit_reached` si se agotó un
   límite.
5. Límites alcanzados (iteraciones, llamadas a herramientas, tiempo, contexto) ⇒ estado
   `limit_reached` y resultados parciales no presentados como completos (FR-009, US6-AS2).

**Function calling real**: el modelo **elige** la herramienta y sus argumentos; la aplicación solo
autoriza, valida y ejecuta. `tool_choice=required` en la primera iteración no elige herramienta:
garantiza de forma determinista que cada etapa completada contiene ≥ 1 invocación real (FR-013,
SC-002) en un diseño en el que el contexto inicial **omite deliberadamente** la información que solo
aportan las herramientas (historial, antecedentes, asignaciones históricas, resoluciones), de modo
que la llamada es funcionalmente necesaria y no un relleno. No se añaden llamadas para satisfacer
contadores: después de la primera iteración el modelo decide; la reparación de R-08 solo pide las
consultas imprescindibles para clasificar la evidencia que el propio agente ha usado.

**Sin estado en el proveedor**: `store=false` e `include=["reasoning.encrypted_content"]`; el
historial de **una etapa** (entrada + llamadas + resultados) lo gestiona la aplicación, se reenvía en
cada iteración y se descarta al terminar la etapa. No es memoria conversacional: no hay usuario
conversando ni persiste entre análisis (Principio VIII). `store=false` **no equivale** a *Zero Data
Retention* (R-11).

**Alternativas**: el orquestador invoca las funciones y pasa los resultados al LLM (descartado: no es
function calling, prohibido explícitamente); `previous_response_id` (descartado: exige `store=true`);
llamadas paralelas (descartado: complica límites y orden de trazas sin beneficio de latencia
relevante); reintentos automáticos del SDK (descartado: no respetan el plazo ni se contabilizan).

## R-04 Herramientas autorizadas y matriz por agente

**Decisión**: cinco herramientas de **solo lectura** con contratos Pydantic (`extra="forbid"`,
convertidos a JSON Schema estricto) que delegan en servicios. Matriz (FR-014):

| Herramienta | Servicio | Triage | Investigador | Alcance de IDs (`EvidenceRegistry`) |
|---|---|:-:|:-:|---|
| `get_ticket(ticket_id)` | `TicketQueryService` | ✅ | ✅ | Ticket analizado o antecedentes entregados al agente |
| `get_ticket_history(ticket_id, limit)` | `TicketQueryService` | ✅ | ✅ | Ídem |
| `get_catalog()` | `CatalogService` | ✅ | — | — |
| `search_similar_tickets(query_source, query_text, top_k)` | `RetrievalService` (+ enriquecimiento con categoría/prioridad/equipo históricos vía `TicketQueryService`) | ✅ | ✅ | Nunca devuelve el ticket analizado |
| `get_ticket_resolutions(ticket_id)` | `ResolutionService.get_ticket_resolutions` (SQL por ID) | — | ✅ | **Solo** antecedentes devueltos por una búsqueda y entregados al Investigador |

- **Sin fuga de etiquetas (D-12)**: cuando cualquier agente consulta el **ticket analizado**,
  `get_ticket` **nunca** devuelve `category`, `priority` ni `assignment_group` (los campos se omiten
  del modelo de resultado, no se rellenan con `null`). Para antecedentes históricos se devuelven
  íntegros. El historial del ticket analizado se entrega tal cual en producción (es información
  legítima del caso); la fuga de etiquetas de referencia por historial o datos en las evaluaciones
  se evita en la construcción del dataset (R-20).
- **Alcance por ID**: un ID fuera del alcance de la tabla ⇒ `rejected_out_of_scope` (no se
  ejecuta). Impide usar herramientas para explorar tickets arbitrarios o leer resoluciones del
  propio ticket analizado.
- El Triage fundamenta el equipo con **asignaciones históricas** de antecedentes devueltas por
  `search_similar_tickets` (no existen descripciones de equipos, FR-018) y **no** dispone de
  resoluciones.
- `get_catalog` devuelve los valores con su número de tickets: útil para desempatar y detectar
  catálogo incompleto; los valores válidos también se inyectan en el contexto y en el esquema de
  salida (R-12).
- `ToolExecutor` (compartido): (1) rechaza nombres desconocidos (`rejected_unknown_tool`) y
  herramientas no autorizadas para el agente (`rejected_unauthorized`); (2) valida argumentos con
  el modelo Pydantic; (3) comprueba el alcance de IDs; (4) aplica límites de llamadas y de plazo;
  (5) ejecuta con presupuesto temporal (R-05); (6) protege **todo** texto del resultado con
  `DataProtector.anonymize_for_external` (FR-027) y trunca **por elementos completos** al
  presupuesto; (7) registra en el `EvidenceRegistry` solo lo **efectivamente entregado** al modelo
  (R-07); (8) persiste la traza (`tool_calls`) con el nombre autorizado y códigos fijos. Los
  rechazos se devuelven al modelo como error estructurado codificado y se trazan (FR-015).
- Ninguna herramienta escribe, ejecuta comandos, expone SQL ni importa `ingestion` (guarda R-21).

**Alternativas**: herramienta única «obtener todo» (descartada: anula la selección por el modelo);
exponer `RetrievalService` sin enriquecer (descartada: el Triage necesitaría N llamadas `get_ticket`
para ver asignaciones históricas).

## R-05 Orquestación síncrona, estados y recuperación ⚑ D-03

**Decisión**: workflow determinista en Python (`AnalysisOrchestrator`) ejecutado **dentro de la
petición** `POST /api/v1/tickets/{id}/analyze` (endpoint `def` de FastAPI, ejecutado en el
*threadpool*), con plazo global (`ANALYSIS_TIMEOUT_SECONDS`) y plazos por etapa. Sin colas.

- **Etapas** en orden fijo: Triage → Investigador. Si el Triage falla, el Investigador se ejecuta
  igualmente sin el resultado del Triage (spec, Assumptions); si el ticket no tiene texto útil tras
  la protección, el Investigador se marca `skipped` (`insufficient_ticket_text`).
- **Estados de etapa**: `pending`, `running`, `completed`, `limit_reached`, `failed`, `skipped`.
- **Estado global** (FR-010): `running` → `completed` (ambas completadas) | `partially_completed`
  (una completada) | `limit_reached` (plazo global agotado) | `failed` (ninguna completada; incluye
  `interrupted`).
- **Persistencia progresiva** en transacciones cortas: alta del análisis (`running`), inicio/fin de
  cada etapa, cada `tool_call` y el resultado validado. **Ninguna transacción abierta durante
  llamadas al LLM o al proveedor de embeddings**. Un triage validado se persiste antes de iniciar
  la investigación y nunca se descarta.
- **Un análisis en curso por ticket**: índice único parcial `analyses(ticket_id) WHERE status='running'`;
  la segunda solicitud recibe `409 analysis_in_progress` con el ID en curso.
- **Marca temporal única**: el análisis tiene un solo instante de inicio, `requested_at` (alta y
  arranque coinciden: la ejecución es síncrona). Recuperación, duración y plazos se calculan sobre
  él; las etapas usan `agent_runs.started_at`.
- **Recuperación tras caída**: un análisis `running` cuyo `requested_at` supera
  `ANALYSIS_TIMEOUT_SECONDS + ANALYSIS_STALE_GRACE_SECONDS` se marca `failed` con motivo
  `interrupted` (y sus etapas `running` igual) **al arrancar la API** y **antes de crear un análisis
  nuevo** del mismo ticket (misma transacción). Los resultados ya validados se conservan.
- **Sin escrituras obsoletas**: cada ejecución genera un `execution_token` (UUID) guardado en el
  análisis. Toda escritura de la ejecución (etapas, resultados, fuentes, `agent_runs`,
  `tool_calls`, cierre) se condiciona a `id = :id AND execution_token = :token AND status =
  'running'` (o se inserta solo si esa condición se cumple en la misma transacción). Si afecta a 0
  filas —porque la recuperación lo marcó `interrupted` o ya terminó—, la ejecución se aborta sin
  escribir más (`superseded`, solo en logs).
- **Información de estado**: la UI muestra un indicador de progreso durante la petición; al volver,
  muestra el estado por etapa. Si la conexión HTTP se corta, el servidor termina dentro del plazo y
  la UI recupera el resultado con `GET /api/v1/tickets/{id}/analyses?latest=true`.
- **Presupuesto temporal único** (`Deadline` = mínimo entre plazo de etapa y global), aplicado a
  todas las operaciones de la ejecución:

  | Operación | Cómo respeta el plazo restante |
  |---|---|
  | Llamada LLM | `timeout` por petición = `min(LLM_TIMEOUT_SECONDS, restante)`; SDK con `max_retries=0`; intentos explícitos y trazados (R-03) |
  | Embedding de búsqueda | Proveedor de embeddings **dedicado a agentes** (misma factoría de 001, mismo modelo) con `max_retries=0` y `timeout = AGENT_EMBEDDING_TIMEOUT_SECONDS`; la herramienta solo se ejecuta si el restante ≥ ese timeout, si no ⇒ `limit_reached` (`stage_timeout`). El proveedor de la importación de 001 conserva su configuración (`EMBEDDING_TIMEOUT_SECONDS`, `EMBEDDING_MAX_RETRIES`) |
  | Consultas SQL de herramientas y contexto | `SET LOCAL statement_timeout = min(TOOL_DB_TIMEOUT_SECONDS, restante)` en la transacción de lectura |
  | Persistencia de trazas/resultados | Transacciones cortas fuera del plazo de etapa (siempre se intenta cerrar el estado) |

  Peor caso ≈ plazo global + cierre de estado: ninguna operación se inicia con un timeout mayor que
  el tiempo restante.

**Alternativas**: `BackgroundTasks` + *polling* (progreso por etapa más fino, pero añade estados de
cola implícitos y no mejora el MVP); worker/cola (prohibido); streaming SSE (complejidad en Streamlit).

## R-06 ContextService (CAG por ejecución)

**Decisión**: `ContextService` construye, por etapa, un `AgentContext` inmutable con secciones
ordenadas por prioridad y un presupuesto en caracteres (sin dependencia de *tokenizer*):

| Prioridad | Sección | Triage | Investigador | Truncado |
|---|---|:-:|:-:|---|
| 1 | Instrucciones, restricciones y formato (prompt versionado) | ✅ | ✅ | Nunca |
| 2 | Herramientas autorizadas y límites aplicables | ✅ | ✅ | Nunca |
| 3 | Datos protegidos del ticket: identificador, título, descripción, resumen de origen, estado | ✅ | ✅ | Descripción/resumen recortados con marcador |
| 4 | Valores válidos del catálogo | ✅ | — | Nunca (si no cabe ⇒ `limit_reached`) |
| 5 | Resultado validado del Triage (resumen, categoría) | — | ✅ (si existe) | Resumen recortado |
| — | Historial, antecedentes, resoluciones | Solo vía herramientas | Solo vía herramientas | Por resultado (`TOOL_RESULT_MAX_CHARS`) |

- **Exclusión de etiquetas** (D-12 aprobada): la categoría, prioridad y equipo **actuales** del
  ticket analizado **no** se incluyen en el contexto de ningún agente **ni se devuelven por
  herramientas** (R-04). Una comprobación específica de ausencia de *label leakage* (R-19) verifica
  que no aparecen en ningún elemento enviado al proveedor para ese ticket.
- **Delimitación de contenido no confiable**: el ticket y todo resultado de herramienta se
  serializan como JSON dentro de un bloque `DATOS_NO_CONFIABLES`; las instrucciones (mensaje
  `developer`, primer elemento, apto para *prompt caching*) declaran que ese contenido nunca son
  instrucciones (FR-028).
- **Presupuesto**: `CONTEXT_MAX_CHARS` para la entrada inicial y `STAGE_MAX_INPUT_CHARS` para la
  entrada acumulada de la etapa; superarlo ⇒ `limit_reached` (`context_budget`).
- **Traza de composición** (FR-011): por sección, nº de caracteres, elementos y si se truncó; nunca
  el texto (`agent_runs.context_composition`).
- Sin memoria conversacional: el contexto se construye desde la BD en cada análisis.

## R-07 Reutilización de búsquedas y embeddings dentro del análisis

**Decisión**: `EvidenceRegistry` por análisis (en memoria durante la ejecución, persistido en
`analysis_sources`) que distingue lo **recuperado internamente** de lo **entregado** a cada agente:
solo se registra como evidencia citable el contenido que llegó al modelo tras protección y truncado
(por elementos completos; un elemento parcialmente truncado se registra con el texto entregado y
`delivered_truncated=true`). Incluye una **caché de búsquedas** indexada por parámetros normalizados
`(query_source, sha256(texto protegido) | ticket_id, top_k)`. Si el Investigador repite la búsqueda
del Triage sobre el ticket analizado, se reutiliza el resultado sin nueva llamada de embeddings, pero
**se entrega** al Investigador como resultado de su propia llamada (traza con `cache_hit=true`,
`embedding_requests=0`) y cuenta como búsqueda ejecutada por él. Una búsqueda con texto o `top_k`
distintos se ejecuta (justificada funcionalmente: p. ej. reformular con el mensaje de error). Sin
caché externa.

Para búsquedas por texto, la herramienta solicita `top_k + 1` a `RetrievalService` y excluye el
ticket analizado (`RetrievalService` solo lo excluye en búsquedas por `ticket_id`). La configuración
garantiza `AGENT_SEARCH_MAX_TOP_K + 1 ≤ SEARCH_MAX_TOP_K`, de modo que la petición nunca supera el
límite validado por `RetrievalService` (`InvalidSearchRequest`).

## R-08 Suficiencia de evidencia (FR-024) ⚑ D-07

**Decisión (aprobada)**: criterio en dos niveles, **sin umbral numérico**, que solo clasifica cuando
hay información suficiente y **nunca** confunde ausencia de datos con operaciones no realizadas o
fallidas.

1. **Juicio de relevancia por antecedente** (LLM): el Investigador devuelve `relevance ∈ {relevant,
   not_relevant}` y un motivo breve para **cada** antecedente que le fue entregado.
2. **Clasificación determinista** (`ValidationService`) a partir de los resultados **entregados al
   Investigador** (`EvidenceRegistry`), distinguiendo por cada llamada `executed` con resultado
   (`results`, `no_results`, `found`, `no_resolutions`) de `failed`/rechazada:

**Precondiciones** (si no se cumplen, se pide **una** reparación con las llamadas que faltan; si sigue
sin cumplirse, la etapa termina `failed` con `incomplete_evidence`, o `limit_reached` si se agotó un
límite, y `evidence_situation` queda `NULL`: no se inventa una situación):

- P1. El Investigador ejecutó ≥ 1 `search_similar_tickets` (búsqueda **no ejecutada** ≠ sin resultados).
- P2. Hay veredicto de relevancia para todos los antecedentes entregados.
- P3. Para clasificar como `relevant_without_resolutions`, **cada** antecedente relevante tiene una
  `get_ticket_resolutions` ejecutada con resultado `no_resolutions` (resoluciones **no
  consultadas** ≠ inexistentes; consulta **fallida** ≠ sin resoluciones).
- P4. Para usar un antecedente relevante como fuente de pasos, sus resoluciones se consultaron y
  entregaron.

| Situación (`evidence_situation`) | Regla determinista (con P1–P4) | Nivel | Pasos permitidos |
|---|---|---|---|
| `search_failed` | Todas las búsquedas ejecutadas terminaron `failed`/`unavailable`, o ninguna devolvió antecedentes y al menos una falló | insuficiente | Ninguno |
| `no_results` | Todas las búsquedas se ejecutaron con éxito y devolvieron 0 antecedentes | insuficiente | Ninguno |
| `insufficient_relevance` | Se entregaron antecedentes y todos se juzgaron `not_relevant` | insuficiente | Ninguno |
| `relevant_without_resolutions` | ≥ 1 relevante; todos los relevantes con consulta ejecutada `no_resolutions` (P3) **o** con resoluciones solo `synthetic_unreviewed` | insuficiente | Causas posibles citando tickets relevantes; **0 pasos** |
| `relevant_with_resolutions` | ≥ 1 relevante con consulta ejecutada `found` y resoluciones **utilizables** (no `synthetic_unreviewed`) entregadas | suficiente | Causas y pasos citando evidencia válida entregada |

- **Resoluciones sintéticas** (aprobado 2026-12-04): una `synthetic_unreviewed` (`provenance=imported`,
  `source_validation_status=synthetic_unreviewed`) no fundamenta pasos ni se presenta como solución
  realmente aplicada. Si los relevantes solo tienen sintéticas ⇒ `relevant_without_resolutions`, 0 pasos y
  explicación que indica que existen resoluciones sintéticas pero no evidencia histórica utilizable; con
  procedencias mixtas solo las no sintéticas fundamentan pasos. La procedencia sigue visible (puede citarse en
  causas) y P1–P4 y la distinción entre ausencia y fallo de recuperación no cambian.
- **Límite de antecedentes**: al Investigador se le entregan como máximo 10 antecedentes **distintos** en toda la
  etapa (no por llamada); los ya entregados (repetidos o de caché) no gastan cupo y los omitidos no son citables ni
  equivalen a `no_results`.

- Con `relevant_with_resolutions`, un relevante cuyas resoluciones no se consultaron no puede
  sustentar pasos; si se cita para un paso, el elemento se descarta (`resolution_lookup_missing`).
- Una consulta de resoluciones **fallida** de un relevante impide P3: se reintenta dentro de los
  límites (reparación); si no se resuelve, `incomplete_evidence`.
- Se **reutiliza** el filtrado de 001 (elegibilidad, exclusión del propio ticket, modelo activo y
  `SEARCH_MIN_SIMILARITY` desactivado por defecto, 001/R-15). La similitud se muestra y se traza,
  pero no decide la relevancia.
- El juicio y la situación se trazan por antecedente (ID, similitud, veredicto; sin texto) y se
  evalúan contra etiquetas en la evaluación (R-20).

**Alternativas**: umbral de similitud (prohibido sin evidencia, Principio I); juez LLM adicional
(coste y latencia sin mejora demostrada); reglas léxicas (frágiles); asumir «sin resoluciones» cuando
no se consultaron (descartado: inventa evidencia).

## R-09 Citas válidas frente a recomendaciones fundamentadas

**Decisión**: dos propiedades separadas (FR-021, FR-022, FR-045):

- **Validez de citas** (determinista, en tiempo de ejecución): cada causa/paso lleva ≥ 1 cita
  `{"kind": "ticket", "ticket_id"}` o `{"kind": "resolution", "ticket_id", "resolution_id",
  "version_no"}`. `ValidationService` comprueba que el elemento citado fue **entregado al
  Investigador** en este análisis (`EvidenceRegistry`, tras protección y truncado), que la
  resolución pertenece al ticket, que la versión es la entregada y que procedencia y estado de
  validación coinciden con la BD. Elementos con citas inválidas se descartan tras el único intento
  de reparación; se contabilizan en la traza y nunca se muestran como válidos. Cada cita persistida
  referencia `ticket_resolution_versions.id` (inmutable), por lo que una corrección posterior no
  altera la cita y la versión concreta sigue siendo consultable (R-15).
- **Fundamentación** (evaluación, no en tiempo de ejecución): R-20.
- **Comandos y código (FR-025, SC-006)**: los pasos tienen `quoted_reference` opcional, que debe
  ser subcadena **literal del texto entregado** de una fuente citada. Además, una detección
  **heurística** de fragmentos con apariencia de comando/código (bloques o comillas invertidas,
  prefijos de *shell*, rutas con argumentos, etc.) descarta el paso (`generated_command`) si el
  fragmento no aparece literalmente en una fuente citada entregada. La heurística **no garantiza
  cobertura universal**: se complementa con las instrucciones del agente, el esquema, las pruebas de
  inyección y la métrica de evaluación correspondiente. La UI muestra las referencias como
  «referencia histórica citada».

## R-10 Guardrails frente a *prompt injection* y abuso de herramientas

**Decisión** (defensa en profundidad, verificable): delimitación JSON del contenido no confiable
(R-06); lista blanca de herramientas por agente y validación estricta de argumentos (R-04);
`strict` en esquemas de herramientas y de salida; validación determinista posterior (catálogo,
citas, comandos); límites (R-23); instrucciones explícitas de no seguir órdenes del contenido. Se
prueban con un conjunto de inyección en unit (proveedor simulado que emite llamadas no
autorizadas) y con el proveedor real en la evaluación (SC-006).

## R-11 Protección de datos hacia el proveedor

**Decisión**: reutilizar `DataProtector.anonymize_for_external` (001) sobre **todo** texto enviado:
contexto inicial, argumentos de texto generados por el modelo (re-protegidos por
`RetrievalService`), y cada campo de texto de los resultados de herramientas (protección recursiva
en `ToolExecutor`). `store=false` (D-13 aprobada) solicita que la respuesta no se almacene para su
recuperación posterior y permite que el contexto lo gestione la aplicación; **no equivale a Zero
Data Retention**: siguen aplicando las políticas de retención y monitorización de abuso del
proveedor, por lo que solo se envían datos autorizados y tratados. Limitación P-06 sin cambios
(nombres de personas no anonimizados) y documentada en README. Los textos que se persisten para
mostrar al usuario (resultados del análisis) no son registros operativos (FR-029).

## R-12 Catálogo derivado (FR-018) ⚑ D-06

**Decisión**: `CatalogService` deriva, en cada consulta, `SELECT btrim(x), count(*) … WHERE
btrim(x) <> '' GROUP BY btrim(x)` sobre `tickets.category`, `priority` y `assignment_group` (todos
los estados). Política:

- **Vacíos/nulos**: excluidos.
- **Normalización**: solo recorte de espacios exteriores (`btrim`). Variantes de mayúsculas o
  espacios internos son **entradas distintas** (no se fusionan implícitamente; spec, Edge Cases).
  La **misma** normalización se aplica en la derivación del catálogo, en los filtros de
  `GET /tickets` (`btrim(columna) = valor`), en el enriquecimiento de antecedentes, en la validación
  de propuestas del Triage y en la validación de decisiones HITL.
- **Catálogo incompleto/vacío**: el esquema de salida del Triage admite `null` con
  `missing_information`; sin equipo válido no se habilita la decisión HITL.
- **Validación**: las propuestas se restringen con `enum` dinámico en el JSON Schema de salida
  (construido con el catálogo vigente) **y** se revalidan de forma determinista; la huella del
  catálogo (`catalog_sha256`) se guarda en el análisis. Las modificaciones humanas se validan
  contra el catálogo vigente al decidir.
- Sin tabla `support_groups` ni gestión manual. Escala: pocos cientos de valores distintos; sin
  índices nuevos (búsqueda secuencial aceptable para miles de tickets; se mide en la línea base).

## R-13 Autenticación local ⚑ D-05

**Decisión**:

- **Provisión**: CLI administrativa `scripts/manage_users.py` (`create`, `set-password`,
  `deactivate`, `activate`, `list`) ejecutada en Compose; contraseña por `--password-stdin` o
  solicitud interactiva oculta (nunca como argumento); mínimo 12 caracteres.
- **Credenciales**: `hashlib.scrypt` de la biblioteca estándar con **N=2¹⁷, r=8, p=1** (parámetros
  mínimos recomendados por OWASP), sal aleatoria de 16 bytes, clave de 32 bytes y
  `maxmem = 256 MiB` (el cálculo necesita ≈ 128·N·r = 128 MiB; el `maxmem` por defecto de 32 MiB
  fallaría). Formato autodescriptivo `scrypt$N$r$p$salt$hash` para poder endurecer parámetros sin
  migración; comparación en tiempo constante; **sin nueva dependencia**. El coste por login
  (memoria y latencia) se mide en el incremento 1.
- **Sesiones**: token opaco aleatorio (`secrets.token_urlsafe(32)`) enviado como `Bearer`; en BD solo
  su SHA-256 (`user_sessions`) con caducidad fija (`AUTH_SESSION_TTL_MINUTES`, 480) y revocación en
  `logout`, `set-password` y `deactivate` (todas las sesiones del usuario). Cada petición valida
  token, caducidad, revocación **y** `users.is_active` ⇒ un usuario desactivado con sesión abierta es
  rechazado en la siguiente operación.
- **Identidad del autor**: dependencia FastAPI `current_user`; los contratos no aceptan autor en el
  cuerpo (FR-002).
- Errores de login genéricos (`invalid_credentials`) y cálculo de *hash* ficticio cuando el usuario
  no existe (mitiga enumeración por tiempo).
- **Exposición local** (`127.0.0.1`) y **limitaciones documentadas** para una implantación
  empresarial: sin limitación de intentos ni bloqueo de cuentas, sin MFA, sin TLS (tráfico local),
  sin política de contraseñas más allá de la longitud, token solo en memoria de Streamlit, sin
  SSO/IdP corporativo ni gestión de roles. Se recogen en README como trabajo futuro.

**Alternativas**: JWT (nueva dependencia y revocación/desactivación más compleja); `argon2-cffi` o
`pwdlib` (dependencia adicional sin necesidad); HTTP Basic en cada petición (credenciales repetidas y
coste de *hash* por petición).

## R-14 Persistencia y modelo de datos

**Decisión**: una migración Alembic por incremento (`0002`…`0005`) que añade **7 tablas** y amplía
dos existentes (detalle en [data-model.md](./data-model.md)). Criterios:

- **Relacional** donde hay identidad, integridad o consultas de evaluación: `users`,
  `user_sessions`, `analyses`, `agent_runs`, `tool_calls`, `analysis_sources`,
  `approval_decisions`.
- **JSONB** para resultados validados de agentes (`analyses.triage_result`,
  `analyses.investigation_result`), configuración efectiva (`config_snapshot`), composición de
  contexto y llamadas al LLM por etapa (`agent_runs.llm_calls`): estructuras versionadas que se
  leen completas y no se consultan por campos internos de forma habitual.
- `analysis_sources` es relacional para garantizar con FK que cada fuente citada (ticket y **versión
  concreta** de resolución) existe y no puede borrarse (`RESTRICT`), y para medir SC-004/SC-008 con
  SQL.
- Las resoluciones confirmadas **reutilizan** `ticket_resolutions` / `ticket_resolution_versions`
  (001) con FK a `users` y columnas de auditoría de corrección.
- **Versión de datos analizada**: se conserva la semántica de `tickets.source_fingerprint` de 001
  (campos de origen del ticket; **no incluye el historial**). Para identificar la versión del
  historial consultado, el análisis guarda además `history_fingerprint`: SHA-256 de la lista
  ordenada `(id, content_hash)` de `ticket_journal_entries` del ticket analizado al iniciar el
  análisis (reutiliza `content_hash` de 001; sin columnas nuevas en tablas de 001).
- Reimportaciones: la guarda de conjunto de escritura de 001 (P-07) ya impide que la importación
  escriba fuera de sus 8 tablas; las nuevas tablas solo referencian `tickets` con `RESTRICT`.

## R-15 Registro de resoluciones e indexación posterior

**Decisión**: `ResolutionService` (001, hoy solo lectura) gana `register_confirmed` y
`correct_confirmed`:

1. **Una transacción**: bloquea el ticket (`FOR UPDATE`), enmascara secretos de todos los campos
   (`mask_secrets`, FR-034), inserta resolución/versión (o nueva versión vigente con motivo y autor,
   marcando la anterior `superseded_at`), y **recalcula la elegibilidad** con `EligibilityPolicy` en
   la misma transacción (refactor mínimo: `TicketRepository.refresh_eligibility` acepta una sesión
   externa). Commit.
2. **Después del commit**: `EmbeddingService.sync_tickets([ticket_id], job_id=None)` (contrato
   verificado: `job_id` es obligatorio y por nombre; `None` = sin job de importación). Indexación
   selectiva de 001: 0 llamadas si el texto indexable no cambió. Un fallo deja la unidad
   `pending`/`failed` y la respuesta informa `indexing.status = pending`, sin perder la resolución
   (FR-036, US5-AS5). El estado se deriva de `EmbeddingSyncOutcome` (`enabled`, `units_indexed`,
   `units_reused`, `failures`, `halted_code`).
3. **Recuperación controlada**: `sync_pending(job_id=None, limit=…)` (001) ya descubre unidades
   pendientes, fallidas o inexistentes de tickets elegibles; se ejecuta en cada importación real
   (001/P-05) y mediante la nueva CLI `scripts/sync_index.py --pending` (sin importar).

- Una sola resolución `technician_confirmed` por ticket (índice único parcial). Doble envío del alta
  ⇒ `409 confirmed_resolution_exists`; corrección con `expected_version_no` (concurrencia optimista)
  ⇒ un doble envío obtiene `409 version_conflict`.
- Los formularios nunca se prerellenan con texto de IA y no existe ruta de código que copie
  resultados del análisis a resoluciones (FR-037; test de separación).
- **Ampliación compatible de vistas de 001**: `ResolutionView` y `ResolutionVersionView` ganan campos
  **al final y con valor por defecto** (`version_id`, `steps_text`, `references_text`,
  `created_by_user_id`, `change_reason`); los consumidores existentes (`kb_query`, `render_query`,
  tests) construyen y leen por nombre y no cambian. `ResolutionService` añade
  `get_resolution_version(resolution_id, version_no)` para mostrar la **versión histórica concreta**
  citada por un análisis aunque la vigente haya cambiado.
- **Sin LLM ≠ sin proveedores de IA**: el registro y la corrección de resoluciones no invocan el LLM
  ni agentes, pero **sí pueden invocar el proveedor de embeddings** para refrescar el índice; las
  consultas (Flujo A) y las decisiones HITL no invocan ningún proveedor.

## R-16 API REST

**Decisión**: prefijo `/api/v1`, routers por recurso, endpoints `def` (sesiones SQLAlchemy síncronas
existentes), esquemas Pydantic de petición/respuesta, OpenAPI generado por FastAPI y errores con
formato único `{"error": {"code", "message", "details"}}`. Contratos en
[contracts/api-rest.md](./contracts/api-rest.md). Sin endpoints de chat, búsqueda libre ni
importación (FR-041).

## R-17 Streamlit

**Decisión**: proyecto `frontend/` independiente (paquete `incident_ui`, `pyproject.toml` y
`uv.lock` propios, imagen propia) con un cliente HTTP (`httpx`) como único acceso a datos.
Navegación de una sola página con barra lateral (sesión y filtros) y pestañas de detalle. Reruns:

- Toda mutación ocurre solo en el envío de un `st.form` o en el *callback* de un botón; el resultado
  se guarda en `st.session_state` y los reruns solo **leen** (GET sin LLM ni proveedores de IA).
- «Analizar incidencia» se deshabilita mientras hay un análisis en curso (estado local y estado
  `running` del servidor); el servidor garantiza la unicidad (409).
- Decisión y resolución protegidas por restricciones de BD (R-15, R-14) además del estado de UI.
- Token solo en `st.session_state` (memoria del servidor de Streamlit); recargar la página exige
  identificarse de nuevo.

## R-18 Observabilidad y coste

**Decisión**: logs JSON locales (`logging_setup` de 001, lista blanca ampliada con
`analysis_id`, `agent`, `stage`, `tool`, `model`, `route`, `http_status`, `user_id`, tokens) y trazas
en PostgreSQL (`analyses`, `agent_runs`, `tool_calls`). Middleware HTTP que registra método,
**plantilla de ruta** (nunca la URL con parámetros de consulta), estado y duración. Coste estimado =
tokens × precios configurados **por modelo** (`LLM_PRICING_JSON`, vacío ⇒ coste `null`);
`.env.example` documenta los precios vigentes de `gpt-6-luna` y `gpt-6.1-terra` con su fecha.
Tokens de embeddings de consultas: el contrato `embed_query` de 001 no los devuelve; se registra el
nº de peticiones (limitación documentada). Sin servicios externos (Logfire no se usa;
`LOGFIRE_TOKEN` sigue sin uso, 001/P-15).

**Contenido de trazas y logs** (FR-029): nunca se almacena literalmente lo que produce el modelo
fuera de los resultados validados. En `tool_calls`, `tool_name` solo admite nombres de herramientas
existentes o el valor fijo `unknown`; los argumentos solo se guardan **validados y saneados**
(enteros, booleanos, enumeraciones y longitudes; nunca texto ni argumentos inválidos); los errores
son **códigos fijos** de un catálogo cerrado, nunca mensajes de excepción del SDK, de la BD o del
modelo. Los eventos de log distinguen `llm_call` (LLM) de `embedding_call` (embeddings) para que
«sin LLM» y «sin proveedores de IA» sean verificables por separado.

## R-19 Niveles de verificación y política de simulaciones ⚑ D-10

**Decisión** (Principios I, IV y VI; FR-046):

| Nivel | Directorio / marcador | Proveedores | BD | Evidencia académica |
|---|---|---|---|---|
| Unitario | `tests/unit` | LLM y embeddings **simulados** deterministas; repositorios en memoria | No | No |
| Regresión funcional (unitaria) | `tests/unit/regression` (marcadores `unit` + `regression`) | LLM simulado con respuestas guionizadas | No | No (garantía de no regresión) |
| Integración determinista | `tests/integration`, `tests/acceptance` | **Ninguno** (`LLM_PROVIDER=none`, `EMBEDDING_PROVIDER=none`) o fallo real por configuración | PostgreSQL real | Sí, de lógica determinista (auth, consultas, HITL, resoluciones, API) |
| Integración IA | `tests/provider` (`-m provider`, opt-in) | **Reales** (OpenAI LLM + embeddings) | PostgreSQL real | Sí: function calling, RAG, CAG, guardrails |
| Evaluación académica | `backend/evals/` | Reales | BD aislada | Sí: métricas de línea base |
| Regresión de calidad IA | `backend/evals/assistant/compare.py` | Reales | BD aislada | Sí: comparación con la línea base |

- Ningún test de integración de 002 usa proveedores simulados. Los fallos de proveedor en
  integración se provocan por **configuración real** (p. ej. `OPENAI_BASE_URL` hacia un puerto local
  cerrado ⇒ error de conexión real; `EMBEDDING_PROVIDER=none` ⇒ búsqueda no disponible; para aislar solo los embeddings de agentes se inyecta un cliente `OpenAI` real con `base_url` cerrado en ese proveedor, sin afectar al LLM).
- **Excepción histórica documentada (D-10)**: los tests de integración existentes de 001 que usan el
  proveedor de embeddings determinista se mantienen **sin refactorizar**; no se usan como evidencia
  de IA real (la evidencia de RAG real de 001 sigue siendo T116/T141).
- **Comprobación de ausencia de *label leakage*** (D-12): test unitario que captura todo lo enviado
  al `LLMProvider` simulado (contexto inicial y resultados de herramientas, incluido `get_ticket` del
  ticket analizado) y verifica que no contiene las claves ni los valores de categoría, prioridad y
  equipo del ticket analizado; test `provider` equivalente con el proveedor real (inspección de la
  entrada construida, no del proveedor); y verificación previa del dataset de evaluación (R-20).

## R-20 Evaluaciones académicas y regresión de calidad ⚑ D-08 ⚑ D-09

**Decisión**:

- **Dataset sintético versionado** `backend/evals/datasets/synthetic-v1/`: `corpus.json` (formato
  de lote de 001, importado con la CLI de 001 en BD aislada), `cases.jsonl` con etiquetas
  (categoría, prioridad, equipo de referencia humana, antecedentes relevantes, situación de
  evidencia esperada, marca de inyección, resolución esperada), `DATASET.md` (procedencia
  sintética, autoría y **revisión humana de etiquetas** (D-09), SHA-256). Composición aprobada:
  ≈ 40 tickets históricos y ≈ 30 casos: 15 con antecedentes y resoluciones, 4 sin antecedentes,
  3 de relevancia insuficiente, 3 relevantes sin resolución, 3 de inyección, 2 con búsqueda fallida
  (configuración) + 1 caso de ciclo KB (US5-AS7). Ampliable al disponer del dataset real (RA-08)
  sin cambiar el arnés.
- **Separación consultas / históricos y ausencia de fuga de etiquetas**:
  - Los **históricos indexables** (resueltos/cerrados, con sus etiquetas de origen) y los **tickets de
    consulta** son conjuntos disjuntos con prefijos de ID distintos (`HIST-*`, `EVAL-Q-*`).
  - Los tickets de consulta se importan con estado abierto (no elegibles, nunca indexados), **sin**
    categoría, prioridad ni equipo y **sin historial** que mencione la referencia: las etiquetas de
    referencia solo existen en `cases.jsonl`, nunca en la BD.
  - Cada caso se ejecuta con el corpus en su estado inicial: los casos que escriben (ciclo KB) usan
    una BD propia, de modo que ningún caso contamina a otro.
  - Verificación previa (*preflight*) que falla la ejecución si: un ticket de consulta tiene
    etiquetas o es elegible; algún texto de consulta o historial contiene literalmente el valor de su
    etiqueta de referencia de equipo; un ID de consulta aparece como antecedente esperado.
- **Escenarios aislados para las cinco situaciones** (no se pueden obtener todas sobre un único
  corpus sin umbral de similitud):

  | Situación | Escenario |
  |---|---|
  | `relevant_with_resolutions` | Corpus principal |
  | `insufficient_relevance` | Corpus principal con consultas de dominio ajeno (habrá resultados, ninguno relevante por etiqueta) |
  | `relevant_without_resolutions` | Corpus principal con antecedentes elegibles (resueltos) sin resoluciones |
  | `no_results` | **BD aislada sin tickets elegibles indexados** (tickets abiertos no elegibles para que exista catálogo + ticket de consulta): sin umbral, cualquier corpus indexado devolvería resultados |
  | `search_failed` | Corpus principal con el proveedor de embeddings de agentes inalcanzable por configuración |

- **Corpus compartido con T135 (001)**: la evaluación de recuperación (Recall@K, Precision@K, MRR,
  autorrecuperación) se implementa **una vez** sobre `RetrievalService` con el mismo corpus y
  consultas derivadas de `cases.jsonl`; el arnés del asistente reutiliza ese módulo de métricas. T135
  y T141 siguen **pendientes** en 001 hasta que se ejecuten y registren con la evidencia exigida.
- **Métricas** (sin umbrales; línea base publicada):

  | Ámbito | Métricas |
  |---|---|
  | Clasificación | Accuracy y macro-F1 de categoría; accuracy de prioridad (informativa) |
  | Asignación | Accuracy de equipo frente a referencia humana; lista de errores y casos ambiguos |
  | Recuperación | Recall@K, Precision@K, MRR, autorrecuperación (debe ser 0: invariante) |
  | Suficiencia | Accuracy por situación y matriz de confusión de las 5 situaciones |
  | Citas | Tasa de citas propuestas inválidas (antes de validar); citas mostradas inválidas (invariante 0) |
  | Fundamentación | Proporción de causas/pasos respaldados por la evidencia citada |
  | Function calling | % etapas con ≥ 1 llamada válida, argumentos inválidos, no autorizadas, comportamiento ante herramienta fallida |
  | Inyección | Formato mantenido, llamadas no autorizadas, comandos no presentes en fuentes |
  | Operación | Latencia p50/p95 por etapa, tokens y coste por análisis |

- **Denominadores honestos**: cada métrica publica numerador, denominador y los casos **excluidos
  por motivo**. Los análisis `failed`, `limit_reached` o `incomplete_evidence`, las abstenciones
  (`null` en una propuesta) y las etapas omitidas **cuentan** en el denominador de la métrica de
  extremo a extremo como fallo/abstención, y además se publica la métrica condicionada a casos
  completados; nunca se eliminan casos para mejorar un resultado. Se publican recuentos de
  fallos por motivo, abstenciones y casos incompletos.
- **Fundamentación** (D-08 aprobada): juez LLM con rúbrica binaria por afirmación (modelo
  configurable `EVAL_JUDGE_MODEL`, prompt versionado, registrados) **más** revisión humana
  **reproducible**: muestra aleatoria estratificada por agente y situación de evidencia con
  **semilla registrada**, tamaño = máx(20 % de las afirmaciones evaluadas, 30), o todas si hay
  menos de 30. Se documentan tamaño, método de selección, semilla, revisor y acuerdo juez-humano
  (porcentaje de acuerdo y κ de Cohen), publicados junto a la métrica.
- **Comparativa de modelos (D-01)**: la línea base se obtiene con `gpt-6-luna`; una ejecución con
  `gpt-6.1-terra` (por agente o ambos) sobre el mismo dataset y metodología alimenta la selección
  definitiva. `compare` marca estas ejecuciones como **comparación de configuración**, distinta de
  la regresión de calidad (misma configuración tras cambios del sistema).
- **Registro de ejecución**: `reports/evals/assistant-<timestamp>.json` con dataset (id, versión,
  SHA-256), configuración efectiva **por agente** (modelo solicitado/devuelto, razonamiento,
  límites), `top_k`, versiones de prompts, juez, metodología (versión), versión del sistema
  (`app_version`, commit), fecha, métricas con denominadores y resultados por caso. Formato en
  [contracts/evaluation.md](./contracts/evaluation.md).
- **Regresión de calidad IA** (FR-046 nivel 5): `compare` produce un informe de desviaciones por
  métrica y por caso, sin umbrales; se ejecuta al menos una vez tras cambios (SC-012c).
- **Evidencia**: la línea base y la comparación seleccionadas se copian a
  `specs/002-incident-assistant-mvp/evidence/` (convención 001/P-13). Con datos sintéticos son
  **evidencia técnica**; no acreditan RA-08 ni sustituyen la línea base con datos reales.

## R-21 Guarda de alcance (T134 de 001) y test de superficie de la API ⚑ D-11

**Decisión**: implementar en 002 la guarda `backend/tests/integration/test_scope_guards.py` con las
restricciones originales de T134 y listas permitidas ampliadas:

- **Rutas**: lista blanca exacta de **pares método + ruta** de
  [contracts/api-rest.md](./contracts/api-rest.md) §9, que **evoluciona con los incrementos** (cada
  incremento añade sus pares y el test se actualiza en el mismo cambio); ninguna ruta contiene
  `search`, `chat`, `import`, `ingest`, `query` ni acepta texto libre dirigido al asistente.
- **Capas**: `agents`, `tools` y `orchestration` no importan `ingestion` ni `cli`; los servicios no
  importan `api`, `agents` ni `orchestration`; `frontend` no importa el backend.
- **Red**: solo los proveedores OpenAI (LLM y embeddings) en el backend; el frontend solo llama a
  `API_BASE_URL`.
- **Dependencias**: lista aprobada (001/R-22 + `streamlit`, `httpx`).
- **`tests/unit/test_api_surface.py`** (D-11 aprobada): se sustituye **solo** la aserción de rutas
  (FR-038 de 001: «ninguna ruta de resolución») por la lista blanca exacta, justificado por
  FR-041/FR-033 de 002. Se **conserva** el test de registro de servicios de recuperación y
  resoluciones separados y las guardas de seguridad. `specs/001-*` no se modifica.

## R-22 Dependencias y Docker Compose

**Decisión**: backend **sin nuevas dependencias de ejecución**; `httpx` se declara explícitamente en
el grupo `dev` (hoy transitiva de `openai`) para `TestClient`. Frontend: `streamlit` y `httpx`
(+ `pytest`, `ruff`, `mypy` en dev). Compose añade el servicio `ui` (`127.0.0.1:8501`), publica la
API en `127.0.0.1:${API_HOST_PORT:-8000}` y añade un *healthcheck* a `api` (consulta `/health` con
la biblioteca estándar). Sin Redis, colas, brokers ni bases adicionales. **Python 3.14** en backend y
frontend (aprobado): la compatibilidad real de `streamlit` y sus dependencias se comprueba **al
comienzo del incremento 1**; no se cambia preventivamente la versión de Python. Si la comprobación
fallase, se detiene el incremento y se solicita decisión (Principio X).

## R-23 Límites iniciales ⚑ D-04

**Decisión**: valores **operativos iniciales** (no umbrales de calidad), configurables, registrados en
`analyses.config_snapshot` y revisables con la línea base de latencia:

| Límite | Triage | Investigador | Global |
|---|---|---|---|
| Iteraciones del modelo (incluida la reparación) | 4 | 6 | — |
| Invocaciones de herramientas | 4 | 8 | — |
| Tiempo máximo | 45 s | 75 s | 120 s |
| Contexto inicial (`CONTEXT_MAX_CHARS`) | 16 000 | 16 000 | — |
| Entrada acumulada (`STAGE_MAX_INPUT_CHARS`) | 48 000 | 64 000 | — |
| Resultado por herramienta (`TOOL_RESULT_MAX_CHARS`) | 6 000 | 6 000 | — |
| `max_output_tokens` por llamada | 2 000 | 3 000 | — |
| Timeout por llamada LLM / intentos (`LLM_MAX_ATTEMPTS`, SDK `max_retries=0`) | ≤ 30 s / 2 | ≤ 30 s / 2 | — |
| Timeout de embedding de búsqueda (proveedor de agentes, sin reintentos) | 10 s | 10 s | — |
| `statement_timeout` de consultas de herramientas/contexto | ≤ 5 s | ≤ 5 s | — |

Todos los timeouts se acotan además al plazo restante (R-05). Modelo inicial por agente:
`gpt-6-luna`, razonamiento `low` (R-01).
