# Evidencias del grupo I2-C (T024–T027)

**Fecha**: 2026-12-04 · No sustituyen al checkpoint del incremento 2 (T032). Informes por ejecución en
`reports/inc2-c/` (ignorado por Git) y copiados aquí. Todo se ejecutó con Docker Compose y el código de
salida real se contrastó con JUnit. **No se ha hecho ninguna llamada a OpenAI.**

## Contenido

| Ruta | Contenido |
|---|---|
| `tdd-red/` | Fase roja de T024 (2 errores de recogida), T025 (1), T026 (4) y T027 (7 fallos: faltaban los golden) |
| `focused/` | Pruebas focalizadas del grupo (672 tests): `junit.xml`, `traceability.json` |
| `regression/` | `tests/unit` + `tests/integration` + `tests/acceptance` con `-m "not provider"` (1 853 tests): `junit.xml`, `traceability.json`. Es de hecho todo el backend offline; **no** sustituye a las dos ejecuciones comparadas de T032 |
| `static-checks.log` | `ruff check .`, `ruff format --check .`, `mypy` (strict) y `compose config --quiet`, con código de salida (todos 0) |
| `no-real-openai.txt` | `OPENAI_API_KEY` ausente en el servicio `test` (sin imprimir su valor) |
| `counts-after.txt` | BD de desarrollo intacta: 355 tickets, 7 779 entradas, 303 resoluciones/versiones, 355 documentos y chunks, 1 usuario, revisión `0002` (idéntica a I2-A/I2-B) |

## 1. Estado

T024, T025, T026 y T027 **implementadas, verificadas y marcadas `[X]`**. `validate_investigator` del
prompt es `ValidationService.validate_investigation` (nombre de tasks.md y del contrato).
Prerrequisitos comprobados: T001–T023 `[X]`; corrección de privacidad de I2-B documentada y cubierta por
`test_outbound_privacy.py` (en verde en la regresión).

## 2. Ficheros

**Nuevos (src)**: `agents/investigator.py`, `agents/prompts/investigator.md`,
`orchestration/{commands,detail,investigation_result,investigation_validation,orchestrator,repository}.py`.
**Modificados (src)**: `tools/{contracts,implementations,executor}.py`,
`orchestration/{audit,evidence_registry,run,validation}.py`, `agents/{runner,spec,triage}.py`,
`resolutions/{service,views}.py`, `domain/fingerprints.py`, `bootstrap.py`.
**Tests nuevos**: `unit/tools/test_get_ticket_resolutions.py`, `unit/agents/{test_investigator_spec,test_runner_validation_extensions}.py`,
`unit/orchestration/{test_validate_investigation,test_command_heuristic,test_orchestrator,test_label_leakage,test_analysis_scenarios}.py`,
`unit/{test_history_fingerprint,test_bootstrap_analysis}.py`, `unit/regression/test_analysis_golden.py` +
`fixtures/golden/analysis_detail_*.json` (6), `integration/{test_analysis_repository,test_resolutions_tool_real_services}.py`,
soporte `support/{analysis_scripts,memory_analysis_store,orchestrator_rig}.py` (y ampliaciones de
`fake_tool_services.py` y `tool_harness.py`).
**Fuera de alcance, sin tocar**: frontend, migraciones (0004/0005), pipeline de ingesta, specs/tasks de 001,
`prompts/` de la raíz, constitución.

## 3. Investigador y `get_ticket_resolutions`

`AgentSpec` con `get_ticket`, `get_ticket_history`, `search_similar_tickets`, `get_ticket_resolutions` (sin
`get_catalog`); `InvestigatorOutput` con `Citation` (ticket o resolución con versión exacta); prompt
versionado en el paquete. La herramienta delega en `ResolutionService.get_ticket_resolutions` (SQL, con
presupuesto `statement_timeout`), solo admite antecedentes **entregados al Investigador** (no el analizado,
no los entregados solo al Triage ni los omitidos por truncado ⇒ `rejected_out_of_scope`), distingue
`no_resolutions` de un fallo (`failed` con código fijo), protege y trunca por resoluciones completas y
registra en el `EvidenceRegistry` solo lo entregado (con `version_id` interno, que no viaja al modelo).
El Investigador recibe el Triage solo si está `completed` y validado, sin etiquetas originales.

## 4. Validación P1–P4 y situaciones

`validate_investigation` (puro salvo la comprobación de citas contra BD): P1 búsqueda ejecutada (rechazada ≠
ejecutada); P2 veredicto único por antecedente entregado (contradictorios ⇒ sin veredicto); P3 consulta
**ejecutada** `no_resolutions` de cada relevante (no consultada o fallida ⇒ pendiente); P4 un paso sobre un
relevante sin consulta se descarta (`resolution_lookup_missing`). Incumplir P1–P3 ⇒ una reparación con código
y IDs; si persiste ⇒ `failed`/`incomplete_evidence` con `evidence_situation = NULL`. Las cinco situaciones se
calculan solo con lo entregado/ejecutado (`search_failed` ≠ `no_results`; `insufficient_relevance` ≠
`relevant_without_resolutions`). Citas: a contenido entregado, ticket y versión exactos, ≠ analizado,
relevantes, y coherentes con la BD (versión, procedencia, estados). Pasos exigen cita a resolución;
`quoted_reference` literal de lo entregado de una fuente citada; heurística de comandos (limitaciones
documentadas en `commands.py`; no garantiza cobertura universal). Problemas de citas/referencias/comandos:
una reparación y luego descarte contabilizado en `validation_summary`; citar un irrelevante o un relevante sin
resoluciones consultadas se descarta sin reparación.

## 5. Procedencia sintética

Se conserva en todo el recorrido: `ResolutionView` → resultado de la herramienta (`provenance`,
`validation_status`, `source_validation_status`) → registro de evidencias → `analysis_sources`
(`provenance`/`validation_status` en columnas; `source_validation_status` **sin columna nueva**, recuperable por
`resolution_version_id` → `ticket_resolution_versions`, inmutable) → resultado validado (citas enriquecidas con la
procedencia verificada en BD y el `origin` derivado `technician_confirmed | imported | synthetic_unreviewed`; el
modelo no puede afirmar la procedencia) → `AnalysisDetail`. El prompt prohíbe presentar importadas como
confirmadas y sintéticas como aplicadas. No se modificó ningún dato de Mendeley.

**Discrepancia resuelta (aprobada el 2026-12-04, véase «Correcciones posteriores»)**: la regla de suficiencia
original no distinguía el origen. Ahora una `synthetic_unreviewed` no fundamenta pasos ni basta para
`relevant_with_resolutions`; la procedencia sigue visible (`origin`, `synthetic_resolutions_cited`).

## 6. Orquestación y fallos parciales

`AnalysisOrchestrator.analyze`: alta (token, huellas de ticket e historial, configuración por agente) →
Triage (validado y persistido **antes** de investigar) → Investigador (también si el Triage falla o agota
límites, sin su resultado; `skipped`/`insufficient_ticket_text` si el texto protegido solo son marcadores) →
estado global: ambas ⇒ `completed`; una ⇒ `partially_completed` (motivo de la otra); ninguna ⇒
`limit_reached` si hay `analysis_timeout`, si no `failed`. Fallo de BD ⇒ `failed`/`database_error`
conservando lo validado; error inesperado ⇒ `internal_error` y se relanza; `StaleExecution` aborta sin escribir
ni llamar al modelo. Sin endpoints ni recuperación al arrancar (T028).

## 7. Persistencia, transacciones y concurrencia

`AnalysisRepository` (nuevo) y ampliaciones de `AuditRepository`. Cada método es una transacción corta; toda
escritura usa `UPDATE … WHERE id AND execution_token AND status='running'` (o `INSERT … SELECT … RETURNING`, nunca
`rowcount`) y `FOR SHARE` en las fuentes: 0 filas ⇒ `StaleExecution`. Un `running` por ticket por el índice
parcial (`AnalysisInProgress` con el ID; probado con 6 hilos). Recuperación de caducados (`requested_at` +
`ANALYSIS_TIMEOUT + GRACE`) al crear y por barrido, conservando lo validado. `finish_analysis` cierra etapas
`running`. 21 combinaciones de escritura obsoleta (terminado/interrumpido/otro token) no cambian ni una fila
(instantánea completa de BD). Datos originales intactos; sin transacciones abiertas (`pg_stat_activity`). El
ticket analizado no puede ser fuente (`ValueError`).

## 8. Protección y trazabilidad

`test_label_leakage.py` serializa **toda** petición al proveedor: 0 etiquetas del ticket analizado (valores únicos y
claves), distinguiendo valores legítimos del catálogo y antecedentes; 0 secretos/PII ficticios (contexto,
herramientas, resumen del Triage reenviado al Investigador, argumentos del modelo). Las trazas persistidas no
contienen textos del ticket ni de resultados. No hay tablas nuevas.

## 9. Golden y regresión

6 golden de `AnalysisDetail` normalizado (completo, Triage caído, relevantes sin resoluciones, búsqueda fallida,
procedencia de resoluciones, límite global) y 16 escenarios estructurales (evidencia insuficiente, citas
inválidas, fuera de alcance, *prompt injection*, límites/plazos, fallos parciales, ticket solo leído). **No
acreditan agentes reales.** Regresión: 1 853 tests en verde.

## 10. Códigos de salida

focalizada 0 (672 tests, 0 fallos/errores/omitidos en JUnit); regresión 0 (1 853); Ruff, formato y mypy 0.

## 11–12. Sin llamadas reales a OpenAI

Ningún test usa `provider`; el servicio `test` no define `OPENAI_API_KEY` y `offline_api_guard` sigue activo.
`FakeLLMProvider`, `MemoryAnalysisStore` y demás dobles viven solo en `tests/support/` y se usan solo en unit;
las pruebas de persistencia/concurrencia usan PostgreSQL real sin dobles nuevos.

## 13. Riesgos, desviaciones y decisiones pendientes

1. ~~Decisión pendiente: suficiencia de sintéticas~~ — resuelta (véase «Correcciones posteriores»).
2. **Adaptaciones de tests existentes** (obsoletas por diseño al implementar T024): `test_contracts.py`
   («herramienta no implementada» ⇒ definición estricta) y `test_executor.py` («autorizada sin implementar» ⇒
   «sin servicio»). Solo ampliaciones de soporte en `fake_tool_services.py` y `tool_harness.py`.
3. **Extensiones compatibles del contrato** a aprobar: `source_validation_status` en el resultado de
   `get_ticket_resolutions`; citas validadas enriquecidas con procedencia y `origin`; `ValidationReport.detail`
   y `ValidationUnavailable`; `StageCounters.records/repairs` (la reparación única la consulta el validador);
   nuevos motivos `database_error` e `insufficient_ticket_text`; `ResolutionService` acepta
   `statement_budget` (opcional).
4. **FR-013 con la búsqueda caída**: una etapa completada exige ≥ 1 llamada `executed`; si la búsqueda falla, el
   Investigador debe usar otra herramienta (p. ej. `get_ticket`) o la etapa falla `tools_not_used`. A valorar en
   I2-D con el proveedor real.
5. ~~Límite de 10 veredictos~~ — resuelto (véase «Correcciones posteriores»).
6. Citas literales solo sobre extractos de búsqueda y textos de resoluciones entregados (no `get_ticket` de
   antecedentes). La heurística de comandos es conservadora y puede descartar pasos legítimos; no garantiza
   ausencia universal de comandos.
7. Fase roja: no se guardó una roja separada para el módulo `commands.py` (escrito junto a sus tests), el cableado
   (`test_bootstrap_analysis`), las extensiones del `AgentRunner` ni el test de integración de la herramienta.
8. Compatibilidad del esquema estricto y de la unión `Citation` (`anyOf`) con el proveedor real: sin verificar (I2-D).
9. La BD de desarrollo sigue en `0002`: el análisis real requiere aplicar 0003 (`docker compose build migrate api ui`).

## Correcciones posteriores (aprobadas el 2026-12-04)

**1. Resoluciones sintéticas (R-08 modificada, sin estados, tablas ni migraciones).** `_lookup_state` añade
`synthetic` (consulta ejecutada, resoluciones entregadas, todas `synthetic_unreviewed`): cuenta como consultada
(P3/P4 intactos; una consulta fallida sigue siendo `pending`) pero no como `found`. Relevantes solo con sintéticas
⇒ `relevant_without_resolutions`, 0 pasos, explicación del modelo obligatoria + aviso fijo «Existen resoluciones
sintéticas sin revisar, pero no evidencia histórica utilizable.». Procedencias mixtas ⇒ solo las no sintéticas
fundamentan pasos: un paso que cita una sintética (sola o junto a otra) es `synthetic_not_usable` (una reparación y
descarte); las causas pueden citarla con su `origin` visible. Contadores: `synthetic_not_usable`,
`synthetic_only_precedents`, `synthetic_resolutions_cited`. Actualizados: research R-08 (tabla y viñeta),
agents-and-tools §3 (`source_validation_status` en el resultado), §5 reglas 2 y 4, prompt del Investigador y el
mensaje de reparación.

**2. Tope acumulado de 10 antecedentes distintos** (`MAX_DELIVERED_PRECEDENTS` en `tools/contracts.py`, solo
Investigador; el Triage no cambia). `ToolExecutor._cap_precedents` se aplica **antes** de proteger y truncar, sobre
el cupo ya entregado en la etapa: los ya entregados (repetidos o de caché) pasan sin gastar cupo, los nuevos solo
hasta 10; los omitidos quedan recuperados y no entregados (fuera de alcance, no citables, sin fila en
`analysis_sources`) y el resultado sigue siendo `status: results` con `truncated: true` (nunca `no_results`, aunque
todo se omita). El prompt lo indica. Con el tope, P2 siempre es alcanzable.

**Pruebas**: `tests/unit/tools/test_precedent_cap.py` (7: sucesivas distintas, caché, repetidos mezclados, todo
omitido, cupo progresivo, Triage sin tope y aislamiento, alcance/fuentes); `test_validate_investigation.py` (7 nuevas
de sintéticas: solo sintéticas, explicación obligatoria, consulta fallida ⇒ pendiente, mixtas, causa con origen
visible, contadores; 2 existentes adaptadas porque citaban una sintética en un paso); `test_analysis_scenarios.py`
(1 adaptada, 1 nueva de extremo a extremo).

**Golden**: solo cambia `analysis_detail_resolution_provenance.json` (−19/+9 líneas): la resolución sintética deja
de fundamentar un paso y pasa a citarse en una causa (`Causa sintética`, `origin: synthetic_unreviewed`); los pasos
confirmado e importado y el resto no cambian. Los otros 5 golden son idénticos.

**Verificación** (`correcciones/`, `static-checks-correcciones.log`): 534 tests afectados (unit tools/agents/
orchestration/regression/bootstrap + integración del repositorio y de herramientas) con 0 fallos; Ruff, formato y
mypy con código 0. No se repitió la regresión completa (1 853 en verde antes de estas correcciones; T032 la repite).
Sin OpenAI, sin tocar Mendeley, sin commit.

**Riesgos**: (a) la heurística de aviso fijo es texto añadido por la aplicación, no generado; (b) un modelo que
fundamente pasos solo en sintéticas gastará la reparación y perderá esos pasos (conservador); (c) con el tope, un
antecedente relevante omitido por cupo no puede recuperarse en esa etapa: depende de la calidad del orden por
similitud; (d) el comportamiento real del modelo ante `truncated: true` y el aviso sigue sin verificarse (I2-D).

## 14. ¿Podemos comenzar I2-D?

Sí, con las dos correcciones aplicadas y las extensiones del punto 3 aprobadas.
