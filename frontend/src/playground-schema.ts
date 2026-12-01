export const schemaQueries = {
  nodes: 'MATCH (n) RETURN count(n) AS value',
  relationships: 'MATCH ()-[r]->() RETURN count(r) AS value',
  labels: 'MATCH (n) UNWIND labels(n) AS value RETURN DISTINCT value ORDER BY value LIMIT 1000',
  types: 'MATCH ()-[r]->() RETURN DISTINCT type(r) AS value ORDER BY value LIMIT 1000',
  properties: 'MATCH (n) UNWIND keys(n) AS value RETURN DISTINCT value UNION MATCH ()-[r]->() UNWIND keys(r) AS value RETURN DISTINCT value',
};
export const identifier = (name: string) => '`' + name.replaceAll('`','``') + '`';
export const defaultQueries = [
  {name:'Project and repository sessions',query:`MATCH(p:ContextProject)-[:HAS_SESSION]->(s:ContextSession)
OPTIONAL MATCH(s)-[:HAS_TURN]->(t:ContextTurn)
RETURN s.id AS session_key,s.session_id AS session,s.username AS os_user,s.source AS agent,
collect(DISTINCT p.name) AS projects,count(DISTINCT t) AS turns ORDER BY turns DESC LIMIT 250`},
  {name:'Observed tool usage',query:`MATCH(u:CaptureUser)-[:HAS_CONNECTION]->(:CaptureConnection)-[:HAS_EVENT]->(e:CaptureEvent {kind:'request'})-[:USES_TOOL]->(tool:ContextTool)
RETURN u.name AS os_user,coalesce(e.mcp_source_id,tool.server) AS mcp_source_id,
coalesce(e.canonical_tool,tool.canonical_name,tool.name) AS tool,count(DISTINCT e) AS observed_requests ORDER BY observed_requests DESC LIMIT 250`},
  {name:'Reported tool usage',query:`MATCH(s:ContextSession)-[:HAS_MESSAGE]->(m:ContextMessage {kind:'tool_call'})-[:USES_TOOL]->(tool:ContextTool)
RETURN s.username AS os_user,s.source AS agent,m.mcp_source_id AS mcp_source_id,
coalesce(m.canonical_tool,tool.canonical_name,tool.name) AS tool,count(DISTINCT m) AS reported_calls ORDER BY reported_calls DESC LIMIT 250`},
  {name:'Capture coverage',query:`MATCH(u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)
OPTIONAL MATCH(c)-[:HAS_EVENT]->(e:CaptureEvent {kind:'request'})
RETURN u.name AS os_user,c.agent AS agent,count(DISTINCT c) AS registered_connections,
count(DISTINCT e) AS observed_requests ORDER BY os_user,agent LIMIT 250`},

  {name:'All context',query:'MATCH p = (n)-[* 1..5]-() RETURN p LIMIT 100'},
  {name:'See messages',query:'MATCH p = (n)-[:NEXT *1..]-() RETURN p LIMIT 250'},
  {name:'Get Cyphers',query:'MATCH p = (n:ContextMessage)-[]-() WHERE n.cypher IS NOT NULL RETURN p LIMIT 250'},
  {name:'See Cowork',query:`MATCH p = (h:CaptureUser)--(a1:CaptureConnection)-[:IN_PROJECT]-(cp:ContextProject)-[:IN_PROJECT]-(a2:CaptureConnection)--(h)
WHERE a1.agent = "codex" AND a2.agent = "claude-code"
MATCH p1 = (cp)-[:HAS_SESSION]-(s:ContextSession) WHERE NOT s.source = "claude-desktop"
MATCH p2 = (s)-[:HAS_MESSAGE]->(m0:ContextMessage)-[:NEXT *1..15]->(m:ContextMessage) WHERE NOT (m0)<-[:NEXT]-()
RETURN p,p1,p2 LIMIT 250`},
  {name:'Reported query reuse',query:`MATCH(current:ContextQuery)-[claim:REPORTED_REUSE_OF]->(original:ContextQuery)
RETURN current.id AS execution_query,original.id AS source_query,claim.kind AS kind,claim.validation AS validation,claim.timestamp AS timestamp ORDER BY timestamp DESC LIMIT 250`},
  {name:'Capture graph',query:'MATCH p=(:CaptureConnection)-[:HAS_EVENT]->(:CaptureEvent) RETURN p LIMIT 50'},
];
