# Contract — Configuración por variables de entorno (ampliación de 001)

**Requisitos**: FR-001, FR-009, FR-042, FR-044, FR-045, FR-048 · Constitution V · RA-06

Se mantienen sin cambios todas las variables de
[001 configuration.md](../../001-ticket-import-indexing/contracts/configuration.md), incluidas las de
embeddings (proveedor, modelo, timeout y reintentos de la importación). Se añaden las
siguientes (cargadas por `Settings` con `pydantic-settings`; `.env` no versionado; `.env.example`
se amplía **sin secretos**) y cada una se propaga además al `environment` de `docker-compose.yml` de los servicios que la usan (`${VAR:-}`; `OPENAI_API_KEY` no se declara en `test` ni `ui-test`: opt-in con `-e`). Los valores de límites son **operativos iniciales** (research R-23),
no umbrales de calidad, y se registran en `analyses.config_snapshot`.

## Backend (`api`, `test`)

| Variable | Defecto | Descripción |
|---|---|---|
| `LLM_PROVIDER` | `openai` | `openai` \| `none` (`none` ⇒ `POST …/analyze` responde `503 llm_not_configured`). |
| `TRIAGE_LLM_MODEL` / `INVESTIGATOR_LLM_MODEL` | `gpt-6-luna` / `gpt-6-luna` | Modelo de la Responses API **por agente** (D-01). Alternativa comparativa: `gpt-6.1-terra`. Se usa `OPENAI_API_KEY` de 001. |
| `TRIAGE_LLM_REASONING_EFFORT` / `INVESTIGATOR_LLM_REASONING_EFFORT` | `low` / `low` | `none` \| `low` \| `medium` \| `high`, por agente. |
| `LLM_TIMEOUT_SECONDS` | `30` | Timeout máximo por intento (se reduce al plazo restante). |
| `LLM_MAX_ATTEMPTS` | `2` | Intentos explícitos del `AgentRunner` ante errores transitorios; el SDK se usa con `max_retries=0`. Cada intento se traza. |
| `LLM_PRICING_JSON` | vacío | Precios USD/MTok **por modelo**: `{"gpt-6-luna": {"input": 0.1, "cached_input": 0.01, "output": 0.5}, …}`; modelo sin precio ⇒ coste `null`. |
| `TRIAGE_MAX_ITERATIONS` / `INVESTIGATOR_MAX_ITERATIONS` | `4` / `12` | Iteraciones del modelo por etapa (incluida la reparación). |
| `TRIAGE_MAX_TOOL_CALLS` / `INVESTIGATOR_MAX_TOOL_CALLS` | `4` / `14` | Invocaciones de herramientas por etapa. |
| `TRIAGE_TIMEOUT_SECONDS` / `INVESTIGATOR_TIMEOUT_SECONDS` | `45` / `75` | Plazo por etapa. |
| `TRIAGE_MAX_OUTPUT_TOKENS` / `INVESTIGATOR_MAX_OUTPUT_TOKENS` | `2000` / `3000` | Por llamada. |
| `ANALYSIS_TIMEOUT_SECONDS` | `120` | Plazo global del análisis. |
| `ANALYSIS_STALE_GRACE_SECONDS` | `30` | Margen para declarar `interrupted` un análisis `running`. |
| `CONTEXT_MAX_CHARS` | `16000` | Presupuesto de la entrada inicial por etapa. |
| `TRIAGE_STAGE_MAX_INPUT_CHARS` / `INVESTIGATOR_STAGE_MAX_INPUT_CHARS` | `48000` / `64000` | Entrada acumulada máxima de la etapa. |
| `TOOL_RESULT_MAX_CHARS` | `6000` | Tamaño máximo de un resultado de herramienta (truncado por elementos completos). |
| `AGENT_SEARCH_MAX_TOP_K` | `10` | Máximo `top_k` de la herramienta; debe cumplir `AGENT_SEARCH_MAX_TOP_K + 1 ≤ SEARCH_MAX_TOP_K`. Defecto de la herramienta: `SEARCH_DEFAULT_TOP_K` (5). |
| `AGENT_EMBEDDING_TIMEOUT_SECONDS` | `10` | Timeout del proveedor de embeddings **dedicado a agentes** (sin reintentos). No altera `EMBEDDING_TIMEOUT_SECONDS` / `EMBEDDING_MAX_RETRIES` de la importación. |
| `TOOL_DB_TIMEOUT_SECONDS` | `5` | `statement_timeout` máximo de las consultas de herramientas y contexto (se reduce al plazo restante). |
| `AUTH_SESSION_TTL_MINUTES` | `480` | Caducidad fija de la sesión. |
| `AUTH_SCRYPT_N` / `AUTH_SCRYPT_R` / `AUTH_SCRYPT_P` | `131072` / `8` / `1` | Parámetros de `scrypt` para nuevos *hashes* (OWASP); `maxmem` se calcula con margen (256 MiB con los valores por defecto). Los *hashes* existentes se verifican con sus propios parámetros. |
| `EVAL_JUDGE_MODEL` | `gpt-6.1-terra` | Modelo del juez de fundamentación (solo evaluación; registrado en cada ejecución). |
| `API_HOST_PORT` | `8000` | Puerto publicado en `127.0.0.1` (Compose). |

Validación al arrancar: límites > 0; plazos de etapa ≤ plazo global; `AGENT_SEARCH_MAX_TOP_K + 1 ≤
SEARCH_MAX_TOP_K`; `AGENT_EMBEDDING_TIMEOUT_SECONDS` y `TOOL_DB_TIMEOUT_SECONDS` < plazos de etapa;
`AUTH_SCRYPT_N` potencia de 2 ≥ 2¹⁷; `LLM_PRICING_JSON` con formato válido; `LLM_PROVIDER=openai`
sin `OPENAI_API_KEY` ⇒ el análisis responde `503` con código explícito (la API arranca para las
operaciones sin LLM). Ningún valor secreto se registra.

`.env.example` documenta en `LLM_PRICING_JSON` los precios vigentes consultados el 2026-12-02:
`gpt-6-luna` 0,1 / 0,01 / 0,5 y `gpt-6.1-terra` 1 / 0,05 / 5 USD por MTok (entrada / entrada
cacheada / salida), para que el coste estimado sea explícito y revisable.

## Frontend (`ui`)

| Variable | Defecto | Descripción |
|---|---|---|
| `API_BASE_URL` | `http://api:8000` | Única dirección a la que llama Streamlit. |
| `UI_ANALYZE_TIMEOUT_SECONDS` | `150` | Timeout HTTP de «Analizar incidencia» (≥ plazo global + margen). |
| `UI_REQUEST_TIMEOUT_SECONDS` | `15` | Timeout del resto de peticiones. |
| `UI_HOST_PORT` | `8501` | Puerto publicado en `127.0.0.1`. |

## Pruebas

| Variable | Uso |
|---|---|
| `OPENAI_BASE_URL` | Solo en pruebas de integración de fallos del **LLM**: apuntarla a un puerto local cerrado provoca un fallo **real** de conexión del proveedor (R-19). Las suites offline la fijan a un puerto cerrado y eliminan `OPENAI_API_KEY` para impedir llamadas reales accidentales (T016). Para aislar solo los embeddings de agentes (`search_failed`, evaluación `search_down`) se inyecta un cliente `OpenAI` real con `base_url` cerrado en ese proveedor (T017), no esta variable, que también cortaría el LLM. Nunca se define en `.env` de ejecución normal. |
