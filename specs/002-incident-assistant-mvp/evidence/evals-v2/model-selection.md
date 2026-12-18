# Selección de modelo por agente (T056) — BORRADOR para el responsable

> Borrador con datos de `t056/`. **No es una decisión.** Sin *routing* ni *fallback*. No se ha modificado `.env.example`. Sintético, una ejecución por configuración; la fundamentación está sesgada por el juez (T054) y solo es relativa.

## Datos (luna → terra, n/d)
| | Triage | Investigador |
|---|---|---|
| Calidad | categoría 43/43 → 42/43; prioridad 36/43 → 34/43 (abst. 2 → 8); equipo 41/43 → 37/43 (abst. 1 → 6); condicionado a respondidas: prioridad 36/41 → 34/35, equipo 41/42 → 37/37 | recuperación 34/34 igual; citas inválidas 0 en ambos; afirmaciones 92 → 163 |
| Fundamentación (sesgada, relativa) | — | 59/92 (0,641) → 109/163 (0,669) |
| Latencia p50/p95 (ms) | 4046/6977 → 5658/8391 | 6227/12 015 → 12 334/13 430 |
| Coste | 0,0121 → 0,1045 USD | 0,0205 → 0,2177 USD |
| Observaciones | terra se abstiene más sin evidencia | terra más afirmaciones; no cita `fixture_llm_authored` como motivo de insuficiencia |

## Opciones
| Agente | Opciones | Decisión | Motivación |
|---|---|---|---|
| Triage | `gpt-6-luna` / `gpt-6.1-terra` | gpt-6-luna | gpt-6-luna |
| Investigador | `gpt-6-luna` / `gpt-6.1-terra` | gpt-6-luna | gpt-6-luna |

Combinaciones mixtas no medidas (solo se ejecutó luna/luna y terra/terra).

Firma del responsable: Javier Ubalde · Fecha: 18/12/2026
