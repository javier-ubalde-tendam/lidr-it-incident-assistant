# T045 — ejecución focalizada con proveedores reales (desarrollo; no es evidencia, CU1)

- Fecha: 2026-12-08T12:30Z · autorizada por el responsable del proyecto.
- Comando: `docker compose -f docker-compose.yml -f reports/inc2-d2/provider.override.yml --profile test run --rm --build -e REPORTS_DIR=/reports/inc4-a/t045-focused ... test pytest tests/provider/test_provider_kb_cycle.py -m provider`
- Resultado: **5 passed** (exit 0). Informes en `reports/inc4-a/t045-focused/` (`pytest.log`, `junit.xml`, `provider-consumption.json`).
- Comprobado: alta en X ⇒ `indexed` con solo `description`/`summary`; corrección sin cambio de texto ⇒ `unchanged` con 0 `embedding_call`; el análisis de Y (`completed`, `relevant_with_resolutions`) cita la resolución de X con procedencia `technician_confirmed` y `version_no = 2`; índice sin textos de resoluciones ni de agentes; `sync_index --pending` recupera la indexación pendiente (1 ticket, 0 fallos, 0 pendientes).
- Consumo: LLM `gpt-6-luna` (Triage + Investigador) 10 617 tokens de entrada y 576 de salida, coste estimado 0,000799 USD, 9,1 s; embeddings `text-embedding-3-small@1536`: 6 llamadas, 171 tokens.
- La evidencia formal es la ejecución completa de `-m provider` de T059.
