"""Display only queries actually included in a recall response."""
from memory_graph import redact


def recalled_queries(result):
    source = result.get('scope', {}).get('mcp_source_id')
    rows = [(match.get('question'), query) for match in result.get('matches', [])
            for query in match.get('queries', [])]
    if isinstance(result.get('query'), dict):
        rows.append((None, result['query']))
    return [{'id': query.get('id'), 'question': redact(question) if isinstance(question, str) else None,
             'cypher': redact(query['cypher']), 'source': source}
            for question, query in rows
            if isinstance(query.get('cypher'), str) and query['cypher'].strip()
            and not query.get('retrieval_required') and query.get('reusable') is not False
            and query.get('integrity') not in ('not_cypher','incomplete','missing')]
