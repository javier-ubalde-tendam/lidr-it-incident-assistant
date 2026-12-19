# T060 — Checklist SC-014 (persona que solo dispone del README)

> **Estado: PREPARADA, NO EJECUTADA.** SC-014: una persona que solo dispone del README arranca el sistema completo, provisiona un usuario de demostración y ejecuta el recorrido de aceptación en su primer intento. Relacionados: FR-003, FR-048, RA-01 (README completo), RA-06/MVP-10.

## Preparación del observador

- ☐ Persona participante: ____ (rol; no consta ningún dato personal más). ☐ No ha participado en el desarrollo ni ha visto el quickstart ni esta checklist.
- ☐ Máquina Windows 11 + Docker Desktop + Git + PowerShell. Clon limpio del commit: ____ (`git rev-parse --short HEAD`). Entorno aislado de desarrollo (clon aparte o proyecto Compose `-p` distinto) para no tocar la BD de desarrollo.
- ☐ Único material permitido: `README.md`. Sin ayuda verbal, sin quickstart, sin spec, sin chat con el desarrollador. El observador solo cronometra y anota; no ayuda.
- ☐ `OPENAI_API_KEY` facilitada **fuera del repositorio** por el responsable (nunca en chat ni capturas). Se informa a la persona de que los análisis cuestan.
- ☐ Definición de «primer intento»: sin repetir pasos tras un error ni reiniciar desde cero; un comando fallido corregido releyendo el README cuenta como **desviación** y se anota (decisión de si invalida: ____).

## Pasos (marcar solo lo observado)

| # | Paso según README | Esperado | Hora | OK a la primera | Observaciones / lo que no entendió |
|---|---|---|---|---|---|
| 1 | §3 Requisitos previos: identifica lo necesario | Entiende prerrequisitos y coste de la clave | | ☐ | |
| 2 | §4 `Copy-Item .env.example .env` y completa variables | `.env` correcto sin ayuda; sin copiar `.env` a ninguna conversación | | ☐ | |
| 3 | `docker compose build` | Termina sin error | | ☐ | |
| 4 | `up -d db`, `run --rm migrate` | Migraciones 0001–0005 en verde | | ☐ | |
| 5 | Importación de `tickets-initial.json` | Código 0 | | ☐ | |
| 6 | `up -d api ui`; `/health` y UI en `127.0.0.1` | `ok`; pantalla de identificación | | ☐ | |
| 7 | §5 Provisión de usuario (`manage_users.py create`) | `created user id=…`; contraseña ≥ 12 caracteres | | ☐ | |
| 8 | §6 Recorrido: identificarse, listar/filtrar, abrir ficha | Sin ayuda | | ☐ | |
| 9 | Analizar; revisar triage, antecedentes, citas, traza | Análisis terminal | | ☐ | |
| 10 | Aprobar/modificar/rechazar; registrar resolución | Registrados | | ☐ | |
| 11 | Analizar un ticket similar y ver la resolución citada | «confirmada por técnico» | | ☐ | |

Tiempo total (arranque → fin del recorrido): ____ · intervenciones del observador: ____ (esperado 0) · errores y confusiones: ____

## Observación sobre el README

El README (§6) incluye el aviso «T060 no realizada». Si SC-014 se acredita, el responsable decide si actualizar ese aviso (requiere tarea/autorización propia: T060 solo toca `evidence/final/`, `tasks.md` y `coverage.md`).

## Veredicto (responsable)

☐ SC-014 acreditado · ☐ parcial (motivo): ____ · ☐ no acreditado. Fecha: ____
