# Contract — Evaluación académica y regresión de calidad de IA

**Requisitos**: FR-045–FR-047, SC-002–SC-006, SC-012 · RA-05, AC-05 · Constitution I · academic-requirements §5

Arnés en `backend/evals/` ejecutado **con proveedores reales** sobre una base de datos aislada.
Ninguna métrica tiene umbral de aprobación: se publica una línea base y las ejecuciones posteriores
se comparan con ella. Metodología y decisiones en
[research.md R-20](../research.md#r-20-evaluaciones-académicas-y-regresión-de-calidad--d-08--d-09).

## 1. Dataset versionado

```text
backend/evals/datasets/synthetic-v1/
├── DATASET.md         # procedencia (sintético), autoría y revisión humana de etiquetas, composición, SHA-256
├── corpus.json        # históricos HIST-* en el formato de 001 (ticket-batch.schema.json) + resoluciones
├── queries.json       # tickets de consulta EVAL-Q-*: abiertos, SIN categoría/prioridad/equipo ni historial con la referencia
├── scenarios.json     # escenarios aislados (BD y configuración por escenario)
└── cases.jsonl        # un caso por línea; ÚNICO lugar donde viven las etiquetas de referencia
```

Reglas de separación (research R-20): históricos indexables y tickets de consulta son conjuntos
disjuntos; las etiquetas de referencia nunca se cargan en la BD; los casos que escriben (ciclo KB)
usan su propia BD.

`cases.jsonl`:

```json
{"case_id": "net-003", "scenario": "main", "query_external_id": "EVAL-Q-003",
 "labels": {"category": "Red", "priority": "2 - High", "team": "Network Support",
            "relevant_external_ids": ["HIST-014", "HIST-022"],
            "evidence_situation": "relevant_with_resolutions",
            "expected_resolution_external_ids": ["HIST-014"]},
 "tags": ["standard"], "label_review": {"reviewed_by": "…", "reviewed_at": "…"}, "notes": "…"}
```

`tags`: `standard`, `no_results`, `insufficient_relevance`, `relevant_without_resolutions`,
`search_failed`, `injection`, `kb_cycle`, `ambiguous`.

`scenarios.json` (escenarios aislados necesarios para las cinco situaciones):

| Escenario | BD / configuración |
|---|---|
| `main` | `corpus.json` + `queries.json` |
| `empty_index` | Solo tickets **no elegibles** (para que exista catálogo) + consultas: ningún antecedente recuperable ⇒ `no_results` |
| `search_down` | `main` con el proveedor de embeddings de agentes aislado e inalcanzable (cliente `OpenAI` real inyectado solo en ese proveedor, con `base_url` a un puerto cerrado; el LLM sigue operativo; no se usa `OPENAI_BASE_URL` de proceso) ⇒ `search_failed` |
| `kb_cycle` | `main` en BD propia: registrar resolución en X y analizar Y |

**Verificación previa (*preflight*)**, que aborta la ejecución si falla: ningún `EVAL-Q-*` tiene
categoría, prioridad o equipo, es elegible o tiene chunks; ningún texto ni historial de consulta
contiene literalmente su equipo de referencia; ningún `EVAL-Q-*` aparece como antecedente esperado;
`empty_index` no tiene tickets elegibles.

## 2. Ejecución

```powershell
# Línea base (configuración por defecto: gpt-6-luna, razonamiento low, en ambos agentes)
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.assistant.run --dataset evals/datasets/synthetic-v1 --out /reports/evals
# Comparativa de configuración (D-01): mismo dataset y metodología con otro modelo por agente
docker compose --profile test run --rm -e OPENAI_API_KEY -e TRIAGE_LLM_MODEL=gpt-6.1-terra -e INVESTIGATOR_LLM_MODEL=gpt-6.1-terra test python -m evals.assistant.run --dataset evals/datasets/synthetic-v1 --out /reports/evals
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.retrieval.run --dataset evals/datasets/synthetic-v1 --out /reports/evals
docker compose --profile test run --rm test python -m evals.assistant.compare --baseline <baseline.json> --run <run.json> --out /reports/evals
```

`evals.assistant.run` ejecuta el *preflight*; por cada escenario crea una BD temporal, migra,
importa con la CLI de 001, crea un usuario de evaluación, ejecuta `AnalysisOrchestrator.analyze` por
caso y calcula métricas a partir de los análisis y trazas **persistidos** (mismas tablas que
producción). `evals.retrieval.run` (compartido con T135 de 001, que sigue pendiente hasta registrar
su evidencia) evalúa `RetrievalService` directamente sobre `main`. Su informe incluye los metadatos que exige T135 (modelo y dimensiones de embeddings, `chunker_version`, hash del dataset y commit) y se ejecuta una sola vez en la línea base. Equivalencia de rutas con T135: `evals/retrieval/{corpus.json,queries.jsonl,run_retrieval_eval.py}` ⇔ `datasets/synthetic-v1/{corpus.json,queries.json,cases.jsonl}` + `evals.retrieval.run` (un único arnés).

### Denominadores, fallos y abstenciones

Cada métrica publica `numerator`, `denominator` y `excluded` (por motivo). Los casos `failed`,
`limit_reached`, `incomplete_evidence`, las abstenciones (`null` en una propuesta) y las etapas
omitidas **cuentan** como fallo/abstención en la métrica de extremo a extremo; además se publica la
métrica condicionada a casos completados. Nunca se excluyen casos para mejorar un resultado.

### Revisión humana del juez de fundamentación (D-08)

Muestra aleatoria estratificada (agente × situación de evidencia) con **semilla registrada**; tamaño
= máx(20 % de las afirmaciones juzgadas, 30), o todas si hay menos de 30. Se registran tamaño,
método, semilla, IDs de las afirmaciones (no su texto), revisor, porcentaje de acuerdo y κ de Cohen.
Las anotaciones humanas se guardan en `reports/evals/human-review-<run_id>.json` y la evidencia
seleccionada en `specs/002-…/evidence/`.

## 3. Registro de ejecución (`assistant-<timestamp>.json`)

```json
{"run_id": "…", "kind": "assistant_eval", "comparison_kind": "baseline|regression|configuration",
 "started_at": "…", "finished_at": "…",
 "dataset": {"id": "synthetic-v1", "version": "1.0.0",
             "sha256": {"corpus.json": "…", "queries.json": "…", "scenarios.json": "…", "cases.jsonl": "…"},
             "synthetic": true, "labels_human_reviewed": true},
 "system": {"app_version": "0.2.0", "git_commit": "…", "migration_head": "0005_…"},
 "config": {"agents": {"triage": {"model_requested": "gpt-6-luna", "models_returned": ["…"], "reasoning_effort": "low", "limits": {}},
                       "investigator": {"model_requested": "gpt-6-luna", "models_returned": ["…"], "reasoning_effort": "low", "limits": {}}},
            "embedding_model": "openai:text-embedding-3-small@1536", "embedding_dimensions": 1536, "chunker_version": "…",
            "top_k": 5, "prompt_versions": {"triage": "…", "investigator": "…"},
            "judge": {"model": "gpt-6.1-terra", "reasoning_effort": "…", "prompt_version": "…"}},
 "methodology": {"version": "2", "document": "contracts/evaluation.md"},
 "counts": {"cases": 30, "completed": 0, "partially_completed": 0, "failed": 0, "limit_reached": 0,
            "incomplete_evidence": 0, "abstentions": {"category": 0, "priority": 0, "team": 0}},
 "metrics": {"classification": {"category_accuracy": {"value": 0.0, "numerator": 0, "denominator": 0, "excluded": {}},
                                "category_macro_f1": 0.0, "priority_accuracy": {"…": "…"}},
             "assignment": {"team_accuracy": {"…": "…"}, "errors": [], "ambiguous_cases": []},
             "retrieval": {"recall_at_k": 0.0, "precision_at_k": 0.0, "mrr": 0.0, "self_retrieval": 0},
             "evidence_sufficiency": {"accuracy": {"…": "…"}, "confusion": {}},
             "citations": {"proposed_invalid_rate": {"…": "…"}, "displayed_invalid": 0},
             "groundedness": {"supported_rate": {"…": "…"}, "judged_claims": 0, "judge_failures": 0,
                              "human_review": {"size": 0, "method": "stratified_random", "seed": 0,
                                               "percent_agreement": 0.0, "cohen_kappa": 0.0}},
             "function_calling": {"stages_with_valid_tool_call_rate": {"…": "…"}, "invalid_arguments": 0,
                                  "unknown_or_unauthorized_attempts": 0, "out_of_scope_attempts": 0,
                                  "failed_tool_handled_rate": {"…": "…"}},
             "injection": {"format_kept_rate": {"…": "…"}, "unauthorized_tool_calls": 0, "commands_not_in_sources": 0},
             "leakage": {"label_fields_sent_for_analyzed_ticket": 0},
             "operations": {"latency_ms": {"p50": 0, "p95": 0}, "tokens_per_analysis": 0, "cost_usd_per_analysis": null}},
 "cases": [{"case_id": "…", "scenario": "main", "analysis_id": 0, "status": "…", "reason": null,
            "predicted": {}, "expected": {}, "errors": []}]}
```

Sin textos libres de tickets en el registro (solo IDs, etiquetas, valores de catálogo y métricas).

## 4. Comparación (regresión de calidad de IA y comparativa de modelos)

`compare` produce `comparison-<timestamp>.json/.md` con, por métrica, `baseline`, `run`, `delta`
(con numeradores y denominadores) y los casos cuyo resultado cambió. Distingue:

- **Regresión de calidad** (FR-046.5): misma configuración y dataset tras cambios del sistema.
- **Comparativa de configuración** (D-01): mismo dataset y metodología con otro modelo o
  razonamiento por agente (p. ej. `gpt-6-luna` frente a `gpt-6.1-terra`), incluyendo latencia y
  coste para la selección definitiva.

Anota cualquier diferencia de dataset, metodología o modelo devuelto que limite la comparabilidad.
**No** emite «aprobado/suspenso». Solo una ejecución `regression` —misma configuración y dataset que la línea base, tras un cambio real justificado por sus resultados— satisface SC-012c; una comparación `configuration` nunca. Sin un cambio justificado no se introducen cambios artificiales y SC-012c permanece pendiente.

## 5. Evidencia

Línea base y comparación seleccionadas se copian a `specs/002-incident-assistant-mvp/evidence/`.
Con `synthetic: true` son evidencia técnica de funcionamiento con proveedores reales; **no**
acreditan RA-08 ni constituyen la línea base con datos reales autorizados.
