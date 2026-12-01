# Contract — Interfaces de servicios reutilizables (Python)

**Requisitos**: FR-005, FR-024–FR-038 · MVP-12, RA-03 (parcial), MVP-05 · Constitution III, IV, V

Interfaces internas del paquete `incident_assistant` que esta feature implementa y que consumirán,
**sin cambios de contrato**, las features posteriores (tools de agentes, FastAPI, evals, MVP-13).
Se documentan firmas e invariantes; no son implementación.

Reglas de dependencia (Constitution III): `cli` → servicios → repositorios/ORM → PostgreSQL.
Los servicios no importan nada de `cli` ni de `api`. Los agentes futuros accederán solo a través de
tools que envuelvan `RetrievalService` y `ResolutionService`; **la importación no se expone como
tool** (FR-005).

## 1. Proveedor de embeddings (FR-032, MVP-12)

```python
class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str: ...        # "<provider>:<model>@<dims>", p. ej. "openai:text-embedding-3-small@1536"
    @property
    def dimensions(self) -> int: ...
    def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch: ...
    def embed_query(self, text: str) -> list[float]: ...

@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]           # mismo orden y longitud que `texts`
    input_tokens: int | None             # uso informado por el proveedor (coste, AC-05)
    requests: int

class EmbeddingProviderError(Exception): code: str
class EmbeddingProviderUnavailable(EmbeddingProviderError): ...   # red, timeout, 5xx, rate limit agotado → reintentable en otra ejecución
class EmbeddingProviderRejected(EmbeddingProviderError): ...      # auth, 4xx de validación → no reintentar en esta ejecución
```

Invariantes:

- Recibe **exclusivamente texto ya protegido** (sin secretos ni datos personales). La protección la
  aplica el llamador (`EmbeddingService`, `RetrievalService`), nunca el proveedor.
- `len(vector) == dimensions` y vectores no nulos; si no, `EmbeddingProviderRejected`.
- Agrupa en peticiones de `EMBEDDING_BATCH_SIZE`; reintentos y *timeout* según configuración.
- No registra textos en logs.
- Factoría `build_embedding_provider(settings) -> EmbeddingProvider | None` (`None` si
  `EMBEDDING_PROVIDER=none`). Implementación del MVP: `OpenAIEmbeddingProvider` (API de OpenAI,
  `text-embedding-3-small`, 1536 dims). Otros proveedores (p. ej. Azure OpenAI o un modelo local) se
  añadirían como nuevas implementaciones sin cambiar los servicios.
  El proveedor determinista de pruebas vive en `tests/support/` y no es seleccionable por configuración.

## 2. Protección de datos (FR-019, FR-019a, FR-020)

```python
class DataProtector:
    def mask_secrets(self, text: str) -> ProtectedText: ...        # antes de persistir (todos los campos de texto libre)
    def anonymize_for_external(self, text: str) -> ProtectedText: ...  # secretos + PII → texto indexable / enviado al proveedor

@dataclass(frozen=True)
class ProtectedText:
    text: str
    findings: tuple[ProtectionFinding, ...]   # categoría + nº de ocurrencias; nunca el valor

@dataclass(frozen=True)
class ProtectionFinding:
    kind: Literal["secret", "pii"]
    category: str                               # "password", "api_key", "private_key", "connection_string", "email", "phone", "national_id", "iban", "card", …
    occurrences: int
```

Invariantes: determinista (mismo texto ⇒ mismo resultado); idempotente
(`f(f(x)) == f(x)`); los marcadores (`[SECRET:<cat>]`, `[EMAIL]`, …) no son detectados de nuevo.

## 3. Segmentación y elegibilidad

```python
class Chunker:
    version: str                                  # "v1"
    def split(self, text: str) -> list[str]: ...  # texto ≤ CHUNK_MAX_CHARS ⇒ [text]; nunca devuelve fragmentos vacíos

class EligibilityPolicy:
    def is_eligible(self, *, status: TicketStatus, description: str, has_technician_confirmed_resolution: bool) -> bool: ...
```

## 4. Importación

```python
@dataclass(frozen=True)
class ImportRequest:
    tickets_file: Path | None
    history_file: Path | None
    resolutions_file: Path | None
    file_format: Literal["auto", "csv", "json"]
    source_system: str | None
    dry_run: bool
    index: bool = True
    encoding: str = "utf-8-sig"
    delimiter: str = ","
    max_records: int | None = None

class IngestionService:
    def run(self, request: ImportRequest) -> ImportReport: ...
    def refresh_ticket(self, ticket_id: int) -> EmbeddingSyncOutcome: ...   # contrato para MVP-13 (Flujo D): recalcula elegibilidad y delega en EmbeddingService
```

- `ImportReport` es el modelo Pydantic serializable a
  [import-report.schema.json](./import-report.schema.json).
- `run` no lanza excepciones por errores de datos: los refleja en el informe (`status`,
  `fatal_error`, `issues`). Solo propaga errores de programación.
- Lectores sustituibles: `BatchReader` (`CsvBatchReader`, `JsonBatchReader`; futuro
  `ServiceNowBatchReader`) → `RawBatch`.

## 5. Indexación (`EmbeddingService`: segmentación, generación y actualización de embeddings)

```python
class EmbeddingService:
    def plan_ticket(self, ticket: TicketState) -> IndexPlan: ...      # puro; usado por el dry-run
    def sync_tickets(self, ticket_ids: Iterable[int], *, job_id: UUID | None) -> EmbeddingSyncOutcome: ...
    def sync_pending(self, *, job_id: UUID | None, limit: int | None = None) -> EmbeddingSyncOutcome: ...
```

Invariantes (FR-024–FR-031):

- Solo genera unidades `description` y `summary` de tickets **elegibles en ese momento**.
- Solo llama al proveedor si la unidad falta, su `source_text_hash` cambió, o cambió el modelo o la
  versión del segmentador; en otro caso, 0 llamadas.
- Sustitución atómica por unidad (chunks antiguos fuera + nuevos dentro + estado `indexed`).
- Un fallo del proveedor deja la unidad `failed`/`pending` y no afecta a los datos del ticket.
- Si el proveedor no está disponible (`EmbeddingProviderUnavailable`), deja de intentarlo en el resto
  de la ejecución y contabiliza las unidades restantes como pendientes.

## 6. Búsqueda de antecedentes (FR-033–FR-035, FR-037)

```python
@dataclass(frozen=True)
class SearchRequest:
    text: str | None = None
    ticket_id: int | None = None                  # exactamente uno de text / ticket_id
    top_k: int | None = None                      # None ⇒ SEARCH_DEFAULT_TOP_K; 1..SEARCH_MAX_TOP_K
    min_similarity: float | None = None           # None ⇒ SEARCH_MIN_SIMILARITY (desactivado por defecto)

@dataclass(frozen=True)
class SimilarTicket:
    ticket_id: int
    source_key: str                               # "source_system:external_id"
    similarity: float                             # 1 - distancia coseno, 4 decimales
    matched_unit_type: Literal["description", "summary"]
    chunk_no: int
    excerpt: str                                  # del texto protegido, ≤ 300 caracteres

@dataclass(frozen=True)
class SearchResponse:
    status: Literal["results", "no_results"]
    results: list[SimilarTicket]
    embedding_model: str
    query_ticket_id: int | None

class RetrievalService:
    def search(self, request: SearchRequest) -> SearchResponse: ...
```

Errores: `TicketNotFound` (consulta por ticket inexistente), `InvalidSearchRequest`,
`EmbeddingProviderError` (propagado). Invariantes: ≤ `top_k`; sin repetir ticket; solo elegibles;
excluye `ticket_id` de la consulta; solo chunks del modelo activo; orden determinista.

## 7. Recuperación de resoluciones por ID (FR-036, FR-037)

```python
@dataclass(frozen=True)
class ResolutionView:
    resolution_id: int
    provenance: Literal["imported", "technician_confirmed"]
    validation_status: Literal["not_validated_by_technician", "technician_confirmed"]
    solution_text: str
    diagnosis: str | None
    notes: str | None
    version_no: int
    source_system: str | None
    external_id: str | None
    source_ordinal: int | None
    source_validation_status: str | None
    resolved_at_source: datetime | None
    resolved_by_source: str | None
    ingestion_job_id: UUID | None                 # lote de origen de la versión vigente
    confirmed_by_user_id: int | None
    confirmed_at: datetime | None

@dataclass(frozen=True)
class ResolutionLookup:
    status: Literal["found", "no_resolutions", "ticket_not_found"]
    ticket_id: int | None
    source_key: str | None
    resolutions: list[ResolutionView]

class ResolutionService:
    def get_ticket_resolutions(self, ticket_id: int) -> ResolutionLookup: ...
    def get_resolution_history(self, resolution_id: int) -> list[ResolutionVersionView]: ...
```

Consulta exclusivamente relacional (sin búsqueda semántica). Nunca devuelve contenido inventado ni
borradores de IA (no existen en esta feature). En esta feature `ResolutionService` solo expone
**lectura**; la operación de registro de resoluciones confirmadas por técnicos (KB-01, KB-02, KB-06)
se añadirá en la feature MVP-13 sobre esta misma clase (`docs/architecture.md` §4).

> **Nota para features posteriores**: el texto de resoluciones e historial conserva datos personales
> locales; antes de enviarlo a un proveedor LLM deberá pasar por `DataProtector.anonymize_for_external`.

## 8. Composición (inyección de dependencias)

`incident_assistant.bootstrap.build_dependencies(settings) -> AppDependencies` construye engine,
sesiones, `DataProtector`, `Chunker`, `EmbeddingProvider`, repositorios y servicios. Las CLIs aceptan
`main(argv, deps: AppDependencies | None = None)` para que los tests inyecten la base de datos de
prueba y el proveedor determinista sin *monkeypatching*.
