"""Count returned Cypher occurrences, without retaining query content."""
from datetime import datetime, timezone
import json

from .cowork_metrics import CoworkMetrics
from .tool_identity import tool_identity
from memory_graph import direct_query


def query_recall(operation, request, result, client):
    if operation != 'recall' or not isinstance(client, dict):
        return None
    scoped = result.get('scope', {})
    project, agent, receipt = scoped.get('project'), client.get('agent'), result.get('receipt_id')
    if (result.get('state') not in ('ready', 'degraded', 'pending_replication')
            or not isinstance(project, str) or not 1 <= len(project) <= 512
            or project != request.get('project')
            or not isinstance(agent, str) or not 1 <= len(agent) <= 64
            or not isinstance(receipt, str) or not 1 <= len(receipt) <= 200):
        return None
    # Count occurrences in the final bounded response, never distinct query IDs.
    count = sum(1 for match in result.get('matches', [])
                for query in match.get('queries', [])
                if isinstance(query.get('cypher'), str) and query['cypher'].strip()
                and not query.get('retrieval_required'))
    if not count:
        return None
    return {'id': receipt, 'agent': agent, 'project': project, 'queries': count,
            'username': client.get('username'), 'timestamp': datetime.now(timezone.utc).isoformat()}


class QueryRecallMetrics(CoworkMetrics):
    make_hit = staticmethod(query_recall)
    save_query = '''MERGE(r:CypherRecallReceipt {id:$input.id})
ON CREATE SET r.agent=$input.agent,r.project=$input.project,r.queries=$input.queries,
              r.username=$input.username,r.timestamp=$input.timestamp
RETURN r.id AS id'''
    counts_query = '''MATCH(r:CypherRecallReceipt)
RETURN r.agent AS agent,r.project AS project,r.username AS username,sum(r.queries) AS queries
ORDER BY agent,project,username'''

    def __init__(self, database, graph_lock):
        super().__init__(database, graph_lock)
        self.history_loaded = False

    def statistics(self):
        # The capture graph retains full MCP responses from before this counter
        # existed. Reconcile once on startup; receipt IDs also deduplicate live writes.
        with self.lock:
            if not self.history_loaded:
                with self.graph_lock:
                    rows = direct_query(self.database, '''MATCH(e:CaptureEvent)
WHERE e.kind IN ['request','response'] RETURN e.id AS id,e.payload AS payload''', {}, max_rows=0)
                    for hit in historical_receipts(rows):
                        direct_query(self.database, self.save_query, hit, read_only=False)
                self.history_loaded = True
                self.cache = None
        return super().statistics()


def historical_receipts(rows):
    events = {}
    for row in rows:
        try:
            event = json.loads(row['payload'])
        except (ValueError, TypeError, KeyError):
            continue
        if isinstance(event, dict):
            events[row['id']] = event
    requests = {e['call_id']: e for e in events.values()
                if e.get('kind') == 'request' and e.get('call_id')}
    for event_id, event in events.items():
        if event.get('kind') != 'response':
            continue
        request = requests.get(event.get('call_id'), {})
        if tool_identity(request.get('tool') or '')['canonical_name'] != 'recall_context':
            continue
        envelope = event.get('response')
        result = envelope.get('result') if isinstance(envelope, dict) else None
        if not isinstance(result, dict) or result.get('isError'):
            continue
        candidates = [result.get('structuredContent')]
        for item in result.get('content', []):
            if isinstance(item, dict) and item.get('type') == 'text':
                try:
                    candidates.append(json.loads(item.get('text', '')))
                except (ValueError, TypeError):
                    pass
        body = next((c for c in candidates if isinstance(c, dict)
                     and isinstance(c.get('scope'), dict) and 'matches' in c), None)
        if body is None:
            continue
        body = {**body, 'receipt_id': body.get('receipt_id') or 'capture:' + event_id}
        hit = query_recall('recall', {'project': body['scope'].get('project')}, body, request)
        if hit:
            hit['timestamp'] = event.get('timestamp') or hit['timestamp']
            yield hit
