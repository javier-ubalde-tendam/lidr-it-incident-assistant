# T055 — Regresión de calidad con juez con procedencia (synthetic-v2)

**Naturaleza**: evidencia **sintética** (no RA-08), una sola ejecución, un solo revisor. Es una comparación de regresión (`--comparison-kind regression`) frente a la línea base v2. **Solo cuenta para SC-012c si el responsable lo acepta**: el comparador marca «Acredita SC-012c: sí» únicamente porque difiere `system.git_commit`, pero el único cambio es el del **juez**, no el de los agentes. T055 queda **pendiente** en `tasks.md` hasta esa confirmación.

## Cambio evaluado
Motivo (T054/T056): el juez solo veía el texto de la evidencia y penalizaba la cláusula de procedencia que exige el prompt del Investigador. Cambio único: el juez recibe la procedencia persistida de cada evidencia citada (`origin`, `provenance`, `validation_status`, `source_validation_status`; `procedencia_evidencias`) y su prompt indica que la cláusula es correcta y no es una afirmación técnica a respaldar. Diff: `judge-change.diff`.

| | Línea base v2 | T055 |
|---|---|---|
| run_id | `18ec36f5…` | `7e3dc1e7706544fbaf2ce0b90a6fbf62` |
| Informe | `../assistant-20261209T091456Z.json` | `assistant-20261218T202703Z.json` |
| Prompt del juez | `8debd5606cf8` | `1c383b53db84` |
| Modelo / razonamiento del juez | gpt-6.1-terra / low | igual |
| Agentes | gpt-6-luna, low, prompts triage `68d40d992f9f` / investigator `61a5c916ff4b`, límites por defecto | igual |

**Árbol evaluado**: `--git-commit aea3c1f533ad48e7992e9d4df8f8748667cab6df` (HEAD, por decisión del responsable), pero el árbol incluía **cambios sin commit** del juez (`git diff HEAD -- backend`, sha256[:16] = `33c7ff79b8e54454`). El informe registra solo el HEAD; ese diff es lo que lo completa.

## Comando y verificación
`command.txt` (exit real 0, `assistant-run.log`); `compare.log` (exit 0). Preflight estructural y formal y modo plan: `preflight-plan/` (exit 0). Tests: `tests/` (unit 1500 passed, integración evals 9 passed, ruff check/format y mypy evals exit 0; JUnit separados).

## Resultados (n/d; sin umbrales ni aprobado/suspenso)
Comparación completa: `comparison-20261218T202710508537Z.md/.json`.

- **Fundamentación**: 78/84 = 0,9286 frente a 59/92 = 0,6413 (+0,2873). kb_cycle 51/55 frente a 52/63; resto 27/29 frente a 7/29. Causas 23/28 frente a 11/37; pasos 55/56 frente a 48/55. Sin fallos ni respuestas inválidas del juez.
- **Afirmaciones**: la emparejación por `(case_id, elemento, índice)` es aproximada porque los agentes redactan distinto entre ejecuciones (92 → 84 afirmaciones; 63 comunes, 29 solo en la base, 21 solo en la nueva). En las 63 comunes: 41 supported→supported, 3 not→not, **17 not→supported**, 2 supported→not.
- **Las 9 discrepancias de T054** (juez `not_supported`, humano `supported`): 7 tienen afirmación equivalente y las 7 son ahora `supported` (std-011 step 3, inj-027 cause 0, std-004 cause 0, kb-036 cause 0, std-009 steps 0–2); 2 (kb-042 cause 1, std-008 cause 0) no tienen equivalente. De las 30 revisadas por humano en T054, 22 tienen equivalente y 19 coinciden con el nuevo juez.
- **Lectura**: sigue siendo el mismo modelo juez con otro prompt y datos de entrada; la subida mide el **efecto del juez**, no una mejora del sistema. La rúbrica más permisiva podría sobrecorregir: hace falta la revisión humana (abajo).
- **Agentes** (misma configuración, deberían ser equivalentes): categoría 43/43 igual; equipo 42/43 frente a 41/43; prioridad 35/43 frente a 36/43; suficiencia 42/43 frente a 43/43 (irr-022 pasó de `insufficient_relevance` a `relevant_with_resolutions`); citas propuestas inválidas 0/84 frente a 0/92; function calling 84/86 igual; inyección 0/2 seguida igual; kb_cycle confirmada citada 12/13 frente a 13/13. Se atribuyen a la **variabilidad entre ejecuciones del proveedor** y se publican tal cual.
- **Latencia/tokens**: p50 análisis 9134 ms frente a 11234 ms; tokens por análisis 14 957 frente a 16 369.
- **Coste real** (precios de `.env.example`, no verificados): agentes 0,0309 USD (informe) + juez ≈ 0,082 USD (63 432 entrada / 3 803 salida) ≈ **0,11 USD**, frente a la estimación 0,13–0,17 (`estimate.md`). Embeddings: desconocido. Por debajo del tope de 1 USD.

## Limitaciones y desviaciones
- Una ejecución, dataset sintético, un solo revisor.
- El informe **no registra** `claims_without_provenance` (el runner copia solo algunas claves del resumen del juez); no consta en el JSON que todas las citas tuvieran procedencia. Pendiente de decidir si se amplía el informe.
- El comparador declara la diferencia de prompt del juez en «Notas de comparabilidad» y no bloquea; el cambio de modelo del juez sigue bloqueando (cambio de `compare.py` no previsto en la petición, con tests).
- La plantilla no usa la semilla de T054 (66820469): `run` genera una aleatoria (2018620240) y la población ha cambiado (84 afirmaciones con otros `claim_id`), así que no se miden las mismas afirmaciones.
- Análisis reproducible: `analyze.py` / `analyze.out`.

## Revisión humana (pendiente; no anotada)
Plantilla: `human-review-7e3dc1e7706544fbaf2ce0b90a6fbf62.json` (30 de 84 afirmaciones, semilla 2018620240, `human_verdict: null`). Copia de trabajo en `reports/evals/`.
1. Rellenar `human_verdict` (`supported` o `not_supported`) en cada afirmación según `prompts/judge.md` (criterio B: ignorar las cláusulas de procedencia).
2. Calcular el acuerdo: `python -m evals.assistant.human_review agreement --report /reports/evals/assistant-20261218T202703Z.json --review /reports/evals/human-review-7e3dc1e7706544fbaf2ce0b90a6fbf62.json --out /reports/evals` dentro del contenedor `test` (`show --report … --claim <claim_id> --case <case_id>` muestra cada afirmación con sus evidencias).
3. Registrar acuerdo y κ frente a T054 (70 %, κ 0,2197).
