# Estimación previa (línea base synthetic-v2) — 2026-12-09

Referencia real T053: 31 análisis → 188 llamadas de agente (Triage 71, Investigador 117), 464 475 tokens de entrada / 20 933 de salida, 0,0213 USD (luna);
juez: 5 llamadas, 2 512 / 219 tokens. Precios de `.env.example` (luna 0,1/0,5; terra 1/5 USD/MTok), **no verificados**; embeddings sin precio en el repositorio.
Ahora: 43 análisis y, con la nota neutra, el Investigador puede proponer causas y pasos (más iteraciones, más salida y más afirmaciones que juzgar).

| Concepto | Llamadas | Tokens (entrada / salida) | Coste previsto |
|---|---|---|---|
| Embeddings (3 indexaciones: `main`, `search_down`, `kb_cycle` + 12 resoluciones confirmadas; ≈ 60–80 búsquedas de agentes) | ≈ 20–30 lotes + ≈ 70 | ≈ 50 k | desconocido (≈ 0,001 USD si 0,02 USD/MTok, no verificado) |
| Triage (luna, low) | ≈ 100–130 | 0,2–0,35 M / 12–25 k | 0,02–0,04 USD |
| Investigador (luna, low) | ≈ 200–330 | 0,5–1,2 M / 40–120 k | 0,07–0,2 USD |
| Juez (terra, low) | ≈ 150–350 (una por afirmación; ≈ 500 / 45 tokens por llamada en T053) | 0,08–0,2 M / 8–30 k | 0,1–0,4 USD |
| **Total** | ≈ 470–810 | ≈ 0,9–1,8 M entrada / 60–175 k salida | **≈ 0,2–0,7 USD típico; techo ≈ 2 USD** |

Techo teórico de agentes: 43 × (4 + 12) ≈ 690 llamadas, entrada ≤ ≈ 10 M tokens (≈ 1,3 USD con luna).
Criterio de parada: consumo > 3× el techo (≈ 6 USD) o tasa anómala de fallos del proveedor ⇒ detener y consultar.
