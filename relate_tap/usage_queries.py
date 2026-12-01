"""Read-only enterprise analytics: preserve evidence boundaries and deduplicate IDs."""
PROJECT_SESSIONS = '''MATCH(p:ContextProject)-[:HAS_SESSION]->(s:ContextSession)
OPTIONAL MATCH(s)-[:HAS_TURN]->(t:ContextTurn)
WITH s,collect(DISTINCT p.name) AS project_names,count(DISTINCT t) AS turns
RETURN s.id AS session_key,s.session_id AS session,s.username AS os_user,s.source AS agent,
 [name IN project_names WHERE name STARTS WITH 'git:' OR name STARTS WITH 'git-local:'] AS repositories,
 project_names AS project_names,turns ORDER BY turns DESC,session_key'''
OBSERVED_TOOLS = '''MATCH(u:CaptureUser)-[:HAS_CONNECTION]->(:CaptureConnection)
 -[:HAS_EVENT]->(e:CaptureEvent {kind:'request'})-[:USES_TOOL]->(tool:ContextTool)
RETURN u.name AS os_user,coalesce(e.mcp_source_id,tool.server) AS mcp_source_id,
 coalesce(e.canonical_tool,tool.canonical_name,tool.name) AS tool,
 count(DISTINCT e) AS observed_requests ORDER BY observed_requests DESC,tool'''
REPORTED_TOOLS = '''MATCH(s:ContextSession)-[:HAS_MESSAGE]->(m:ContextMessage {kind:'tool_call'})
 -[:USES_TOOL]->(tool:ContextTool)
RETURN s.username AS os_user,s.source AS agent,m.mcp_source_id AS mcp_source_id,
 coalesce(m.canonical_tool,tool.canonical_name,tool.name) AS tool,
 count(DISTINCT m) AS reported_calls ORDER BY reported_calls DESC,tool'''
COVERAGE = '''MATCH(u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)
OPTIONAL MATCH(c)-[:HAS_EVENT]->(e:CaptureEvent)
WITH u,c,count(DISTINCT CASE WHEN e.kind='request' THEN e.id END) AS requests,
 count(DISTINCT CASE WHEN e.kind='disconnected' THEN e.id END) AS disconnects,max(e.timestamp) AS last_seen
RETURN u.name AS os_user,c.agent AS agent,c.id AS connection,c.host AS reported_hostname,
 requests AS observed_requests,
 CASE WHEN requests=0 THEN 'registration_only' ELSE 'requests_observed' END AS capture_coverage,
 disconnects=0 AS unclosed_history,last_seen ORDER BY os_user,agent,last_seen DESC'''

REPORTED_REUSE = '''MATCH(current:ContextQuery)-[claim:REPORTED_REUSE_OF]->(original:ContextQuery)
RETURN current.id AS execution_query,original.id AS source_query,current.mcp_source_id AS mcp_source_id,
 claim.kind AS kind,claim.validation AS validation,claim.timestamp AS timestamp ORDER BY timestamp DESC'''

QUERIES={'reported_reuse':REPORTED_REUSE,'project_sessions':PROJECT_SESSIONS,'observed_tools':OBSERVED_TOOLS,
         'reported_tools':REPORTED_TOOLS,'capture_coverage':COVERAGE}
NOTES=[
 'Code and Chat classify both ContextProject and ContextSession; use the base labels to distinguish them.',
 'Session graph IDs are opaque; project_names and repositories provide their scope.',
 'Count distinct session, turn, message and event IDs across project aliases.',
 'Observed requests and reported calls are separate evidence streams; never sum them as executions.',
 'Registration-only connections do not prove inactivity or a capture defect.',
 'Unclosed history is not a live connection status.',
 'Retrieval and same-turn intent/query associations do not prove subsequent reuse.',
]
