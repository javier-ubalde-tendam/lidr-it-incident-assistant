# Evidencias del grupo I2-B (T018–T022 y `FakeLLMProvider` aplazado de T016)

**Fecha**: 2026-12-03 · No sustituyen al checkpoint del incremento 2 (T032). Los informes de cada
ejecución se conservan por separado (`REPORTS_DIR`) y también en `reports/inc2-b/` (ignorado por
Git). Todas las ejecuciones se hicieron con Docker Compose y el código de salida real se contrastó
con JUnit. **No se ha realizado ninguna llamada a OpenAI** (véase «Sin llamadas reales»).

## Contenido

| Ruta | Contenido |
|---|---|
| `tdd-red/` | Fase roja de T018 (5 errores de recogida), T020 (2), T021 (1) y T022 (3): los módulos probados no existían. **No hay roja de T019** (véase «Limitaciones de la fase roja»). `junit-privacy-red.xml`: roja de la corrección de privacidad (2 errores de recogida) |
| `focused/` | Pruebas focalizadas de T018–T022 y del cableado **previas a la corrección de privacidad** (354 tests): `junit.xml`, `traceability.json` |
| `fix-privacidad/` | Pruebas afectadas tras la corrección de privacidad (410 tests: unit de `tickets`, `tools`, `agents`, `retrieval`, `orchestration`, `llm`, cableado, integración de herramientas/ejecutor/auditoría y servicios de tickets y catálogo): `junit.xml`, `traceability.json` |
| `regression/` | Regresión de los componentes afectados, **repetida tras la corrección** (1 462 tests: todo `tests/unit`, migraciones 0002/0003, consulta de tickets, catálogo, recuperación, resoluciones, `statement_timeout`, proveedor de embeddings de agentes, guardas de alcance/escritura/procedencia, protección de datos, API, aceptación US1/US3/US4/US5 e integración de herramientas). **No** es la suite completa, reservada para T032 |
| `static-checks.log` | `ruff check .`, `ruff format --check .`, `mypy` (strict) de todo el backend y `docker compose --profile test config --quiet`, con su código de salida |
| `no-real-openai.txt` | Comprobación de que el servicio `test` no tiene `OPENAI_API_KEY` (sin imprimir su valor) |
| `counts-after.txt` | Recuentos de la BD de desarrollo al terminar: idénticos a `inc2-a/counts-after.txt` (355 tickets, 303 resoluciones, 355 índices, revisión `0002`) |

## Comandos ejecutados

```powershell
# Focalizadas (exit 0; JUnit: 354 tests, 0 fallos, 0 errores, 0 omitidos)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2-b/focused `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc2-b/focused/junit.xml" test pytest `
  tests/unit/llm tests/unit/tools tests/unit/agents tests/unit/retrieval tests/unit/orchestration `
  tests/unit/test_bootstrap_agents.py tests/integration/test_tools_real_services.py `
  tests/integration/test_tool_executor_real_services.py tests/integration/test_audit_repository.py -q
# Regresión de componentes afectados (exit 0; JUnit: 1 462 tests tras la corrección de privacidad)
docker compose --profile test run --rm --build -e REPORTS_DIR=/reports/inc2-b/regression `
  -e PYTEST_ADDOPTS="--junitxml=/reports/inc2-b/regression/junit.xml" test pytest tests/unit <integración y aceptación de 001/I2-A> -q -m "not provider"
# Calidad estática (exit 0)
docker compose --profile test run --rm test ruff check . ; ruff format --check . ; mypy
```

Tests nuevos por fichero (focalizada): `tests/unit/tools` (contratos 24, implementaciones 18,
`ToolExecutor` 46), `tests/unit/orchestration` (`EvidenceRegistry` 10, `ContextService` 15,
`validate_triage` 18), `tests/unit/agents` (prompts 14, `AgentRunner` 42, spec del Triage 23, etapa
completa del Triage 10), `tests/unit/llm` (esquema estricto 6, `FakeLLMProvider` 6),
`tests/unit/retrieval` (presupuesto SQL 4), `tests/unit/test_bootstrap_agents.py` (7);
integración con PostgreSQL real: `test_tools_real_services.py` (14), `test_tool_executor_real_services.py`
(7), `test_audit_repository.py` (13).

## Cambios en pruebas existentes

**Ninguno.** No se ha modificado ni borrado ningún test ni fixture existente (`git status` solo
muestra ficheros nuevos de test). Los servicios de 001 que ganan un parámetro opcional
(`RetrievalService.search`, `CatalogService.current`) conservan su comportamiento: sus pruebas de
001 y de I2-A siguen en verde sin cambios.

## Sin llamadas reales a OpenAI

- Ninguna prueba del grupo usa el marcador `provider` ni se ejecutó `-m provider`.
- El servicio `test` no define `OPENAI_API_KEY` (`no-real-openai.txt`) y la fixture *autouse*
  `offline_api_guard` (T016) elimina la clave y fija `OPENAI_BASE_URL` a un puerto cerrado.
- Los únicos intentos de red son contra `127.0.0.1` en puertos cerrados (fallo real del proveedor
  de embeddings de agentes, patrón de T017) y no salen de la máquina.
- `FakeLLMProvider` solo existe en `tests/support/`, no es seleccionable por configuración, la
  factoría del producto nunca lo devuelve y ningún módulo de `src/` lo nombra (comprobado por test).

## Limitaciones de la fase roja

- **T018, T020, T021**: roja capturada antes de escribir el código probado.
- **T019**: los tests se escribieron antes que el código, pero **no se guardó una ejecución roja
  separada**: la primera ejecución se hizo con la implementación ya escrita. No se ha reconstruido
  una roja retrospectiva.
- **T022**: roja capturada con `orchestration/validation.py` ya escrito (los tests fallan en la
  recogida por la ausencia de `agents/triage.py`); `agents/spec.py` (creado con T020 por la firma de
  `ContextService.build`) ya existía.
- `FakeLLMProvider` (aplazado de T016) se creó antes de los tests del bucle, como estaba previsto, y
  tiene sus propios tests (`tests/unit/llm/test_fake_llm_provider.py`).

## Decisiones y desviaciones (para revisión del responsable)

1. **`top_k` opcional**: `search_similar_tickets` acepta `top_k: int | null` (obligatorio en el
   esquema estricto, `null` ⇒ valor por defecto de la herramienta, que configuration.md prevé) con
   máximo `AGENT_SEARCH_MAX_TOP_K`. El defecto es `min(SEARCH_DEFAULT_TOP_K, AGENT_SEARCH_MAX_TOP_K)`
   para que `top_k + 1` nunca supere `SEARCH_MAX_TOP_K`.
2. **Esquema estricto**: `llm/schema.py` hace obligatorias todas las propiedades, prohíbe adicionales
   y **elimina** `minLength/maxLength/minItems/maxItems/minimum/maximum/pattern/format/default/title`
   (el modo estricto del proveedor no los garantiza) y convierte `const` en `enum`; los rangos se
   revalidan con Pydantic al recibir argumentos y salida. **Compatibilidad con el proveedor real sin
   verificar**: queda para I2-D (no se llamó a OpenAI).
3. **Estados de etapa**: además de los motivos del contrato (`max_iterations`, `max_tool_calls`,
   `stage_timeout`, `context_budget`, `invalid_output`, `llm_unavailable`, `llm_rejected`) se usan
   `analysis_timeout` (plazo global agotado), `tools_not_used` (salida válida sin herramientas
   ejecutadas), `llm_not_configured` y `llm_error`. `ValidationReport.failure_reason` permite que el
   Investigador use `incomplete_evidence` (I2-C). `agent_runs.reason` no tiene `CHECK` (0003).
4. **`ValidationReport`** vive en `agents/spec.py` (el motor no importa la capa de orquestación) y
   `TriageValidation` (con `has_valid_team_proposal`) en `orchestration/validation.py`.
5. **Trazas persistentes (T019)**: `AuditRepository` implementa solo `tool_calls` y `analysis_sources`
   (guarda `execution_token` + `status='running'`, `INSERT … SELECT … RETURNING`: el `rowcount` de
   `INSERT … SELECT` no es fiable con psycopg). El alta del análisis y de `agent_runs` sigue siendo T026;
   los tests los siembran con el ORM.
6. **`ContextService`** soporta también la sección 5 (resultado validado del Triage para el
   Investigador) con una prueba, sin implementar el agente Investigador ni su prompt.
7. **Presupuesto SQL**: `StatementBudget` (callable que devuelve los segundos de la siguiente
   consulta) y `apply_statement_budget` en `db/session.py`; parámetro opcional `statement_budget` en
   `RetrievalService.search`, `CatalogService.current` y los métodos nuevos de `TicketQueryService`.
   Sin presupuesto no cambia nada (001 intacto).
8. **Cableado** (`bootstrap.py`): `agent_retrieval_service` (proveedor de embeddings de agentes
   perezoso), `llm_provider` (`None` con `LLM_PROVIDER=none`), `tool_executor`, `context_service`,
   `validation_service`, `audit_repository` y `agent_runner` (`None` sin LLM). Sin orquestador.
9. **Protección de datos**: ~~el `enum` del esquema de salida del Triage se construía sin pasar por
   `DataProtector`~~ — **corregido** (véase «Corrección de privacidad»). Limitación P-06 (nombres de
   personas) sin cambios y cubierta por un test.
10. **Dataset Mendeley**: no se ha tocado ni consultado (BD de desarrollo en revisión `0002`, recuentos
    idénticos). El catálogo de equipos vacío se prueba con catálogos sintéticos controlados.

## Corrección de privacidad (posterior a la revisión de I2-B)

Aprobado por el responsable el 2026-12-03: los valores del catálogo viajaban al proveedor dentro del
`enum` del JSON Schema de salida sin pasar por `DataProtector`. Corrección:

1. **Catálogo transmisible único**: `tickets/catalog.py::without_sensitive_values` **retira** (no
   enmascara, no crea alias) de las tres dimensiones todo valor que `anonymize_for_external`
   modificaría, recalcula `sha256` con los valores usados y cuenta `withheld_values`. Es idempotente
   y devuelve el mismo objeto si no hay nada que retirar. Se aplica en **todas** las vías:
   contexto CAG (`ContextService`), `get_catalog`, `triage_output_model` (esquema/`enum`) y
   `validate_triage`; por tanto un valor retirado nunca es válido y el agente propone `null` (con
   motivo) si una dimensión se queda sin valores. El recuento retirado se registra en el log
   `context_built` (`catalogo_omitidos`), sin texto.
2. **Continuación reenviada al modelo**: `AgentRunner` (nuevo parámetro `protector`) protege los
   argumentos de las llamadas y los mensajes que generó el propio modelo antes de reenviarlos; los
   elementos opacos (razonamiento cifrado) se reenvían intactos y un JSON sin datos sensibles se
   conserva byte a byte.
3. **`query_text` y texto del ticket**: ya se protegían en `RetrievalService` antes de
   `embed_query`; ahora hay pruebas que lo demuestran con un proveedor que registra el texto exacto.
4. **Instrucciones de confianza**: fuera del bloque; el único elemento de entrada es el JSON
   `{"DATOS_NO_CONFIABLES": …}` (prueba explícita en ambos sentidos).
5. **Petición completa**: `test_outbound_privacy.py` serializa toda la `LLMRequest` (instrucciones,
   elementos, continuación, definiciones de herramientas y esquema de salida) de una etapa completa
   del Triage con secretos y PII ficticios en ticket, historial, extractos, catálogo y argumentos del
   modelo, y comprueba que ninguno aparece; el Triage sigue completándose con valores seguros.
6. **Motivos de etapa**: `STAGE_REASONS` (`agents/spec.py`) es el conjunto de códigos fijos que usa el
   motor. Compatibles con los contratos: `agent_runs.reason` es `VARCHAR(64)` sin `CHECK` (migración
   0003 y `data-model` §2.4, que deja el catálogo abierto con «…»); `incomplete_evidence`,
   `max_iterations`, `max_tool_calls`, `stage_timeout`, `context_budget`, `invalid_output`,
   `llm_unavailable`, `llm_rejected` están en el contrato; `analysis_timeout` coincide con el
   `status_reason` global; `tools_not_used`, `llm_not_configured` y `llm_error` son añadidos
   documentados. Tests: longitud/formato, ausencia de `CHECK` y pertenencia de todos los motivos
   producidos por el motor.

**Adaptación de un test propio**: `test_executor.py::test_catalog_values_and_search_extracts_…` (T019)
afirmaba que un valor de catálogo sensible llegaba enmascarado; ahora afirma que se retira. Fuera de
eso no se modificó ningún test existente.

**Limitación documentada**: un valor de catálogo retirado no puede proponerse nunca (p. ej. un equipo
cuyo nombre contenga un correo): la dimensión queda en `null`. No hay mecanismo de alias aprobado.
Si un valor legítimo coincidiera con un patrón de secreto o PII se retiraría por prudencia.

## Riesgos y pendientes

- Verificar con el proveedor real (I2-D): esquema estricto sin rangos, `tool_choice` y
  `parallel_tool_calls=false` con el flujo completo, coste y latencia.
- `get_ticket_resolutions` no existe todavía (I2-C): el `ToolExecutor` devuelve `failed` /
  `tool_not_available` si un agente autorizado la pide y `tool_definitions` lanza `ValueError` si una
  `AgentSpec` la incluye.
- La migración 0003 sigue sin aplicarse a la BD de desarrollo (el servicio `migrate` la aplicará con
  `docker compose build migrate api ui` + `up`).
