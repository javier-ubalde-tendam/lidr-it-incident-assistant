# Aceptación manual del incremento 2 (T032) — instrucciones

**Estado: PENDIENTE.** Nada de lo siguiente se da por superado hasta que lo confirme el responsable.
Entorno aislado (nunca el de desarrollo con los 355 tickets de Mendeley). Los datos son la fixture
ficticia `fixture-i2d2` v2 (referencias redactadas por IA; no son `technician_confirmed`).

| Entorno | Proyecto Compose | Datos | PostgreSQL | API | UI |
|---|---|---|---|---|---|
| Principal | `fixture-i2d2` | `batch-v2.json` (30 tickets, 20 elegibles indexados) | 55432 | 18000 | 18501 |
| Solo sintéticas | `fixture-i2d2-synth` | `scenario-synthetic-only-v2.json` (3 tickets, 2 elegibles) | 55434 | 18001 | 18502 |

Las bases ya están migradas (0003) e indexadas. Antes de arrancar `api`/`ui` define las variables del
entorno elegido (PowerShell, desde la raíz del repositorio):

```powershell
$env:POSTGRES_HOST_PORT = "55432"; $env:API_HOST_PORT = "18000"; $env:UI_HOST_PORT = "18501"
docker compose -p fixture-i2d2 run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
docker compose -p fixture-i2d2 up -d api ui
```

La contraseña se introduce de forma interactiva (no se comparte en conversaciones). `UI`: `http://127.0.0.1:18501`.
Para cambios de entorno usa **siempre** `-p fixture-i2d2` (o `-p fixture-i2d2-synth`).

## Regresión A (consulta sin IA; marcar `[ ]` al comprobarlo)

1. Anota marca de tiempo y recuentos (comando de quickstart A con `-p fixture-i2d2`, y además
   `SELECT count(*) FROM analyses`, `agent_runs`, `tool_calls`).
2. Identificación errónea ⇒ mensaje genérico; correcta ⇒ acceso. Filtrar, paginar, abrir un ticket
   (p. ej. `FX-E-01`): resoluciones con procedencia «importada».
3. Repite los recuentos: idénticos; `docker compose -p fixture-i2d2 logs api --since <marca> | Select-String "llm_call|embedding_call"` sin coincidencias.

## B. Análisis (coste real: ≈ 8–10 llamadas LLM por análisis; usa pocos tickets)

Casos sugeridos en el entorno principal: `FX-A-04` (stock, antecedentes con resolución) y `FX-E-06`
(comando histórico de solo lectura mostrado como referencia citada, **no se ejecuta**). Verifica lo
esperado de quickstart B (estados, ≥ 1 invocación `executed` por etapa, traza con modelo
solicitado/devuelto y razonamiento, citas con versión, ticket original intacto, 409 al repetir el clic
en curso, sin textos de tickets en la traza).

## C. Evidencia insuficiente

- `FX-G-01`: índice no vacío, sin antecedentes relevantes ⇒ `insufficient_relevance` esperable (orientativo).
- `FX-F-04`: `relevant_without_resolutions` esperable (orientativo): sin pasos, causas posibles citando el ticket.
- `search_failed`: reiniciar `api` con `EMBEDDING_PROVIDER=none` (`docker compose -p fixture-i2d2 run`/`up` con `-e`) y analizar ⇒ `search_failed`
  y triage conservado; restaurar después.
- Entorno `fixture-i2d2-synth`, ticket `FX-S-03`: solo sintéticas ⇒ sin pasos y con el aviso fijo.

## G. Usuario desactivado

```powershell
docker compose -p fixture-i2d2 run --rm api python scripts/manage_users.py deactivate --username demo.tecnico
```

La siguiente acción de la UI devuelve a la pantalla de identificación.

## Limpieza (solo proyectos aislados)

```powershell
docker compose -p fixture-i2d2 down -v ; docker compose -p fixture-i2d2-synth down -v ; docker compose -p fixture-i2d2-prov down -v
```

## Registro de ejecución manual
- **Regresión A (2026-12-07):** recorrido en UI realizado y confirmado por el responsable. Recuentos antes/después idénticos
  (`30|11|15|15|20|20|0|0|0|1`; `analyses`, `agent_runs`, `tool_calls` = 0); 64 eventos `http_request` y 0 `llm_call`/`embedding_call`
  en los logs de la API desde `2026-12-07T10:11:52Z`. Línea base: `reports/inc2-d2/manual-A-baseline.txt`.
- **Escenario B (2026-12-07):** análisis de `FX-A-04` (id 1) y `FX-E-06` (id 2) desde la UI, ambos `completed` con
  `relevant_with_resolutions`; confirmado por el responsable que se cumple lo esperado de quickstart B. Comprobación en BD:
  `tickets.summary` sin valores, `index_chunks` sin cambios (20), 14 eventos `llm_call` en los logs de la API.
- **C — `search_failed` (2026-12-07):** `api` principal reiniciada con `EMBEDDING_PROVIDER=none` (LLM operativo); análisis de `FX-J-01`
  (id 3): `completed`, triage y investigación `completed`, `evidence_situation = search_failed`. Confirmado por el responsable en la UI
  (triage conservado, traza con búsqueda fallida). `api` restaurada con `EMBEDDING_PROVIDER=openai`.
- **C — `FX-S-03` (2026-12-07, entorno `fixture-i2d2-synth`):** análisis id 1 `completed`, `evidence_situation = relevant_without_resolutions`,
  2 fuentes de resolución entregadas (sintéticas); confirmado por el responsable (sin pasos, aviso fijo de solo sintéticas).
- **C — `FX-G-01` y `FX-F-04`:** pendientes de recorrido manual en el entorno principal.
- **G — usuario desactivado (2026-12-07):** `demo.tecnico` desactivado (`is_active = false` en BD); la siguiente acción de la UI devolvió a la
  identificación con «Su sesión ha caducado o ya no es válida. Identifíquese de nuevo.». Confirmado por el responsable.
  Nota: en BD no constan análisis de `FX-G-01` ni `FX-F-04` (solo ids 1–3), por lo que esos dos recorridos de C siguen pendientes.
- **C — `FX-G-01` y `FX-F-04` (2026-12-07):** análisis id 4 (`FX-G-01`: `completed`, `insufficient_relevance`) e id 5 (`FX-F-04`: `completed`,
  `relevant_without_resolutions`), coincidentes con lo esperado (orientativo). Valoración del responsable: «parece todo ok». Comprobación en BD:
  `tickets.summary` sin valores e `index_chunks` sin cambios (20).

## Resumen del recorrido manual (pendiente de confirmación formal)
A, B, C (`search_failed`, `FX-S-03`, `FX-G-01`, `FX-F-04`) y G recorridos y valorados como correctos por el responsable el 2026-12-07.
**La aceptación manual no se declara superada hasta que el responsable la confirme expresamente.**

## Confirmación formal
El 2026-12-07 el responsable confirma expresamente **OK** los escenarios A, B, C y G de la aceptación manual del incremento 2.
Siguen pendientes de T032: ampliación del dataset operativo y `exploratory-notes.md`.
