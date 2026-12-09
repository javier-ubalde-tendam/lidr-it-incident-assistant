# Estimación previa a la ejecución (T053) — 2026-12-09

Base: corpus 40 tickets / 42 236 caracteres (≈ 13 k tokens por indexación), 31 consultas, 31 análisis
(Triage ≤ 4 iteraciones, Investigador ≤ 6), precios de `.env.example` (luna 0,1/0,5 USD/MTok; terra 1/5 USD/MTok;
embeddings sin precio en el repositorio ⇒ **desconocido**, referencia pública no verificada 0,02 USD/MTok).
Extrapolado desde la ejecución real de inc2-d2 (12 análisis: ≈ 300–550 k tokens de entrada, 40–80 k de salida).

| Concepto | Llamadas | Tokens | Coste previsto |
|---|---|---|---|
| Embeddings (4 indexaciones del corpus: retrieval + `main` + `search_down` + `kb_cycle`; 24 consultas de retrieval; ≈ 100 búsquedas de agentes) | ≈ 4 × (lotes) + ≈ 125 | ≈ 70 k | desconocido (≈ 0,001 USD si 0,02 USD/MTok) |
| Triage + Investigador (luna, low) | ≈ 260–310 típicas; máx. teórico ≈ 390 | entrada 0,8–1,4 M; salida 100–200 k | 0,13–0,25 USD |
| Juez (terra) | ≈ 150–250 (una por afirmación; nº real desconocido hasta ejecutar) | entrada ≈ 0,4–0,6 M; salida ≈ 30–60 k (razonamiento del juez no fijado) | 0,5–0,9 USD |
| **Total** | ≈ 450–650 | ≈ 1,4–2,3 M | **≈ 0,7–1,2 USD típico; ≤ 2 USD peor caso** |

Criterio de parada: consumo > 3× el techo (≈ 6 USD o > 7 M tokens) o tasa de fallos de proveedor anómala ⇒ detener y consultar.

**Corrección previa a la ejecución del asistente** (límites reales leídos del informe de retrieval): el Investigador admite 12 iteraciones y 14 llamadas a herramientas
(Triage 4/4), no 6. Techo teórico: ≈ 31 × (4 + 12) ≈ 500 llamadas LLM de agentes y entrada ≤ ≈ 7 M tokens (64 000 caracteres por llamada del Investigador) ⇒ ≤ ≈ 1 USD
con luna. El total típico se mantiene; el peor caso total sube a ≈ 2,5 USD, aún por debajo del criterio de parada.
