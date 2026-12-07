# Entorno `db-dev-synthetic` (2026-12-07) — demostración con datos mezclados

**Solo demostración/exploración.** Mezcla datos reales (Mendeley) y ficticios; no sirve para medir calidad de IA (T053/RA-08).
Proyecto Compose `db-dev-synthetic`, volumen propio, aislado de desarrollo (5432) y de los demás entornos.

| Parte | Origen | Tickets | Notas |
|---|---|---|---|
| `mendeley-helpdesk` | restauración de `data/db_backup/dump-Mendeley-incidents-202612071757.sql` (dump en formato custom, estaba en 0002) | 355 cerrados | embeddings copiados (no reindexados); resoluciones `synthetic_unreviewed`; sin equipo |
| `fixture-i2d2` | `batch-v2.json` | 30 (20 elegibles, 10 abiertos) | indexados: 960 tokens |
| `synthetic-ops-v1` | `data/operational/synthetic-ops-v1.json` (v3, sin avisos en notas) | 2.000 (1.375 elegibles, 625 abiertos) | indexados: 55.330 tokens |
| Fuera | `scenario-synthetic-only-v2.json` (FX-S-03) | — | permanece en `fixture-i2d2-synth` |

Migración 0003 aplicada a esta copia (la base de desarrollo también está en 0003, sin análisis). Índice: 1.750 fragmentos. Catálogo resultante: 16 categorías
(incluye «Ticket», «HD Service», «Deployment» de Mendeley junto a las sintéticas; «Deployment» y «Despliegue» coexisten) y 10 equipos.

| Servicio | Puerto host |
|---|---|
| PostgreSQL | 55436 |
| API | 18004 |
| UI | 18504 |

Usuarios: la copia conserva el usuario de Mendeley (credenciales desconocidas para el asistente) y un usuario técnico `verificador.dev` con contraseña
aleatoria descartada. Crea el tuyo:
```powershell
$env:POSTGRES_HOST_PORT = "55436"; $env:API_HOST_PORT = "18004"; $env:UI_HOST_PORT = "18504"
docker compose -p db-dev-synthetic run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
```

## Pasada de verificación (15 análisis, `gpt-6-luna`, razonamiento `low`; `db-dev-synthetic-verify.json`)
- 15/15 `completed`. 6 tickets de fixture, 6 de ops abiertos (uno por familia distinta) y 3 de Mendeley (con autorización expresa para enviar sus extractos).
- Triage propone categoría, prioridad y equipo del catálogo; Mendeley recibe antecedentes solo de Mendeley (`relevant_without_resolutions`, sin pasos por `synthetic_unreviewed`).
- Recomendaciones: pasos en 2 de 12 tickets no-Mendeley (`FX-E-06`, `SYN-00031`); 7 casos con resoluciones entregadas sin pasos. Menos que en `fixture-i2d2-ops` aislado (7/12): dependiente del modelo y de los antecedentes.
- `FX-G-01` pasa a `relevant_with_resolutions` (esperable: con ops el índice ya tiene antecedentes afines; los escenarios de fixture dejan de ser aislados).
- Hallazgo de catálogo: el Triage propuso a un ticket de Mendeley la categoría «Pagos» y el equipo «Payments Platform», valores del catálogo sintético. Es la consecuencia esperada de unificar.
- Consumo: 371.954 tokens de entrada, 13.055 de salida (≈ 0,05 USD, tarifas no verificadas); embeddings de indexación: 56.290 tokens. Ningún ticket tiene `summary`.

## Limpieza
`docker compose -p db-dev-synthetic down -v` (siempre con `-p`).
