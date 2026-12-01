// Read-only Aura query. A recorded turn is a user prompt, assistant tool calls,
// and final response. Compare with every subsequent Cypher submission in that exchange.
// Transport ordering is evidence of submission, not proof of causal reuse.
// The turn association is a candidate inferred from the next saved exchange;
// concurrent chats on the same connection can make that boundary ambiguous.
MATCH (memory:CaptureConnection)-[:HAS_EVENT]->(request:CaptureEvent {kind:'request'})
WHERE request.canonical_tool = 'recall_context'
MATCH (request)-[:FOR_CALL]->(:CaptureCall)<-[:FOR_CALL]-(response:CaptureEvent {kind:'response'})
WITH memory, request, response, apoc.convert.fromJsonMap(response.payload).response.result AS envelope
WITH memory, request, response,
     coalesce(envelope.structuredContent,
       head([c IN envelope.content WHERE c.type = 'text' AND trim(c.text) STARTS WITH '{' | apoc.convert.fromJsonMap(c.text)])) AS recalled
WHERE recalled.scope.mcp_source_id IS NOT NULL
  AND any(m IN recalled.matches WHERE any(q IN m.queries WHERE q.cypher IS NOT NULL))
// A subsequent record_turn on this memory connection supplies the session and
// exchange boundary. No boundary means the assistant turn cannot be established.
CALL (memory, response) {
  OPTIONAL MATCH (memory)-[:HAS_EVENT]->(saved:CaptureEvent {kind:'request'})
  WHERE saved.canonical_tool = 'record_turn'
    AND datetime(saved.timestamp) > datetime(response.timestamp)
  WITH saved ORDER BY datetime(saved.timestamp), saved.id LIMIT 1
  RETURN saved, apoc.convert.fromJsonMap(saved.payload).arguments AS exchange
}
CALL (memory, response, saved, recalled) {
  OPTIONAL MATCH (domain:CaptureConnection)-[:HAS_EVENT]->(submitted:CaptureEvent {kind:'request'})
                 -[:SUBMITTED_QUERY]->(execution:ContextQuery)
  WHERE domain.username = memory.username AND domain.agent = memory.agent
    AND domain.project = recalled.scope.project
    AND domain.server = recalled.scope.mcp_source_id
    AND datetime(submitted.timestamp) > datetime(response.timestamp)
    AND datetime(submitted.timestamp) < datetime(saved.timestamp)
  WITH submitted, execution ORDER BY datetime(submitted.timestamp), submitted.id
  RETURN submitted, execution
}
// Corroborate the transport interval with the saved message turn. Keep every
// candidate visible: concurrent chats/identical prompts can make this ambiguous.
CALL (memory, exchange, execution) {
  OPTIONAL MATCH (session:ContextSession)-[:HAS_TURN]->(turn:ContextTurn)
  MATCH (turn)-[:HAS_MESSAGE]->(prompt:ContextMessage {kind:'prompt'})
  MATCH (turn)-[:HAS_MESSAGE]->(answer:ContextMessage {kind:'final_response'})
  WHERE session.session_id = exchange.session AND session.source = memory.agent
    AND session.username = memory.username
    AND prompt.body = exchange.prompt AND answer.body = exchange.response
  OPTIONAL MATCH (turn)-[:HAS_MESSAGE]->(tool:ContextMessage {kind:'tool_call'})
                 -[:EXECUTES_QUERY]->(reported:ContextQuery)
  WHERE reported.cypher = execution.cypher
  OPTIONAL MATCH (turn)-[:HAS_REASONING]->(reasoning:ContextReasoning)
  RETURN collect(DISTINCT {turn_id:turn.id, session_id:session.session_id,
      submission_reported_in_turn:tool IS NOT NULL,
      rationale:tool.rationale, reasoning_summary:reasoning.summary}) AS turn_candidates
}
UNWIND recalled.matches AS intent
UNWIND intent.queries AS returned
WITH memory, response, recalled, saved, submitted, execution, turn_candidates, returned
WHERE returned.cypher IS NOT NULL AND NOT coalesce(returned.retrieval_required,false)
CALL (returned, turn_candidates, execution) {
  OPTIONAL MATCH (t:ContextTurn)-[:HAS_MESSAGE]->(m:ContextMessage)
                 -[:EXECUTES_QUERY]->(q:ContextQuery)-[reuse:REPORTED_REUSE_OF]->(original:ContextQuery)
  WHERE original.id = returned.id AND q.cypher = execution.cypher
    AND t.id IN [candidate IN turn_candidates | candidate.turn_id]
  RETURN collect(DISTINCT reuse{.kind, .validation, query_id:q.id,
      rationale:m.rationale}) AS reported_reuse_claims
}
RETURN memory.username AS os_user, memory.agent AS agent,
       recalled.scope.project AS project, recalled.scope.mcp_source_id AS mcp_source,
       response.id AS recall_response_id, response.timestamp AS recalled_at,
       returned.id AS recalled_query_id, returned.cypher AS recalled_cypher,
       returned.parameters AS recalled_parameters,
       submitted.id AS submission_event_id, submitted.timestamp AS submitted_at,
       execution.cypher AS submitted_cypher, execution.parameters AS submitted_parameters,
       CASE WHEN saved IS NULL THEN 'turn_boundary_not_captured'
            WHEN execution IS NULL THEN 'no_submission_observed_before_turn_save'
            WHEN returned.cypher = execution.cypher THEN 'identical_cypher_submitted_in_exchange'
            ELSE 'different_cypher_submitted_in_exchange' END AS finding,
       CASE WHEN size(turn_candidates) = 1 THEN 'single_candidate_from_saved_exchange'
            WHEN size(turn_candidates) = 0 THEN 'message_turn_not_linked'
            ELSE 'ambiguous_message_turn' END AS turn_mapping,
       turn_candidates, reported_reuse_claims,
       'Text equality and event order do not distinguish reuse from identical regeneration' AS interpretation
ORDER BY recalled_at, recalled_query_id, submitted_at;
