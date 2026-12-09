# Dataset de evaluación `synthetic-v2` (v2.0.0)

Dataset **sintético y versionado** para las evaluaciones académicas de la feature 002 (US6; FR-045–FR-047;
SC-012; RA-05). Contrato: [contracts/evaluation.md](../../../../specs/002-incident-assistant-mvp/contracts/evaluation.md) §1;
decisiones: research R-20 (D-08, D-09). **No acredita RA-08**: no contiene datos reales autorizados.

## Cambios respecto a `synthetic-v1`

`synthetic-v2` conserva el corpus (40 `HIST-*`, mismos textos, historiales y resoluciones; **única diferencia**: el campo `notes` de las 27 resoluciones importadas, ver abajo), las 31 consultas
`EVAL-Q-001…031` y los 31 casos de v1 (con su revisión humana aprobada el 2026-12-08), de modo que los
resultados de esos casos son comparables con la línea base de T053 **salvo por el cambio de `notes`**, que puede alterar cuánto se apoya el Investigador en las resoluciones importadas. Añade **12 casos `kb_cycle`**
(`kb-032…043`, consultas `EVAL-Q-032…043`) y **12 resoluciones confirmadas** registradas en ejecución
(`scenarios.json` → `kb_cycle.writes`).

Motivo: en la línea base de T053 solo `kb-031` (única resolución confirmada) generó causas y pasos
(5 afirmaciones), por lo que fundamentación y citas se midieron con una base mínima. Con 13 resoluciones
confirmadas se esperan ≈ 50 afirmaciones juzgadas (muestra de revisión humana de 30). Los 12 casos nuevos:

| Grupo | Casos | Objetivo | Qué mide |
|---|---|---|---|
| A: la confirmada es la única resolución del antecedente | `kb-032…037` (HIST-006, 012, 016, 018, 020, 024) | `register_on` sin resolución importada | Fundamentación y citas sobre una resolución confirmada nueva |
| B: la confirmada convive con una importada completa | `kb-038…043` (HIST-001, 007, 009, 013, 025, 021) | `register_on` con resolución importada previa | Si se cita la confirmada y no la importada (riesgo abierto de I4-A, US5-AS7) con 6 observaciones más |

**Nota neutra en las resoluciones importadas.** En v1 las 27 resoluciones llevaban en `notes` «EVAL synthetic-v1: referencia
ficticia redactada mediante IA… no procede de un caso real ni ha sido confirmada por un técnico», que el Investigador recibe de la
herramienta `get_ticket_resolutions`. En la línea base de T053 lo trató como evidencia sintética no utilizable (0 causas y 0 pasos en los 30 casos
sin resolución confirmada, con explicación «resoluciones sintéticas generadas con IA, sin revisar»). En v2 `notes` es «Resolución importada del
sistema de origen.» en las 27: el corpus sigue siendo ficticio y así consta en este documento, pero el texto que ve el agente es el de una
resolución importada corriente. Se mantienen `provenance = imported`, `not_validated_by_technician` y `source_validation_status =
fixture_llm_authored` (el sistema no los trata como `synthetic_unreviewed`); si ese último valor sigue influyendo en el modelo es un
riesgo conocido que se evaluará con la línea base de v2. Ninguna resolución importada pasa a confirmada.

Los casos nuevos están revisados y aprobados, por lo que el *preflight* formal los admite. Con un dataset distinto, la línea base de T053 (v1) no sustituye a
la de v2: hay que repetir una línea base completa y fijarla antes de T055/T056.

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
  nulo y (en v2) la nota neutra «Resolución importada del sistema de origen.» (v1: «EVAL synthetic-v1: referencia ficticia…»). **Nunca** son `technician_confirmed`. Como el
  origen derivado de `fixture_llm_authored` es `imported`, pueden fundamentar pasos: su contención es de
  **entorno** (solo BD aisladas `ia_eval_*` creadas por el arnés), no del código. Ninguna es
  `synthetic_unreviewed` y no se altera ninguna política de procedencia.
- **Ciclo KB**: las resoluciones confirmadas (13: `kb-031` de v1, aprobada, y 12 nuevas, pendientes de
  revisión) se crean en ejecución, en la BD propia de `kb_cycle`, con
  `ResolutionService.register_confirmed` (I4-A) y el usuario de evaluación. Su texto
  (`scenarios.json` → `kb_cycle.writes[0].draft`) es una propuesta de IA **adoptada sin cambios por el
  responsable** el 2026-12-08 (T047): `register_confirmed` exige contenido redactado o adoptado por una
  persona (FR-037), y el *preflight* formal aborta si `draft_review.status` no es `approved`.

## Independencia

- Independiente del **dataset operativo** (`data/operational/`, Mendeley, `synthetic-ops-v1`) y de los
  **datos de las pruebas automatizadas** (`tests/support/builders`, `data/samples/`, `fixture-i2d2`). No
  reutiliza textos, identificadores ni etiquetas de `fixture-i2d2` (solo sus aprendizajes: tickets de
  consulta sin etiquetas, inyección ficticia trazable y escenarios aislados).
- `source_system = synthetic-v1` (corpus, idéntico a v1) o `synthetic-v2` (consultas); nunca se importa en `dev-real`, `db-dev-synthetic` ni otro entorno
  persistente: el arnés crea y usa solo BD `ia_eval_*` y aborta si el servidor aloja un entorno con datos.

## Ficheros

| Fichero | Contenido |
|---|---|
| `corpus.json` | Lote de 001 (`schema_version` 1.0): 40 históricos `HIST-001…040`, cerrados y elegibles; 27 con resolución, 4 entradas de historial (idéntico a v1). |
| `queries.json` | 43 tickets de consulta `EVAL-Q-001…043`, abiertos (`New`/`In Progress`/`On Hold`), **sin** categoría, prioridad, equipo, resoluciones ni fechas de cierre; 3 entradas de historial sin referencias. |
| `scenarios.json` | Escenarios `main`, `empty_index`, `search_down`, `kb_cycle` (ver abajo). |
| `cases.jsonl` | 43 casos (uno por línea): **único lugar** con etiquetas de referencia. |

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
| `kb_cycle` | 13 | `kb-031…043` | `kb_cycle` | `relevant_with_resolutions` (resolución confirmada) |
| **Total** | **43** | | | |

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

`python -m evals.common.preflight --dataset evals/datasets/synthetic-v2` (offline) comprueba: lotes y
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
run_retrieval_eval.py}` (T135) ⇔ `datasets/synthetic-v2/{corpus.json, queries.json, cases.jsonl}` +
`python -m evals.retrieval.run`. El informe de recuperación incluye los metadatos de T135 (modelo y
dimensiones de embeddings, `chunker_version`, hash del dataset y commit). T135 sigue **pendiente** en 001
hasta ejecutarse y registrarse con su evidencia (T053).

## Revisión humana de etiquetas (T047 y ampliación de v2)

| Elemento | Estado |
|---|---|
| Etiquetas de los 31 casos heredados de v1 y texto KB de `kb-031` | **aprobadas** por Javier Ubalde el 2026-12-08 (hoja [REVIEW-LABELS.md](./REVIEW-LABELS.md) de v1), sin cambios |
| Etiquetas de los 12 casos nuevos `kb-032…043` | **aprobadas** por Javier Ubalde el 2026-12-09, sin cambios |
| Texto de las 12 resoluciones confirmadas nuevas (`kb_cycle.writes[1…12].draft`) | **adoptado sin cambios** por Javier Ubalde el 2026-12-09 (FR-037; `draft_review.status = approved`) |

La revisión de los casos nuevos consta en [REVIEW-LABELS.md](./REVIEW-LABELS.md), en `cases.jsonl` y en
`scenarios.json`; los SHA-256 se recalcularon tras registrarla. Ningún LLM sustituye esa revisión.

## Limitaciones

- Sintético, pequeño (43 casos) y de un único autor (IA): las métricas tienen intervalos amplios y no
  generalizan a datos reales; los textos son más limpios y homogéneos que los reales.
- Etiquetas de referencia redactadas por IA y revisadas por **un único** revisor humano (sin
  segundo revisor ni medida de acuerdo entre revisores).
- Las familias son pares de tickets muy próximos: Recall@K y la recuperación pueden resultar optimistas.
- Las etiquetas `ambiguous` y las de los casos de relevancia insuficiente son discutibles por diseño.
- `insufficient_relevance` depende del juicio del Investigador (no hay umbral de similitud).

## SHA-256

| Fichero | sha256 |
|---|---|
| `corpus.json` | `4b248e1186771265f6ad1018f0c0a9a2af969650ee6cf6342c74b63aef14225a` |
| `queries.json` | `32a62f756e2af8ffa35edb2a36ef917bbb9fa0877803dddae0460517611f0704` |
| `scenarios.json` | `a1886ba0b2bca3afa28ebdab536a2237c7ab9aa10a3d05479d455b79f0889b92` |
| `cases.jsonl` | `4ef8cc510262cd1ed32221ae2132855456507247ea8efd118edc07f9db310f9d` |
- Las 12 resoluciones confirmadas nuevas fueron redactadas por IA y adoptadas sin cambios por un único revisor humano (no por un técnico de operación real).
- La nota neutra de las resoluciones importadas hace que el agente no vea que son sintéticas: la procedencia ficticia solo consta fuera de la BD (este documento y `source_validation_status`). Los resultados de v2 no son comparables 1:1 con los de v1 en fundamentación y pasos.
