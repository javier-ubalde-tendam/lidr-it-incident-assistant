-- T062 paso 3: análisis de tickets Mendeley (19-21, código actual) frente a los del 2026-12-07 (13-15). Solo lectura, sin texto.
\pset footer off
SELECT a.id, t.external_id, a.status, a.triage_status, a.investigation_status, a.evidence_situation,
       a.has_valid_team_proposal AS equipo_valido, a.requested_at::timestamp(0) AS solicitado, a.duration_ms,
       a.config_snapshot->>'app_version' AS app, a.config_snapshot->'triage'->>'model' AS modelo,
       a.config_snapshot->>'embedding_model' AS embeddings, a.config_snapshot->>'top_k' AS top_k,
       a.input_tokens, a.output_tokens, a.estimated_cost_usd
  FROM analyses a JOIN tickets t ON t.id = a.ticket_id
 WHERE t.source_system = 'mendeley-helpdesk' ORDER BY a.id;
SELECT r.analysis_id, r.agent, r.status, r.model_returned, r.reasoning_effort, r.prompt_version, r.iterations,
       r.tool_calls_count, r.repair_attempts, r.input_tokens, r.output_tokens, r.estimated_cost_usd
  FROM agent_runs r WHERE r.analysis_id IN (SELECT a.id FROM analyses a JOIN tickets t ON t.id = a.ticket_id
                                             WHERE t.source_system = 'mendeley-helpdesk' AND a.id >= 19)
 ORDER BY 1, 2;
SELECT r.analysis_id, r.agent, c.seq, c.tool_name, c.outcome, c.result_status, c.result_count, c.embedding_requests
  FROM tool_calls c JOIN agent_runs r ON r.id = c.agent_run_id
 WHERE r.analysis_id IN (SELECT a.id FROM analyses a JOIN tickets t ON t.id = a.ticket_id
                          WHERE t.source_system = 'mendeley-helpdesk' AND a.id >= 19)
 ORDER BY 1, 2, 3;
SELECT s.analysis_id, s.source_kind, ts.source_system, count(*) AS fuentes, round(max(s.similarity)::numeric, 3) AS sim_max,
       round(min(s.similarity)::numeric, 3) AS sim_min, sum(CASE WHEN s.cited THEN 1 ELSE 0 END) AS citadas,
       string_agg(DISTINCT s.relevance, ',') AS relevancia, string_agg(DISTINCT s.validation_status, ',') AS validacion
  FROM analysis_sources s JOIN analyses a ON a.id = s.analysis_id JOIN tickets t ON t.id = a.ticket_id
  LEFT JOIN tickets ts ON ts.id = s.ticket_id
 WHERE t.source_system = 'mendeley-helpdesk' GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
SELECT a.id, jsonb_array_length(coalesce(a.investigation_result->'steps', '[]')) AS pasos,
       jsonb_array_length(coalesce(a.investigation_result->'possible_causes', '[]')) AS causas,
       jsonb_array_length(coalesce(a.investigation_result->'precedents', '[]')) AS antecedentes,
       a.investigation_result->>'evidence_level' AS nivel_evidencia,
       a.triage_result->'category'->>'value' AS categoria_propuesta,
       a.triage_result->'assignment_group'->>'value' AS equipo_propuesto
  FROM analyses a JOIN tickets t ON t.id = a.ticket_id WHERE t.source_system = 'mendeley-helpdesk' ORDER BY a.id;
SELECT 'chunks_mendeley' AS control, count(*) FROM index_chunks c JOIN tickets t ON t.id = c.ticket_id WHERE t.source_system = 'mendeley-helpdesk'
UNION ALL SELECT 'unidades_no_description_summary', count(*) FROM index_chunks WHERE unit_type NOT IN ('description', 'summary');
