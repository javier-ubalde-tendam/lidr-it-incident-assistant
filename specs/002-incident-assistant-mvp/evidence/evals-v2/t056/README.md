# T056 — Comparativa de modelos (luna → terra) sobre `synthetic-v2` (2026-12-18)

> **Datos sintéticos** (`synthetic: true`): evidencia técnica. **No acredita RA-08.** Es una **comparación de configuración** (`comparison_kind = configuration`): no es regresión y **no satisface SC-012c**.
> Una sola ejecución por configuración, dataset pequeño (43 casos) y el mismo juez, sesgado por la cláusula de procedencia (T054): las diferencias pequeñas no son concluyentes.

## Configuración exacta
Commit evaluado `c3cfbc141318cf1c83c913acdfb95c7b1c20e167` (árbol limpio). La línea base se ejecutó sobre `8bbe7b4`; entre ambos el único cambio de código es `backend/evals/assistant/human_review.py` y su test (revisión humana, no afecta a la evaluación); sin cambios en agentes, RAG ni validación.
Proyecto `fixture-i2d2-prov` (puerto 55433, `--no-deps`). `-e EVAL_JUDGE_MODEL=gpt-6.1-terra TRIAGE_LLM_MODEL=gpt-6.1-terra INVESTIGATOR_LLM_MODEL=gpt-6.1-terra TRIAGE_LLM_REASONING_EFFORT=low INVESTIGATOR_LLM_REASONING_EFFORT=low`.
Idéntico a la línea base v2 salvo los modelos de Triage e Investigador: límites, `top_k` 5, embeddings `text-embedding-3-small@1536`, chunker v1, prompts triage `68d40d992f9f` / investigator `61a5c916ff4b`, juez terra `low` prompt `8debd5606cf8`.
Run `388013c87583494cb6812e7e7792c323`; modelos devueltos `gpt-6.1-terra` (agentes y juez). BD conservadas `ia_eval_388013c87583_{main,empty_index,search_down,kb_cycle}`.

## Incidencia de ejecución
Un primer intento (exit 0) **perdió el informe**: Git Bash convirtió `--out /reports/evals` en una ruta de Windows y el fichero se escribió dentro del contenedor `--rm`. Error de invocación mío, no del sistema evaluado. Con autorización expresa del responsable
se repitió la ejecución completa (con `MSYS_NO_PATHCONV=1`). Las BD del primer intento `ia_eval_a7a8222aefb5_*` se conservan sin usar; su consumo de agentes (264 llamadas, 674 k/38 k tokens, 0,325 USD según `agent_runs`; el juez de ese intento no es medible, ≈ 0,12 USD si fue similar) **no está en las cifras** de la comparación.
El log del primer intento es `assistant-run-lost-1.log`. Coste total real de la tarea ≈ 0,9 USD (dos ejecuciones), muy por debajo del tope de 5 USD.

| Fichero | Contenido |
|---|---|
| `assistant-20261218T195437Z.json` | Informe de la ejecución (43 casos, juez activo) |
| `human-review-388013c8…json` | Plantilla de revisión humana **sin anotar** (33 de 163 afirmaciones) |
| `comparison-20261218T195449201571Z.{json,md}` | Comparación `configuration` contra `assistant-20261209T091456Z.json` |
| `analysis.md` | Análisis (métricas, kb_cycle, inyección, coste), `analyze.py`/`q.sql` (consultas sobre las BD, sin texto de tickets) |
| `command.txt`, `estimate.md`, `preflight-plan/`, `*.log` | Comando, estimación previa, preflight estructural y formal (exit 0), modo plan y logs |
