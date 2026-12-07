# Notas exploratorias del incremento 2 (T032) — 2026-12-07

Pruebas **exploratorias**, sin umbrales ni criterios de acierto. Dataset operativo **sintético** `synthetic-ops-v1` (2.000 tickets generados por
`gen_synthetic_ops.py`, semilla 20261207, SHA-256 `faec6afb47a4…`), en la BD aislada `fixture-i2d2-ops` (PostgreSQL 55435), separada de Mendeley y de
`fixture-i2d2`. No son datos reales ni acreditan RA-08. Resoluciones etiquetadas `source_validation_status = synthetic_llm_authored` (origen derivado:
`imported`, no `technician_confirmed`).

## Carga
| Concepto | Valor |
|---|---|
| Tickets | 2.000 (1.375 cerrados elegibles; 1.181 resoluciones; 318 New, 160 In Progress, 147 On Hold) |
| Importación | exit 0, 0 errores, 0 avisos; 1.375 tickets indexados (1.375 fragmentos), 0 fallos |
| Embeddings (indexación) | 30 peticiones, 55.330 tokens de entrada, `text-embedding-3-small` 1536 |
| BD desarrollo (Mendeley) | no tocada |

## Análisis exploratorios (12 tickets abiertos, uno por familia; GPT-6 Luna, razonamiento `low`)
Resultados por análisis: `exploratory-results.json` (límites ampliados) y `exploratory-results-default-limits.json` (límites por defecto).

**Pasada 1 — límites por defecto (Investigador: 6 iteraciones, 8 llamadas a herramientas):** los 12 análisis terminaron `partially_completed` con
`max_iterations` en el Investigador (el Triage completó). El Investigador consume una iteración por herramienta (búsqueda + consulta de resoluciones
de cada antecedente relevante), por lo que 5–10 antecedentes relevantes agotan el límite. Es una cuestión de **configuración**, no un defecto: con
datos más densos que la fixture, los valores por defecto resultan justos.

**Pasada 2 — `INVESTIGATOR_MAX_ITERATIONS=12`, `INVESTIGATOR_MAX_TOOL_CALLS=14` (solo variables de entorno de esta ejecución):** 12/12 `completed`;
11 `relevant_with_resolutions` y 1 `relevant_without_resolutions` (Pagos).

| Observación (orientativa) | Resultado |
|---|---|
| Categoría propuesta por Triage = familia sintética | 12/12 (los valores propuestos son del catálogo) |
| Antecedentes entregados de la misma familia | 80/80 |
| Antecedentes marcados «relevantes» de la misma familia | 60/60 |
| Antecedentes entregados por análisis | 5 en 8 casos, 10 en 4 casos (tope de 10 del Investigador respetado) |
| Resoluciones entregadas / citadas | 3–6 por caso / **0 citadas** |
| Causas y pasos propuestos | **0 en los 12** |

**Hallazgo sobre recomendaciones:** el Investigador no propuso causas ni pasos en ningún caso, y justificó la ausencia (p. ej. «solo tienen textos
sintéticos no re[utilizables]…»). Las resoluciones llevan en `notes` el aviso «SINTÉTICO… no confirmada por un técnico»; el modelo lo interpretó como
evidencia no utilizable aunque el origen derivado es `imported`. Con la fixture `fixture-i2d2` (nota «FIXTURE…», revisada) sí se citaron resoluciones y se
propusieron pasos. Conclusión provisional, dependiente del modelo y no concluyente: con datos sintéticos sin revisar la recomendación queda
conservadoramente vacía; **la calidad de las recomendaciones no se ha podido explorar con este dataset**. Si se quiere explorarla, haría falta una
decisión explícita sobre el etiquetado/nota de las resoluciones sintéticas (no se ha hecho).

**Relevancia y RAG:** la recuperación devolvió siempre antecedentes de la familia correcta, lo esperable con plantillas sintéticas muy homogéneas; no
demuestra calidad semántica con lenguaje real (fuera de alcance de esta exploración; T053 y RA-08 siguen siendo los cauces).

## Consumo de la exploración (tarifas de `.env.example`, **no verificadas**)
24 análisis (2 pasadas × 12): 614.164 tokens de entrada y 13.313 de salida, 48 etapas, 179 llamadas a herramientas. Coste LLM estimado ≈ 0,07 USD;
embeddings de indexación ≈ 0,001 USD. No se midió por separado el consumo de embeddings de las búsquedas de los agentes (pequeño).

## Comprobaciones
`tickets.summary` sin valores (0) e `index_chunks` sin cambios tras los análisis (1.375). Ninguna llamada de red a Mendeley ni datos reales.
