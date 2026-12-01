"""Display only context actually included in a recall response."""
import os

from memory_graph import redact


def preview_limit():
    try:
        value = int(os.environ.get('RELATE_CHYRON_PREVIEW_CHARS', '150'))
    except ValueError:
        raise ValueError('RELATE_CHYRON_PREVIEW_CHARS must be a positive integer') from None
    if value < 1:
        raise ValueError('RELATE_CHYRON_PREVIEW_CHARS must be a positive integer')
    return value


def text_preview(text, limit):
    text = ' '.join(redact(text if isinstance(text, str) else '').split())
    return {'text': text[:limit], 'omitted_chars': max(0, len(text) - limit)}


def recalled_code(result, limit):
    """Preview returned turns, keeping pending local evidence explicitly labeled."""
    rows = list(result.get('matches', []))
    rows.extend(row for row in result.get('pending_local', []) if row.get('record_type') == 'matches')
    # Session/evidence expansion returns individual messages, not paired matches.
    grouped = {}
    messages = list(result.get('messages', [])) + list(result.get('evidence', []))
    messages.extend(row for row in result.get('pending_local', [])
                    if row.get('record_type') in ('messages', 'evidence'))
    for message in messages:
        if not message.get('turn_id') or message.get('role') not in ('user', 'assistant'):
            continue
        kind = message.get('kind')
        if kind and kind not in ('prompt', 'final_response'):
            continue
        key = (message.get('origin'), message.get('session_key'), message['turn_id'])
        row = grouped.setdefault(key, {**message, 'prompt': None, 'response': None})
        field = 'prompt' if message['role'] == 'user' else 'response'
        row[field] = message.get('body')
    rows.extend(grouped.values())
    return [{key: row.get(key) for key in (
                'turn_id', 'session_key', 'session', 'agent', 'timestamp',
                'session_first_seen', 'session_last_seen', 'origin', 'state', 'evidence_truncated')}
            | {'prompt': text_preview(row.get('prompt'), limit),
               'response': text_preview(row.get('response'), limit),
               'partial_turn': not isinstance(row.get('prompt'), str) or not isinstance(row.get('response'), str)}
            for row in rows if isinstance(row.get('prompt'), str) or isinstance(row.get('response'), str)]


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
