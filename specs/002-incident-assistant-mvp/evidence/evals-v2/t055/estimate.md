# Estimación previa (T055) — 2026-12-18

Referencia real de la línea base v2 (luna, juez terra): agentes ≈ 0,033 USD, juez ≈ 0,07 USD. Precios de `.env.example`, no verificados.
El único cambio frente a la línea base es el prompt del juez (algo más largo: ≈ +250 tokens de entrada por afirmación) y la procedencia por evidencia.

| Concepto | Llamadas | Tokens (entrada / salida) | Coste previsto |
|---|---|---|---|
| Embeddings (indexación en BD aisladas + búsquedas de agentes) | ≈ 1 lote de indexación + ≈ 54 | desconocido | **desconocido** (sin precio en el repositorio) |
| Triage (luna) | ≈ 50 | ≈ 100 k / 6 k | ≈ 0,013 USD |
| Investigador (luna) | ≈ 85 | ≈ 230 k / 11 k | ≈ 0,02 USD |
| Juez (terra, prompt nuevo) | ≈ 92 (±30 %) | ≈ 70 k–90 k / 5 k–7 k | ≈ 0,10–0,13 USD |
| **Total conocido** | ≈ 230 | | **≈ 0,13–0,17 USD** (referencia ≈ 0,10) |

Parada: consumo ≈ 1 USD o tasa de fallos del proveedor anómala. Una sola ejecución.
Árbol evaluado: HEAD aea3c1f533ad48e7992e9d4df8f8748667cab6df + cambios sin commit del juez (diff `git diff HEAD -- backend` sha256[:16] = 33c7ff79b8e54454).
