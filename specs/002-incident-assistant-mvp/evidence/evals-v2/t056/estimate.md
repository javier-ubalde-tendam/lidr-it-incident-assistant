# Estimación previa (T056) — 2026-12-18

Referencia real de la línea base v2 con luna. Precios de `.env.example` (luna 0,1/0,5; terra 1/5 USD/MTok), no verificados.
Terra puede emitir más tokens de razonamiento y más iteraciones; se asume 1×–2,5× los tokens de luna.

| Concepto | Llamadas | Tokens (entrada / salida) | Coste previsto |
|---|---|---|---|
| Embeddings (indexación en 4 BD aisladas + ≈ 54 búsquedas de agentes) | ≈ 4 lotes × indexación + ≈ 54 | desconocido | **desconocido** (sin precio en el repositorio) |
| Triage (terra) | ≈ 103 (90–130) | ≈ 204 k–510 k / 12 k–30 k | 0,26–0,66 USD |
| Investigador (terra) | ≈ 169 (150–230) | ≈ 466 k–1,2 M / 22 k–56 k | 0,58–1,5 USD |
| Juez (terra, igual que la línea base) | ≈ 92 (±30 % según nº de afirmaciones) | ≈ 45 k–60 k / 5 k–7 k | ≈ 0,07–0,10 USD |
| **Total conocido** | ≈ 365–450 | | **≈ 0,9–2,3 USD típico (1,0–2,7 autorizado)** |

Parada obligatoria: consumo ≈ 5 USD, aproximación a ese valor o tasa de fallos del proveedor anómala.
