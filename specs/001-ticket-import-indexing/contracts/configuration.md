# Contract — Configuración por variables de entorno

**Requisitos**: FR-032, FR-033, FR-042 · Constitution V (secretos fuera de Git) · RA-06

Cargadas con `pydantic-settings` desde el entorno (en Docker Compose, desde `.env`, que **no** se
versiona). `.env.example` (versionado) se ampliará con estas claves **sin valores secretos**.

| Variable | Defecto | Descripción |
|---|---|---|
| `POSTGRES_DB` | `incidents` | Base de datos (servicio `db`). |
| `POSTGRES_USER` | `incidents` | Usuario (servicio `db`). |
| `POSTGRES_PASSWORD` | — (obligatoria) | Contraseña local; nunca en Git. |
| `POSTGRES_HOST_PORT` | `5432` | Puerto publicado en `127.0.0.1` del host. |
| `DATABASE_URL` | — (obligatoria) | `postgresql+psycopg://incidents:<pwd>@db:5432/incidents` (en Compose) o `@localhost:5432` (desde el host). |
| `TEST_DATABASE_ADMIN_URL` | derivada de `DATABASE_URL` (base `postgres`) | Conexión con permiso `CREATEDB` para crear bases temporales de test. |
| `EMBEDDING_PROVIDER` | `openai` | `openai` \| `none` (persistir sin indexar). |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Modelo aprobado (P-01). |
| `EMBEDDING_DIMENSIONS` | `1536` | Debe coincidir con `VECTOR(n)` del esquema; se valida al arrancar. |
| `EMBEDDING_BATCH_SIZE` | `64` | Textos por petición. |
| `EMBEDDING_TIMEOUT_SECONDS` | `30` | Timeout por petición. |
| `EMBEDDING_MAX_RETRIES` | `3` | Reintentos del SDK con *backoff*. |
| `OPENAI_API_KEY` | — | Obligatoria si `EMBEDDING_PROVIDER=openai` y la ejecución indexa o busca. |
| `CHUNK_MAX_CHARS` | `2000` | Tamaño máximo de fragmento. |
| `CHUNK_OVERLAP_CHARS` | `200` | Solapamiento entre fragmentos. |
| `IMPORT_MAX_RECORDS` | `10000` | Tickets máximos por lote (FR-042). |
| `IMPORT_MAX_FILE_MB` | `50` | Tamaño máximo por fichero. |
| `IMPORT_DEFAULT_TIMEZONE` | `UTC` | Zona para fechas sin zona (IANA, p. ej. `Europe/Madrid`). |
| `SEARCH_DEFAULT_TOP_K` | `5` | Resultados por defecto (FR-033). |
| `SEARCH_MAX_TOP_K` | `50` | Máximo admitido. |
| `SEARCH_MIN_SIMILARITY` | vacío (desactivado) | Umbral opcional 0..1; sin valor por defecto inventado (Principio I). |
| `SEARCH_EXCERPT_CHARS` | `300` | Longitud máxima del extracto. |
| `LOG_LEVEL` | `INFO` | Nivel de log. |
| `LOG_FORMAT` | `json` | `json` \| `text`. |

Validación al arrancar: configuración incoherente (p. ej. proveedor `openai` sin `OPENAI_API_KEY` en
una ejecución que necesita indexar o buscar) ⇒ error explícito sin exponer valores. Los valores de las
variables secretas nunca se registran ni se imprimen.

`LOGFIRE_TOKEN` (presente en el `.env` actual) **no** es utilizado por esta feature (ver P-15 en
[plan.md](../plan.md#decisiones-pendientes-de-aprobación)).
