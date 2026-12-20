-- Consulta de solo lectura del entorno de desarrollo (proyecto Compose por defecto). Sin texto de tickets.
\pset footer off
SELECT 'alembic' AS dato, version_num AS valor FROM alembic_version;
SELECT source_system, count(*) AS tickets FROM tickets GROUP BY 1 ORDER BY 1;
SELECT status, count(*) AS tickets_mendeley FROM tickets WHERE source_system = 'mendeley-helpdesk' GROUP BY 1 ORDER BY 1;
SELECT d.unit_type, d.status, d.embedding_model, d.chunker_version, count(*) AS documentos, sum(d.chunk_count) AS chunks
  FROM index_documents d JOIN tickets t ON t.id = d.ticket_id
 WHERE t.source_system = 'mendeley-helpdesk' GROUP BY 1,2,3,4 ORDER BY 1,2;
SELECT c.unit_type, count(*) AS chunks, count(c.embedding) AS con_embedding, min(vector_dims(c.embedding)) AS dims
  FROM index_chunks c JOIN tickets t ON t.id = c.ticket_id
 WHERE t.source_system = 'mendeley-helpdesk' GROUP BY 1 ORDER BY 1;
SELECT r.provenance, r.validation_status, v.source_validation_status, count(*) AS resoluciones_vigentes
  FROM ticket_resolutions r JOIN ticket_resolution_versions v ON v.resolution_id = r.id AND v.is_current
  JOIN tickets t ON t.id = r.ticket_id
 WHERE t.source_system = 'mendeley-helpdesk' GROUP BY 1,2,3 ORDER BY 1,2,3;
SELECT j.started_at::timestamp(0) AS inicio, j.status, j.records_read, j.tickets_created, j.tickets_updated, j.tickets_unchanged,
       j.records_rejected, j.tickets_indexed, j.embedding_model, j.embedding_requests, j.embedding_input_tokens, j.app_version
  FROM ingestion_jobs j WHERE j.source_system_param = 'mendeley-helpdesk' ORDER BY j.started_at;
SELECT count(*) AS analisis_de_tickets_mendeley, min(a.requested_at)::date AS desde, max(a.requested_at)::date AS hasta
  FROM analyses a JOIN tickets t ON t.id = a.ticket_id WHERE t.source_system = 'mendeley-helpdesk';
