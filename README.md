# Asistente de incidencias IT (MVP)

Prototipo académico de un asistente para técnicos de soporte IT: analiza una incidencia, propone categoría, prioridad y equipo, busca casos históricos similares y sugiere pasos de diagnóstico **citando sus fuentes**. La decisión final siempre es del técnico (Human-in-the-Loop). El sistema **no escribe en ningún sistema externo** y no tiene chat.

> **Estado de la documentación (feature 002).** Este README describe lo que existe en el código. No declara cumplido ningún requisito sin evidencia enlazada. Las tareas T001–T061 están marcadas en `tasks.md`; lo que sigue pendiente o con salvedades (SC-014, SC-012c, RA-08 y otros) figura en la sección [Estado y pendientes](#estado-y-pendientes).

## 1. Problema y dominio

Los técnicos de soporte reciben incidencias (tickets) con descripciones heterogéneas y deben decidir a qué equipo asignarlas y cómo diagnosticarlas, normalmente recordando casos anteriores. El asistente:

- consulta tickets e historial sin IA (listado, filtros, ficha);
- ejecuta un análisis con dos agentes (Triage e Investigador) apoyado en el historial de tickets resueltos;
- muestra el resultado con evidencias, situación de evidencia (suficiente o insuficiente) y trazas;
- registra la **decisión humana** (aprobar, modificar o rechazar la asignación propuesta);
- permite registrar la **resolución realmente aplicada**, que pasa a ser conocimiento reutilizable.

Documentos de producto: [docs/product-vision.md](docs/product-vision.md), [docs/academic-requirements.md](docs/academic-requirements.md), [docs/manual-usuario.md](docs/manual-usuario.md).

## 2. Arquitectura y decisiones

Monorepo con tres piezas desplegadas con Docker Compose (`db`, `api`, `ui`) más un servicio `migrate` de un solo uso:

| Pieza | Tecnología | Notas |
|---|---|---|
| `frontend/` | Streamlit (sin chat) | Único acceso a datos: la API REST. Token solo en `session_state`. |
| `backend/` | Python + FastAPI | API bajo `/api/v1`; servicios deterministas invocados directamente; solo el análisis pasa por orquestador, agentes y tools. |
| Base de datos | PostgreSQL 18 + pgvector (misma instancia) | Datos relacionales y fragmentos vectoriales. |
| Proveedores de IA | OpenAI (embeddings y LLM mediante `LLMProvider` / `EmbeddingProvider`) | Un modelo por agente; sin *routing* ni *fallback*. |

Decisiones principales (detalle en [docs/architecture.md](docs/architecture.md) y en [specs/002-incident-assistant-mvp/plan.md](specs/002-incident-assistant-mvp/plan.md)):

- Orquestador **determinista** (no es un tercer agente); function calling real con tools de alcance limitado; sin SQL libre ni ejecución de comandos.
- Solo la API de análisis invoca al LLM; el resto de rutas no.
- Autenticación local con usuarios gestionados por CLI y sesiones revocables; API y UI publicadas solo en `127.0.0.1`.
- El texto de solución **no se vectoriza**: se recupera por ID en SQL con su procedencia y estado de validación.

### CAG, RAG, agentes y evaluación

- **CAG** (*context-augmented generation*, en este proyecto): el contexto de cada ejecución se construye explícitamente por análisis (`ContextService`: ticket protegido, catálogo y resultados previos acotados por límites configurables). No hay memoria de chat.
- **RAG**: búsqueda vectorial (pgvector) **solo** sobre `description` y `summary` de tickets históricos elegibles; las resoluciones se leen después por ID.
- **Agentes**: *Triage* (resumen, categoría, prioridad y equipo propuestos, validados contra el catálogo) e *Investigador* (antecedentes, causas y pasos citados, situación de evidencia). Tools: `get_ticket`, `get_ticket_history`, `get_catalog`, `search_similar_tickets`, `get_ticket_resolutions`.
- **Evaluación** (US6): arnés en `backend/evals/` con evaluación de recuperación, evaluación del asistente, juez de fundamentación, revisión humana de una muestra y comparación entre ejecuciones. Ver [sección 9](#9-evaluaciones).

## 3. Requisitos previos

Windows 11 + Docker Desktop con Compose, Git y PowerShell. Para analizar con IA real, una `OPENAI_API_KEY` con acceso a los modelos configurados (coste de proveedor por su cuenta). Todos los comandos se lanzan desde la raíz del repositorio.

## 4. Arranque completo en Compose

```powershell
Copy-Item .env.example .env        # solo si no existe; completa POSTGRES_PASSWORD, DATABASE_URL y OPENAI_API_KEY
docker compose build
docker compose up -d db
docker compose run --rm migrate    # alembic upgrade head (migraciones 0001–0005)
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose up -d api ui
```

- API: `http://127.0.0.1:8000/health` y esquema en `/openapi.json`; UI: `http://127.0.0.1:8501`. Los puertos se cambian con `API_HOST_PORT`, `UI_HOST_PORT` y `POSTGRES_HOST_PORT`.
- `.env` **no se versiona** y no debe copiarse a ninguna conversación. Las variables disponibles (solo nombres) están en [.env.example](.env.example): base de datos (`POSTGRES_*`, `DATABASE_URL`), embeddings (`EMBEDDING_*`, `OPENAI_API_KEY`), importación (`IMPORT_*`), búsqueda (`SEARCH_*`), autenticación (`AUTH_*`), análisis (`LLM_PROVIDER`, `TRIAGE_*`, `INVESTIGATOR_*`, `CONTEXT_MAX_CHARS`, `TOOL_*`, `ANALYSIS_*`…), evaluación (`EVAL_JUDGE_MODEL`) y UI (`API_BASE_URL`, `UI_*`). Referencia: [specs/002-incident-assistant-mvp/contracts/configuration.md](specs/002-incident-assistant-mvp/contracts/configuration.md).
- Con `LLM_PROVIDER=none` o sin `OPENAI_API_KEY` en `api`, el análisis responde `503 llm_not_configured`; el resto de la aplicación funciona.
- Varios entornos aislados (proyectos Compose `-p`) y reglas para no perder datos: [docs/entornos-docker.md](docs/entornos-docker.md). **Nunca** ejecutes `docker compose down -v` sin `-p` sobre el entorno de desarrollo: borra su volumen.

## 5. Provisión de usuarios

No hay registro público: los usuarios se crean con la CLI administrativa (contraseña ≥ 12 caracteres, nunca como argumento):

```powershell
docker compose run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
```

Otros subcomandos: `list`, `set-password`, `deactivate`, `activate` (contrato en [contracts/cli-admin.md](specs/002-incident-assistant-mvp/contracts/cli-admin.md)). Alternativa no interactiva: `--password-stdin` con `-T`.

## 6. Recorrido de aceptación

1. Identificarse en la UI con el usuario creado.
2. Listar y filtrar tickets; abrir la ficha (sin IA).
3. Pulsar **Analizar**: triage, antecedentes, causas y pasos con citas, situación de evidencia y traza.
4. **Aprobar, modificar o rechazar** la asignación propuesta (el original del ticket no cambia).
5. Registrar la **resolución** aplicada y comprobar que el ticket pasa a ser antecedente reutilizable.

Escenarios detallados A–H y pasos de la spec: [specs/002-incident-assistant-mvp/quickstart.md](specs/002-incident-assistant-mvp/quickstart.md). **Estado:** el recorrido A–H y 1–9 se ejecutó en una única sesión sobre un entorno aislado (T060; SC-001 acreditado con salvedades, ver [t060-guion.md](specs/002-incident-assistant-mvp/evidence/final/t060-guion.md)). La prueba de SC-014 (una persona que solo dispone de este README) **no se realizó**; este README no acredita ese criterio.

## 7. CLIs

Se ejecutan en el contenedor `api` (no son tools de agente ni endpoints):

| CLI | Uso | Fuente |
|---|---|---|
| `scripts/import_tickets.py` | Importación idempotente CSV/JSON (`--file`, `--history-file`, `--resolutions-file`, `--format`, `--source-system`, `--dry-run`, `--no-index`, `--output json`, `--report-file`) | [docs/ingestion-pipeline.md](docs/ingestion-pipeline.md) |
| `scripts/manage_users.py` | Provisión de usuarios | [contracts/cli-admin.md](specs/002-incident-assistant-mvp/contracts/cli-admin.md) |
| `scripts/sync_index.py` | `--pending [--limit N]`: recupera indexaciones pendientes | ídem |
| `scripts/kb_query.py` | Consulta de la KB: `index-stats`, `search`, `resolutions` | `backend/src/incident_assistant/cli/kb_query.py` |

Ejemplo: `docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json --dry-run`.

## 8. Pruebas por niveles

Marcadores de `pytest` (`backend/pyproject.toml`): `unit`, `integration`, `acceptance`, `regression` y `provider` (este último hace llamadas reales de pago y es opt-in). Todo se ejecuta con Compose (perfil `test`):

```powershell
docker compose --profile test run --rm --build test pytest -m "not provider"   # offline: unit + integración (PostgreSQL real) + aceptación + regresión
docker compose --profile test run --rm --build ui-test pytest                  # frontend
docker compose --profile test run --rm --build test ruff check .
docker compose --profile test run --rm --build test mypy
```

Nivel de proveedores reales (**cuesta dinero; requiere autorización explícita**): `... run --rm --build -e OPENAI_API_KEY test pytest tests/provider/<fichero>.py -m provider`. Las pruebas offline no hacen llamadas de red. Los informes JUnit de cada suite se conservan por separado en `reports/` y `specs/002-incident-assistant-mvp/evidence/`.

Evidencia existente de las guardas de alcance (T057, sin llamadas a OpenAI): [specs/002-incident-assistant-mvp/evidence/final/t057/README.md](specs/002-incident-assistant-mvp/evidence/final/t057/README.md). Allí consta que la suite completa de backend terminó con 2159 passed y **1 fallo preexistente** (`test_unchanged_indexable_text_needs_no_provider_call`, también presente en HEAD sin los cambios de T057). La suite completa final repetida y comparada (T059) consta en [evidence/final/README.md](specs/002-incident-assistant-mvp/evidence/final/README.md): offline ×2 con 2245 passed y resultados funcionales idénticos, y frontend con 159 passed; el fallo preexistente citado no apareció en esas ejecuciones.

## 9. Evaluaciones

Dataset versionado y sintético `backend/evals/datasets/synthetic-v2/` (ver su [DATASET.md](backend/evals/datasets/synthetic-v2/DATASET.md); antes, `synthetic-v1`). Comandos y formato: [contracts/evaluation.md](specs/002-incident-assistant-mvp/contracts/evaluation.md).

```powershell
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.retrieval.run --dataset evals/datasets/synthetic-v2 --out /reports/evals
docker compose --profile test run --rm -e OPENAI_API_KEY test python -m evals.assistant.run --dataset evals/datasets/synthetic-v2 --out /reports/evals --authorize-provider-run
docker compose --profile test run --rm test python -m evals.assistant.compare --baseline <baseline.json> --run <run.json> --out /reports/evals
```

Las ejecuciones con proveedor consumen API y deben autorizarse expresamente. Los resultados se publican como numerador/denominador, **sin umbrales ni aprobado/suspenso**. Evidencias existentes:

| Qué | Dónde |
|---|---|
| Línea base v1 y revisión humana | [evidence/evals/README.md](specs/002-incident-assistant-mvp/evidence/evals/README.md) |
| Línea base v2, juez, revisión humana y acuerdo | [evidence/evals-v2/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/README.md); informes en `reports/evals/` |
| Comparativa de modelos luna / terra (T056) | [evidence/evals-v2/t056/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/t056/README.md) y [model-selection.md](specs/002-incident-assistant-mvp/evidence/evals-v2/model-selection.md) (selección registrada: `gpt-6-luna` en Triage e Investigador) |
| Ejecución T055 con juez con procedencia | [evidence/evals-v2/t055/README.md](specs/002-incident-assistant-mvp/evidence/evals-v2/t055/README.md) |

**Estado real de T055 / SC-012c.** T055 figura como hecha en `tasks.md`, pero su propia evidencia advierte que: (a) el único cambio evaluado es el del **juez**, no el de los agentes; (b) fundamentación 78/84 (0,93) frente a 59/92 (0,64) mide el efecto del juez, no una mejora del sistema; (c) es una ejecución, un revisor y dataset sintético; (d) la revisión humana de la nueva muestra del juez estaba sin anotar en el momento de la evidencia, y la aceptación del responsable para SC-012c queda a su criterio. **Este README no declara SC-012c cumplido**; su consumo final corresponde a T061.

## 10. Datos: tres conjuntos independientes

| Conjunto | Ubicación | Uso | Volumen orientativo |
|---|---|---|---|
| **Operativo** | `data/operational/` (fuera de Git) | Exploración y demostración con la aplicación completa | ≈ 300–500 tickets (incremento 1); ≈ 1.000–3.000, orientativo 2.000 (incremento 2). Existe `synthetic-ops-v1.json` (2.000 sintéticos). |
| **De pruebas** | `data/samples/` y fixtures de `backend/tests/` | Pruebas automatizadas y ejemplos de importación | Pequeño (p. ej. fixture `fixture-i2d2`: 30 tickets). |
| **De evaluación** | `backend/evals/datasets/synthetic-v2/` | Evaluaciones de recuperación y del asistente | Corpus de 40 tickets históricos, 31 consultas base + 12 casos de ciclo KB, versionado y revisado por humano. |

Los volúmenes son **orientativos, no criterios de aceptación**. Los tres conjuntos son independientes: no se mezclan en una misma base salvo decisión explícita (ver [docs/entornos-docker.md](docs/entornos-docker.md)). **Tratamiento previo exigido a datos corporativos:** solo se usan datos reales **autorizados** y **tratados previamente** (reducción/anonimización de datos personales y secretos) antes de enviar texto a OpenAI. El sistema aplica además protección automática reutilizada de la feature 001, con limitaciones conocidas (ver abajo).

## 11. Limitaciones

- **P-06 — nombres de personas no anonimizados.** La protección de datos detecta categorías concretas, no es universal y **no anonimiza nombres de personas**; cualquier dato real debe estar autorizado y tratado antes de enviarse a OpenAI.
- **`store=false` no es Zero Data Retention (ZDR).** Se solicita al proveedor que no almacene las respuestas, pero eso no equivale a un acuerdo ZDR ni garantiza ausencia de retención (research R-03 y R-11; D-13).
- **Seguridad local (R-13, riesgo R8).** Autenticación local sin limitación de intentos, MFA ni TLS; solo `127.0.0.1`; contraseñas con scrypt (≥ 12 caracteres) y sesiones revocables. **No apto para implantación empresarial.**
- **Datos sintéticos ≠ RA-08.** Los datasets de evaluación y operativo sintéticos no acreditan la exigencia de datos reales del dominio con origen y autorización documentados; RA-08 sigue **pendiente**.
- **Latencia como línea base, no SLA.** Las duraciones medidas (p. ej. p50 de análisis de 9 134 ms en la ejecución T055) son observaciones de una ejecución sintética; no son un objetivo de rendimiento.
- Resultados de evaluación: una ejecución por configuración, dataset sintético, revisión humana de una muestra; la fundamentación depende del juez (acuerdo humano-juez 70 %, κ 0,22 en T054).
- El MVP no tiene chat, no escribe en ServiceNow ni expone importación por API.

## Estado y pendientes

| Elemento | Estado |
|---|---|
| T001–T061 | Marcadas como completadas en `tasks.md`; evidencias en `specs/002-incident-assistant-mvp/evidence/` (índice: [evidence/README.md](specs/002-incident-assistant-mvp/evidence/README.md)) |
| T045 (ciclo KB con proveedores reales) | Hecha: 5 tests passed en la suite `-m provider` de T059 |
| T059 suite completa y evidencias técnicas | Hecha: [evidence/final/README.md](specs/002-incident-assistant-mvp/evidence/final/README.md) y [coverage.md](specs/002-incident-assistant-mvp/evidence/final/coverage.md) (96 de 102 acreditados) |
| T060 recorrido de aceptación (SC-001, SC-014) | Hecha con salvedades: SC-001 acreditado con salvedades (paso 9 solo con prueba dirigida, sin capturas); **SC-014 no realizada** |
| T061 matriz académica | Hecha: [docs/academic-requirements.md §6.1](docs/academic-requirements.md) |
| SC-012c / T055 | **Pendiente**: no declarado cumplido (ver sección 9) |
| SC-014 | **No acreditado** |
| RA-08 (datos reales autorizados) | Pendiente |
| T135 y T141 de 001 | Pendientes en 001 |
| Vídeo de 2–3 min (RA-06) | Pendiente (externo al sistema) |

La feature **no se declara completamente cerrada** mientras SC-012c, SC-014 y RA-08 sigan pendientes. Observaciones abiertas del recorrido: contadores de los filtros Estado y Análisis (#1), recuperación con duplicados sintéticos y `top_k` 5 (#6) y análisis con 0 pasos y 0 causas (#7).

Estructura de la spec: [spec](specs/002-incident-assistant-mvp/spec.md) · [plan](specs/002-incident-assistant-mvp/plan.md) · [tasks](specs/002-incident-assistant-mvp/tasks.md) · [contratos](specs/002-incident-assistant-mvp/contracts/).
