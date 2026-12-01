"""Cached topology grouped by Host OS User, with hostname on each connection."""
import json
import os
import threading
from datetime import datetime, timezone
from .project_context import capture_context
from .os_user import os_user_id

USERS = '''MATCH (u:CaptureUser)
RETURN u.name AS name ORDER BY name LIMIT 1000'''
CONNECTIONS = '''MATCH (u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)
OPTIONAL MATCH (c)-[:HAS_EVENT]->(e:CaptureEvent)
RETURN u.name AS username,c.host AS host,c.id AS connection,c.server AS server,
       c.agent AS agent,c.project AS project,c.project_display_name AS project_display_name,
       c.project_kind AS project_kind,c.project_origin AS project_origin,c.database AS database,
       c.context_kind AS context_kind,max(e.timestamp) AS last_seen,
       count(DISTINCT CASE WHEN e.kind='request' THEN e.id END) AS captured_requests
ORDER BY last_seen DESC,connection LIMIT 1000'''
EVENTS = '''MATCH (u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)-[:HAS_EVENT]->(e:CaptureEvent)
RETURN u.name AS username,c.host AS host,c.id AS connection,c.server AS server,
       c.agent AS agent,c.project AS project,c.project_display_name AS project_display_name,
       c.project_kind AS project_kind,c.project_origin AS project_origin,c.database AS database,
       c.context_kind AS context_kind,e.payload AS payload
ORDER BY e.timestamp DESC,e.id DESC LIMIT 1000'''
COUNTS = '''MATCH (u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)-[:HAS_EVENT]->(e:CaptureEvent {kind:'request'})
OPTIONAL MATCH (e)-[:SUBMITTED_QUERY]->(q:ContextQuery)
RETURN u.name AS username,c.agent AS agent,c.project AS project,c.project_display_name AS project_display_name,
       count(DISTINCT e) AS requests,count(DISTINCT q) AS cyphers'''


def local_identity(snapshot):
    # Only launcher-provided account identities; never the container's root account.
    name = os.environ.get('RELATE_CONSOLE_LOCAL_OS_USER')
    if not name:
        routes = [r for r in snapshot.get('routes', []) if r.get('username')]
        routes.sort(key=lambda r: (bool(r.get('active')), r.get('last_seen') or ''), reverse=True)
        events = sorted((e for e in snapshot.get('events', []) if e.get('username')),
                        key=lambda e: e.get('timestamp') or '', reverse=True)
        name = routes[0]['username'] if routes else events[0]['username'] if events else None
    return {'id': os_user_id(name), 'name': name} if name else None


class OSUserTopology:
    def __init__(self, sources):
        self.sources = sources
        self.lock = threading.Lock()
        self.data = {'os_users': [], 'routes': [], 'events': [], 'groups': []}
        self.status = 'loading'
        self.updated_at = None
        self.revision = 0

    def refresh(self):
        source = next((s for s in self.sources.public()
                       if s['kind'] == 'aura' and s['id'] == 'enterprise-relate-memory'), None)
        if not source:
            with self.lock:
                self.status = 'disabled'
            return
        try:
            rows = {key: self.sources.query(source['id'], query, {})['rows']
                    for key, query in (('os_users', USERS), ('routes', CONNECTIONS),
                                       ('events', EVENTS), ('groups', COUNTS))}
            routes = []
            for row in rows['routes']:
                database = row.get('database') or (row['agent']+'.rl' if row.get('agent') else None)
                routes.append({**capture_context(row), 'database': database, 'active': False,
                               'identity_source': 'replicated', 'database_state': 'recorded',
                               'storage_id': 'aura:'+row['username']+':'+str(database),
                               'replication': {'state': 'recorded'}, 'commits': []})
            events = []
            for row in reversed(rows['events']):
                try:
                    event = json.loads(row['payload'])
                    if not isinstance(event, dict):
                        continue
                except (ValueError, TypeError):
                    continue
                # Graph membership is authoritative for host and connection identity.
                event.update({k: v for k, v in row.items() if k != 'payload' and v is not None})
                event['database'] = row.get('database') or (row['agent']+'.rl' if row.get('agent') else None)
                event.update(database_state='recorded', replication={'state': 'recorded'},
                             storage_id='aura:'+row['username']+':'+str(event['database']))
                events.append(capture_context(event))
            with self.lock:
                self.data = {**rows, 'os_users': [{'id':os_user_id(r['name']), 'name':r['name']} for r in rows['os_users']], 'routes': routes, 'events': events}
                self.status = 'ready'
                self.updated_at = datetime.now(timezone.utc).isoformat()
                self.revision += 1
        except Exception:
            # Retain the last successful snapshot, but never silently present it as fresh.
            with self.lock:
                self.status = 'unavailable'

    def view(self, local, selection='local'):
        identity = local_identity(local)
        with self.lock:
            data, status, updated_at, revision = self.data, self.status, self.updated_at, self.revision
        users = [dict(u) for u in data['os_users']]
        if identity and not any(h['id'] == identity['id'] for h in users):
            users.append(identity)
        users.sort(key=lambda h: (h['name'] or '', h['id']))
        metadata = {'os_users': users, 'local_os_user_id': identity['id'] if identity else None,
                    'os_user_status': status, 'os_user_updated_at': updated_at, 'os_user_revision': revision}
        if selection == 'local' or (identity and selection == identity['id']):
            # Keep current local connection leases and commit receipts intact.
            selected = dict(local)
            if identity:
                selected['routes'] = [r for r in local.get('routes', []) if r.get('username') == identity['name']]
                selected['events'] = [e for e in local.get('events', []) if e.get('username') == identity['name']]
                selected['recalls'] = [r for r in local.get('recalls', []) if r.get('username') == identity['name']]
            if identity and selected.get('stats'):
                selected['stats'] = {'groups':[g for g in selected['stats']['groups'] if g.get('username') == identity['name']]}
            if identity and selected.get('query_recall_stats'):
                selected['query_recall_stats'] = {**selected['query_recall_stats'],
                    'groups':[g for g in selected['query_recall_stats']['groups'] if g.get('username') == identity['name']]}
            if identity and selected.get('query_reuse_stats'):
                selected['query_reuse_stats'] = {**selected['query_reuse_stats'],
                    'groups':[g for g in selected['query_reuse_stats']['groups'] if g.get('username') == identity['name']]}
            return {**selected, **metadata, 'origin': 'local', 'selected_os_user': 'local'}
        def matches(row): return selection == 'all' or os_user_id(row.get('username') or '') == selection
        return {**metadata, 'origin': 'aura', 'selected_os_user': selection,
                'revision': revision, 'events': [e for e in data['events'] if matches(e)],
                'routes': [r for r in data['routes'] if matches(r)], 'recalls': [], 'agents': [],
                'window': 1000, 'errors': [], 'error_history': [], 'enterprise': local.get('enterprise'),
                'replication': {'state': 'recorded' if updated_at else status},
                'stats': {'groups': [g for g in data['groups'] if matches(g)]} if updated_at else None,
                # These enterprise counters have no OS user provenance: do not show local totals as remote totals.
                'intent_stats': {'state': 'unavailable', 'groups': []},
                'cowork_stats': {'state': 'unavailable', 'groups': []},
                'query_recall_stats': {'state': 'unavailable', 'groups': []},
                'query_reuse_stats': {**local.get('query_reuse_stats', {'state':'pending'}),
                    'groups':[g for g in local.get('query_reuse_stats', {}).get('groups', []) if matches(g)]}}
