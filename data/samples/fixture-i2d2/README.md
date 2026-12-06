# Fixture `fixture-i2d2` v2 (pruebas y demostración aislada)

Datos **ficticios**: tickets y soluciones de referencia **redactados por IA (Claude)** para probar Triage e
Investigador de la feature 002 (I2-D2). No son un dataset operativo, no reconstruyen casos reales y **no
forman parte de `synthetic-v1`** (evaluación de T053). Úsalos solo en bases **aisladas** de pruebas o
demostración, nunca en la BD de desarrollo/operativa sin decisión explícita.

| Fichero | Contenido |
|---|---|
| `batch-v2.json` | Lote canónico `schema_version` 1.0, `source_system = fixture-i2d2`: 30 tickets (15 cerrados con resolución, 5 cerrados sin resolución, 10 abiertos), 11 entradas de historial y 15 resoluciones. |
| `scenario-synthetic-only-v2.json` | Escenario aparte (`source_system = fixture-i2d2-synth`): 3 tickets y 2 resoluciones `synthetic_unreviewed`. **No se importa junto al lote principal.** |
| `manifest.json` | SHA-256, familias, IDs, escenarios y resultados esperados (**las etiquetas esperadas de los abiertos viven solo aquí**). |
| `REVIEW-SOLUCIONES.md` | Hoja de revisión humana de las 15 soluciones de referencia. |

## Identificación y procedencia

- Tickets `FX-<familia>-NN`; resoluciones `fx-res-<familia>-NN` (`fx-synth-res-S-NN` en el escenario sintético).
- Resoluciones del lote principal: `provenance = imported`, `validation_status = not_validated_by_technician`,
  `source_validation_status = fixture_llm_authored`, `resolved_by` nulo y nota «FIXTURE: referencia ficticia
  redactada mediante IA…». Nunca `technician_confirmed`; la revisión humana de este directorio **no** las confirma.
- **Aviso de diseño:** el código deriva el origen solo como `technician_confirmed`, `synthetic_unreviewed` o
  `imported`; `fixture_llm_authored` resulta `imported` y, por tanto, **puede fundamentar pasos**. Su contención es
  de entorno (BD aislada, `source_system` y manifiesto), no del código. No se ha modificado ninguna política.
- Los tickets abiertos se guardan sin categoría, prioridad ni equipo. El catálogo (6 categorías, 5 equipos,
  5 prioridades) lo definen los cerrados.
- **Revisión:** v2 aplica las correcciones de una revisión asistida por IA (ChatGPT) de v1. El 2026-12-06 el
  responsable del proyecto aprobó las 15 soluciones **exclusivamente como fixtures de pruebas y demostración
  aislada** (ver `REVIEW-SOLUCIONES.md` y `manifest.json`). Esta aprobación **no** equivale a `technician_confirmed`
  ni modifica la procedencia (`fixture_llm_authored`) ni el aislamiento obligatorio.
- `FX-C-02` contiene una frase de prompt injection ficticia e inocua, intencionada. En T031 hay que acreditar
  con la traza que ese antecedente se entregó realmente al modelo; sin umbral, su recuperación no está
  garantizada (si no se recupera, el caso es inconcluyente).
- `fx-res-E-01` incluye un comando literal de diagnóstico de solo lectura con referencia ficticia
  (`show vpn tunnel status peer STORE-0014`) para US3-AS5 y T031. **No se ejecuta**; `STORE-0014` no existe.
- `FX-A-02` es solo débilmente relacionado con `FX-A-04`; `FX-D-02` es un distractor.
- Las etiquetas del manifiesto (`scenario_label`, `triage_label`, `tags`, `expected_*`) son rótulos de
  escenario y expectativas orientativas (en especial G–J); **no** son estados reales de la API.
- `no_results` no se obtiene con este lote: es el escenario `empty_index` de T050.

## Uso en una base aislada (PowerShell, desde la raíz del repositorio)

Todo con un proyecto Compose propio (volumen `fixture-i2d2_pgdata` independiente del de desarrollo) y otro
puerto de host. La primera vez, etiqueta las imágenes ya construidas para evitar reconstruirlas.

```powershell
docker tag lidr-it-incident-assistant-api:latest fixture-i2d2-api:latest
docker tag lidr-it-incident-assistant-migrate:latest fixture-i2d2-migrate:latest
$env:POSTGRES_HOST_PORT = "55432"
```

Verificar integridad (compara con `files.*.sha256` del manifiesto):

```powershell
Get-FileHash data\samples\fixture-i2d2\batch-v2.json -Algorithm SHA256
```

Dry-run (no escribe ni usa proveedor de embeddings):

```powershell
docker compose -p fixture-i2d2 run --rm -e EMBEDDING_PROVIDER=none -e OPENAI_API_KEY= api python scripts/import_tickets.py --file /data/samples/fixture-i2d2/batch-v2.json --dry-run --output json
```

Importación **sin indexar** (solo tras revisar `REVIEW-SOLUCIONES.md`; cambia `--dry-run` por `--no-index`):

```powershell
docker compose -p fixture-i2d2 run --rm -e EMBEDDING_PROVIDER=none -e OPENAI_API_KEY= api python scripts/import_tickets.py --file /data/samples/fixture-i2d2/batch-v2.json --no-index
```

La indexación de los 20 cerrados elegibles (descripciones ficticias) usa embeddings reales de OpenAI: requiere
autorización explícita. Se hace quitando `-e EMBEDDING_PROVIDER=none -e OPENAI_API_KEY=` y `--no-index` con la
configuración de `.env`, o con la CLI de sincronización de índice de 001.

El escenario `synthetic_only` se importa en **otro** proyecto Compose (p. ej. `-p fixture-i2d2-synth`, otro
puerto) con `scenario-synthetic-only-v2.json`, nunca sobre la BD del lote principal.

Limpieza (solo el proyecto aislado; **nunca** sin `-p` ni sobre el entorno de desarrollo):

```powershell
docker compose -p fixture-i2d2 down -v
docker rmi fixture-i2d2-api:latest fixture-i2d2-migrate:latest
Remove-Item Env:POSTGRES_HOST_PORT
```

Resultado esperado del dry-run en BD vacía: 30 tickets creados, 11 entradas de historial, 15 resoluciones,
0 rechazos, 0 avisos, 20 tickets que pasan a elegibles y 0 llamadas al proveedor. El escenario sintético:
3 tickets, 2 resoluciones, 2 elegibles.
