# Evidencia inicial: recuperación semántica con OpenAI real

**Feature:** `001-ticket-import-indexing`  
**Fecha de ejecución declarada:** 2026-12-01  
**Repositorio/commit de referencia:** 23dc877
**Fuente del resultado:** resumen final de GitHub Copilot facilitado por el desarrollador. El log o JUnit original no está adjunto a este registro; si se conserva, incorporarlo como evidencia primaria tras verificar que no contiene secretos.  
**Entorno:** conjunto de tests opt-in `backend/tests/provider/test_provider_search.py`, seleccionados con `pytest -m provider`; PostgreSQL + pgvector y OpenAI real. El comando completo y la versión del entorno de la ejecución original no constan en el resumen.

## Modelo y conjunto de prueba

- **Proveedor:** OpenAI.
- **Modelo:** `openai:text-embedding-3-small@1536`.
- **Dimensionalidad:** 1536.
- **Corpus:** ocho tickets sintéticos con incidencias IT (sin datos corporativos reales).
- **Consulta de referencia:** el propio texto indexado, con `top_k=5` por defecto; un caso adicional de paráfrasis.
- **Autorización:** el desarrollador ejecutó explícitamente los tests con una clave de API real, sin mostrarla.

## Resultados reportados

| Test | Resultado declarado |
|---|---|
| `test_searching_with_the_indexed_text_returns_the_ticket_by_default_every_time` | PASS: 8/8 tickets encontrados dentro del Top-5 (100 % en este corpus) |
| `test_searching_by_ticket_excludes_it_and_returns_the_rest_ranked` | PASS: se excluye el ticket consultado |
| `test_a_paraphrase_finds_the_matching_ticket_first` | PASS: resultado esperado en Top-1 para la paráfrasis ensayada |
| `test_provider_contract_dimensions_batches_and_model_id` | PASS: 1536 dimensiones, 5 textos en tres lotes de tamaño 2, modelo esperado |
| `test_provider_contract_maps_authentication_errors_to_rejected` | PASS: credencial inválida produce `EmbeddingProviderRejected` |
| `test_provider_contract_maps_connection_errors_to_unavailable` | PASS: error de conexión produce `EmbeddingProviderUnavailable` |

**Resumen comunicado:** `6 passed` en **7,9 s**, aproximadamente **18 peticiones** a OpenAI y sin reintentos visibles. La cifra de peticiones es aproximada; no se dispone de medición de coste o tokens en esta evidencia.

## Trazabilidad y límites

- **SC-009a:** respaldado por la prueba de 8/8 consultas sobre su propio texto, con `top_k=5`. No implica una tasa de acierto del 100 % sobre incidencias reales.
- **RA-03:** evidencia parcial del funcionamiento de embeddings y recuperación semántica reales.
- **RA-05:** pendiente de la evaluación formal del retrieval (T135: Recall@K, Precision@K, MRR y línea base con dataset versionado).
- **T116:** test del proveedor real implementado y ejecutado según el informe de Copilot.
- **T141:** pendiente; requiere también ejecutar la evaluación formal de T135 y registrar ambos resultados en la línea base definitiva.
- No se ha evaluado todavía la calidad de las recomendaciones de los agentes.

## Evidencia primaria (si se conserva)

- JUnit/log original, **revisado para eliminar secretos**: [añadir referencia local a `reports/` si existe].
- Captura del resultado de la terminal: [opcional].

**Seguridad:** no adjuntar ni versionar `OPENAI_API_KEY`, `LOGFIRE_TOKEN`, `.env` o trazas con datos sensibles. El token Logfire expuesto anteriormente ya fue rotado por el desarrollador.
