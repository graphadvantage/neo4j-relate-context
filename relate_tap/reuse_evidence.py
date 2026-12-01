"""Validate explicit reported reuse; a claim never becomes verified execution."""
LOOKUP = '''MATCH(:ContextProject {name:$input.project})-[:HAS_SESSION]->(:ContextSession)
 -[:HAS_MESSAGE]->(m:ContextMessage)-[:EXECUTES_QUERY]->(q:ContextQuery {id:$input.id})
MATCH(t:ContextTurn)-[:HAS_MESSAGE]->(m)
RETURN DISTINCT q.cypher AS cypher,q.parameters AS parameters,q.timestamp AS timestamp,m.username AS owner,coalesce(q.mcp_source_id,m.mcp_source_id) AS mcp_source_id,t.id AS turn'''


REFERENCE_LOOKUP = """MATCH(q:ContextQuery {id:$input.id})
WHERE q.reference_project=$input.project
RETURN q.cypher AS cypher,q.mcp_source_id AS mcp_source_id,q.reference_turn AS turn"""
SAVE_REFERENCE = """MERGE(q:ContextQuery {id:$input.id})
ON CREATE SET q.cypher=$input.cypher,q.parameters=$input.parameters,q.timestamp=$input.timestamp,
 q.username=$input.owner,q.evidence_type='reference'
SET q.reference_project=$input.project,q.reference_turn=$input.turn,q.mcp_source_id=$input.mcp_source_id
RETURN q.id AS id"""


def validate_reuse(run,payload,resolve=None):
    for tool in payload['tools']:
        if not tool.get('reused_query_id'):continue
        rows=run(LOOKUP,{'project':payload['project'],'id':tool['reused_query_id']})
        rows+=run(REFERENCE_LOOKUP,{'project':payload['project'],'id':tool['reused_query_id']})
        remote=None
        if not rows and resolve:
            remote=resolve(tool['mcp_source_id'],tool['reused_query_id']).get('query')
            if remote and remote.get('project')==payload['project']: rows=[remote]
        valid=[r for r in rows if r['mcp_source_id']==tool['mcp_source_id'] and r['turn']!=payload['turn_key']]
        if not valid:raise ValueError('Reuse must reference a query from an earlier turn in the same project and MCP source')
        if tool['reuse_kind']=='exact' and not any(r['cypher']==tool['cypher'] for r in valid):
            raise ValueError('Exact reuse must retain the original Cypher; use adapted for a changed query')
        if remote:
            run(SAVE_REFERENCE,{**remote,'id':tool['reused_query_id'],'project':payload['project']},read_only=False)
