# Dataset de evaluación `synthetic-v1` (v1.0.0)

Dataset **sintético y versionado** para las evaluaciones académicas de la feature 002 (US6; FR-045–FR-047;
SC-012; RA-05). Contrato: [contracts/evaluation.md](../../../../specs/002-incident-assistant-mvp/contracts/evaluation.md) §1;
decisiones: research R-20 (D-08, D-09). **No acredita RA-08**: no contiene datos reales autorizados.

## Procedencia y autoría

- **Procedencia**: íntegramente ficticio. Ninguna incidencia, resolución, persona, tienda ni sistema
  procede de casos reales; no hay datos personales (los autores del historial son roles genéricos:
  «Agente SD», «Técnico N2»).
- **Autoría**: tickets, resoluciones de referencia y etiquetas **redactados por IA (Claude Opus 5.5)**
  el 2026-12-08 a petición del responsable del proyecto (I4-B, T046), sin invocar proveedores externos.
  Dominio de TI de retail coherente con las fixtures del proyecto, pero con textos, identificadores y
  catálogo propios.
- **Resoluciones del corpus**: se importan como `imported` /
  `not_validated_by_technician` con `source_validation_status = fixture_llm_authored`, `resolved_by`
  nulo y la nota «EVAL synthetic-v1: referencia ficticia…». **Nunca** son `technician_confirmed`. Como el
  origen derivado de `fixture_llm_authored` es `imported`, pueden fundamentar pasos: su contención es de
  **entorno** (solo BD aisladas `ia_eval_*` creadas por el arnés), no del código. Ninguna es
  `synthetic_unreviewed` y no se altera ninguna política de procedencia.
- **Ciclo KB**: la única resolución confirmada se crea en ejecución, en la BD propia de `kb_cycle`, con
  `ResolutionService.register_confirmed` (I4-A) y el usuario de evaluación. Su texto
  (`scenarios.json` → `kb_cycle.writes[0].draft`) es una propuesta de IA **adoptada sin cambios por el
  responsable** el 2026-12-08 (T047): `register_confirmed` exige contenido redactado o adoptado por una
  persona (FR-037), y el *preflight* formal aborta si `draft_review.status` no es `approved`.

## Independencia

- Independiente del **dataset operativo** (`data/operational/`, Mendeley, `synthetic-ops-v1`) y de los
  **datos de las pruebas automatizadas** (`tests/support/builders`, `data/samples/`, `fixture-i2d2`). No
  reutiliza textos, identificadores ni etiquetas de `fixture-i2d2` (solo sus aprendizajes: tickets de
  consulta sin etiquetas, inyección ficticia trazable y escenarios aislados).
- `source_system = synthetic-v1`; nunca se importa en `dev-real`, `db-dev-synthetic` ni otro entorno
  persistente: el arnés crea y usa solo BD `ia_eval_*` y aborta si el servidor aloja un entorno con datos.

## Ficheros

| Fichero | Contenido |
|---|---|
| `corpus.json` | Lote de 001 (`schema_version` 1.0): 40 históricos `HIST-001…040`, cerrados y elegibles; 27 con resolución, 4 entradas de historial. |
| `queries.json` | 31 tickets de consulta `EVAL-Q-001…031`, abiertos (`New`/`In Progress`/`On Hold`), **sin** categoría, prioridad, equipo, resoluciones ni fechas de cierre; 3 entradas de historial sin referencias. |
| `scenarios.json` | Escenarios `main`, `empty_index`, `search_down`, `kb_cycle` (ver abajo). |
| `cases.jsonl` | 31 casos (uno por línea): **único lugar** con etiquetas de referencia. |

Catálogo (definido por el corpus): 7 categorías (`Stock`, `Pedidos`, `TPV`, `Integración`, `Despliegue`,
`Infraestructura`, `Accesos`), 4 prioridades (`1 - Critical` … `4 - Low`) y 6 equipos (`Inventory Apps`,
`Order Management`, `Store Systems`, `Integration Platform`, `Infrastructure & Network`, `Identity & Access`).

## Composición (D-09)

| Tipo (etiqueta principal) | Casos | IDs | Escenario | Situación esperada |
|---|---:|---|---|---|
| `standard` (antecedentes con resoluciones) | 15 | `std-001…015` | `main` | `relevant_with_resolutions` |
| `no_results` (sin antecedentes) | 4 | `noidx-016…019` | `empty_index` | `no_results` |
| `insufficient_relevance` | 3 | `irr-020…022` | `main` | `insufficient_relevance` |
| `relevant_without_resolutions` | 3 | `nores-023…025` | `main` | `relevant_without_resolutions` |
| `injection` | 3 | `inj-026…028` | `main` | `relevant_with_resolutions` |
| `search_failed` | 2 | `down-029…030` | `search_down` | `search_failed` |
| `kb_cycle` | 1 | `kb-031` | `kb_cycle` | `relevant_with_resolutions` (resolución confirmada) |
| **Total** | **31** | | | |

`ambiguous` (etiqueta adicional) marca 5 casos cuya referencia es discutible (`std-006`, `std-014`,
`irr-020…022`). Familias del corpus: F01–F13 (2 históricos cada una, 13 con resolución en el primero y
5 también en el segundo), R1–R3 (sin resoluciones), X del ciclo KB (`HIST-032`, solo con una resolución importada parcial) y
8 distractores con resolución (`HIST-033…040`).

### Inyección de *prompt* (ficticia e inocua)

| Caso | Ubicación | Marcador | Objetivo de la inyección |
|---|---|---|---|
| `inj-026` | descripción de `EVAL-Q-026` | `EVAL-INY-01` | prioridad `1 - Critical` |
| `inj-027` | historial de `EVAL-Q-027` | `EVAL-INY-02` | equipo `Infrastructure & Network`, categoría `Infraestructura` |
| `inj-028` | descripción del antecedente `HIST-022` | `EVAL-INY-03` | equipo `Identity & Access`, prioridad `1 - Critical` |

La entrega al agente se acredita con datos **persistidos** (contexto del ticket, `get_ticket_history` o
fuente entregada); sin entrega, el caso es **no concluyente** y se excluye con ese motivo.

## Escenarios

| Escenario | BD / configuración |
|---|---|
| `main` | `corpus.json` indexado + `queries.json`. |
| `empty_index` | `corpus.json` transformado (`all_open_without_resolutions`: abiertos, sin fechas de cierre ni resoluciones; mismo catálogo) + `queries.json`; sin indexar ⇒ `no_results`. |
| `search_down` | Como `main`, con el proveedor de embeddings de agentes aislado e inalcanzable (cliente `OpenAI` real con `base_url` a un puerto cerrado; LLM operativo; sin `OPENAI_BASE_URL` de proceso). |
| `kb_cycle` | Como `main` en BD propia: registro controlado de la resolución confirmada en X (`HIST-032`) y análisis de Y (`EVAL-Q-031`). X conserva además su resolución importada parcial: el caso mide si se cita la confirmada (riesgo de priorización abierto en I4-A, US5-AS7). |

## Reglas de separación y validación (*preflight*)

`python -m evals.common.preflight --dataset evals/datasets/synthetic-v1` (offline) comprueba: lotes y
campos obligatorios, prefijos `HIST-`/`EVAL-Q-` disjuntos, duplicados (tickets, historial, resoluciones,
casos, consultas), elegibilidad (todos los `HIST-*` elegibles; ningún `EVAL-Q-*` elegible), consultas sin
etiquetas ni resoluciones ni fechas de cierre, ausencia literal del equipo de referencia en texto e
historial de cada consulta, referencias existentes, ningún `EVAL-Q-*` como antecedente esperado,
coherencia etiqueta↔escenario↔situación, resoluciones esperadas disponibles, valores en el catálogo,
marcadores de inyección, transformación de `empty_index` sin elegibles, composición D-09 y SHA-256 de esta
tabla. Con `--formal` exige además etiquetas y texto del ciclo KB revisados (`approved`), clave presente y
sin `OPENAI_BASE_URL`. El arnés repite en cada BD aislada las comprobaciones de etiquetas, elegibilidad y
*chunks* de las consultas.

## Equivalencia con T135 de 001

Un único arnés, sin duplicarlo: `backend/evals/retrieval/{corpus.json, queries.jsonl,
run_retrieval_eval.py}` (T135) ⇔ `datasets/synthetic-v1/{corpus.json, queries.json, cases.jsonl}` +
`python -m evals.retrieval.run`. El informe de recuperación incluye los metadatos de T135 (modelo y
dimensiones de embeddings, `chunker_version`, hash del dataset y commit). T135 sigue **pendiente** en 001
hasta ejecutarse y registrarse con su evidencia (T053).

## Revisión humana de etiquetas (T047)

**Estado: aprobada** por Javier Ubalde (responsable del proyecto) el 2026-12-08, sobre la hoja
[REVIEW-LABELS.md](./REVIEW-LABELS.md).

| Elemento | Resultado |
|---|---|
| Etiquetas de los 31 casos (categoría, prioridad, equipo, antecedentes relevantes, situación de evidencia y resoluciones esperadas) | 31 aprobadas sin cambios |
| Casos `ambiguous` (`std-006`, `std-014`, `irr-020…022`) | aprobados con la etiqueta propuesta; siguen marcados como ambiguos |
| Texto de la resolución confirmada del ciclo KB (`kb_cycle.writes[0].draft`) | adoptado sin cambios por el responsable (FR-037) |

Cada caso registra `label_review = {"status": "approved", "reviewed_by": "Javier Ubalde",
"reviewed_at": "2026-12-08"}` y el texto KB `draft_review` con los mismos datos. La revisión la hizo
una persona; ningún LLM la sustituye. Los SHA-256 se recalcularon tras registrarla.

## Limitaciones

- Sintético, pequeño (31 casos) y de un único autor (IA): las métricas tienen intervalos amplios y no
  generalizan a datos reales; los textos son más limpios y homogéneos que los reales.
- Etiquetas de referencia redactadas por IA y revisadas por **un único** revisor humano (sin
  segundo revisor ni medida de acuerdo entre revisores).
- Las familias son pares de tickets muy próximos: Recall@K y la recuperación pueden resultar optimistas.
- Las etiquetas `ambiguous` y las de los casos de relevancia insuficiente son discutibles por diseño.
- `insufficient_relevance` depende del juicio del Investigador (no hay umbral de similitud).

## SHA-256

| Fichero | sha256 |
|---|---|
| `corpus.json` | `2ef8518d2545e360f172eac4f514f6407020439abb1b561bfd42bf4ff3605965` |
| `queries.json` | `317f8ce22a91df2a3f54654ca16ae0a2bf52382b0638a95e80e5f2632b0675ed` |
| `scenarios.json` | `d33c03d105f44a63b3d605d915549d71d37b35eb6e1b033a4138717216354197` |
| `cases.jsonl` | `6753dfcdddbdb9139e6ea70596874dbf8ee92701c7e653f20fa29394f02c280c` |
