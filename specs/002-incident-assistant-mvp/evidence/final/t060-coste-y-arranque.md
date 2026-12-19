# T060 — Aviso de ejecución, coste estimado y arranque

## Aviso
La Fase 2 **requiere ejecución humana** en Windows 11 + Docker Desktop y **cada análisis llama a OpenAI (coste real)**. No se lanza ningún análisis sin autorización explícita del responsable.

## Estado del entorno al preparar (solo lectura)
- Contenedores del proyecto de desarrollo listados como detenidos (`api`, `ui`, `db`, `migrate` en `Exited`); en una comprobación posterior el daemon de Docker Desktop no respondía. **No se pudo comprobar** migraciones ni usuario de demostración sin arrancar la BD; no se ha arrancado nada ni se ha tocado ningún volumen. Antes de empezar: abrir Docker Desktop y comprobar con `docker compose ps -a` y, tras `up -d db`, `docker compose run --rm migrate` (idempotente) y `docker compose run --rm api python scripts/manage_users.py list`.

## Modelos (valores por defecto de `.env.example`)
Triage `gpt-6-luna`; Investigador `gpt-6-luna` (selección T056); embeddings `text-embedding-3-small`. `gpt-6.1-terra` solo para el juez de evaluación (no interviene en el recorrido).

## Estimación de coste (orientativa)
Referencia medida en T053 (n = 31 análisis, `evidence/evals/README.md`): Triage + Investigador ≈ 0,0213 USD en 31 análisis ≈ **≈ 0,0007 USD por análisis** (luna, precios de `.env.example` no verificados); embeddings no registrados (orden ≈ 0,001 USD por tanda, no verificado).
- Recorrido completo (≈ 3–6 análisis + registro de resolución + búsquedas): **≈ 0,01–0,02 USD**.
- Con repeticiones, escenario C y SC-014: **< 0,10 USD** en conjunto. Peor caso por análisis con los límites configurados: varios múltiplos de la media, sigue muy por debajo de 0,1 USD.
- Criterio de parada propuesto: > 0,50 USD acumulado o tasa anómala de fallos de proveedor ⇒ parar y consultar.

## Comandos de arranque (quickstart §2 / README §4–5, desde la raíz)
```powershell
docker compose build
docker compose up -d db
docker compose run --rm migrate
docker compose run --rm api python scripts/import_tickets.py --file /data/samples/tickets-initial.json
docker compose run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"
docker compose up -d api ui
```
`OPENAI_API_KEY` solo en `.env` (no se imprime ni se pega en chat). Para no tocar la BD de desarrollo, anteponer `-p t060` a cada `docker compose` y definir puertos distintos (`API_HOST_PORT`, `UI_HOST_PORT`, `POSTGRES_HOST_PORT`); ver `docs/entornos-docker.md`. UI: http://127.0.0.1:8501.
