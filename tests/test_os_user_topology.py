import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from relate_tap.os_user_topology import OSUserTopology, USERS, CONNECTIONS, EVENTS, COUNTS
from relate_tap.os_user import os_user_id
from relate_tap.server import create_app

LOCAL = 'michael.local'
REMOTE = 'kumar.local'


def fixture():
    def route(host, connection):
        return {'host': host, 'connection': connection,
                'agent': 'codex', 'server': 'memory', 'username': 'michael' if host==LOCAL else 'kumarss',
                'project': 'git:github.com/team/repo', 'database': 'codex.rl',
                'context_kind': 'Code', 'last_seen': '2026-01-01T00:00:00+00:00'}
    routes = [route(LOCAL, 'local-connection'), route(REMOTE, 'remote-connection')]
    events = [{**r, 'payload': json.dumps({'id': r['connection']+'-event', 'kind': 'request',
                                         'timestamp': r['last_seen'], 'tool': 'recall_context'})} for r in routes]
    return {USERS: [{'name': u} for u in ('michael', 'kumarss')],
            CONNECTIONS: routes, EVENTS: events,
            COUNTS: [{'username':'michael' if h==LOCAL else 'kumarss', 'agent': 'codex', 'project': 'git:github.com/team/repo',
                      'requests': count, 'cyphers': 0} for h, count in ((LOCAL, 3), (REMOTE, 7))]}


class FakeSources:
    def __init__(self):
        self.rows = fixture()

    def public(self):
        return [{'id': 'enterprise-relate-memory', 'kind': 'aura'}]

    def query(self, source, query, parameters):
        return {'rows': self.rows[query]}


def local_snapshot():
    return {'events': [], 'routes': [{'host': LOCAL, 'connection': 'live', 'username':'michael', 'active': True,
                                      'last_seen': '2026-11-29T20:00:00+00:00'}],
            'recalls': [], 'enterprise': {'name': 'enterprise-relate-memory', 'kind': 'aura'},
            'replication': {'state': 'synced'}, 'errors': [], 'window': 1000}


class OSUserTopologyTest(unittest.TestCase):
    def setUp(self):
        self.hosts = OSUserTopology(FakeSources())
        self.hosts.refresh()

    def test_default_uses_host_launcher_identity_and_retains_local_leases(self):
        view = self.hosts.view(local_snapshot())
        self.assertEqual(view['local_os_user_id'], os_user_id('michael'))
        self.assertEqual(view['origin'], 'local')
        self.assertTrue(view['routes'][0]['active'])
        self.assertEqual({h['name'] for h in view['os_users']}, {'michael', 'kumarss'})
        self.assertEqual(self.hosts.view(local_snapshot(), os_user_id('michael'))['origin'], 'local')

    def test_all_hosts_uses_aura_routes_including_old_remote_connections(self):
        view = self.hosts.view(local_snapshot(), 'all')
        self.assertEqual(view['origin'], 'aura')
        self.assertEqual({r['host'] for r in view['routes']}, {LOCAL, REMOTE})
        self.assertTrue(all(not r['active'] for r in view['routes']))
        self.assertEqual(len({r['storage_id'] for r in view['routes']}), 2)
        self.assertEqual(view['replication']['state'], 'recorded')
        self.assertEqual(view['intent_stats']['state'], 'unavailable')

    def test_remote_selection_filters_events_routes_and_durable_counts(self):
        view = self.hosts.view(local_snapshot(), os_user_id('kumarss'))
        self.assertEqual([r['host'] for r in view['routes']], [REMOTE])
        self.assertEqual([e['host'] for e in view['events']], [REMOTE])
        self.assertEqual(view['events'][0]['database'], 'codex.rl')
        self.assertEqual(view['stats']['groups'][0]['requests'], 7)
        self.assertEqual(len(view['stats']['groups']), 1)

    def test_unavailable_aura_preserves_records_but_marks_them_stale(self):
        with patch.object(self.hosts.sources, 'query', side_effect=OSError):
            self.hosts.refresh()
        view = self.hosts.view(local_snapshot(), 'all')
        self.assertEqual(view['os_user_status'], 'unavailable')
        self.assertEqual(len(view['routes']), 2)
        self.assertIsNotNone(view['os_user_updated_at'])

    def test_local_view_works_without_aura(self):
        with patch.object(self.hosts.sources, 'public', return_value=[]):
            self.hosts.refresh()
        self.assertEqual(self.hosts.view(local_snapshot())['os_user_status'], 'disabled')
        empty = OSUserTopology(FakeSources()).view({}, 'all')
        self.assertEqual(empty['events'], [])
        self.assertEqual(empty['replication']['state'], 'loading')

    def test_api_selects_remote_host_without_polling_aura_on_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('relate_tap.server.OSUserTopology.refresh'):
                app = create_app(root/'data', root/'spool')
                cached = app.state.os_user_topology
                cached.data = self.hosts.data
                cached.status = 'ready'
                cached.updated_at = self.hosts.updated_at
                with TestClient(app) as client:
                    view = client.get('/api/topology', params={'os_user': os_user_id('kumarss')}).json()
                    self.assertEqual(view['origin'], 'aura')
                    self.assertEqual([r['host'] for r in view['routes']], [REMOTE])
                    self.assertEqual(client.get('/api/health').status_code, 200)
                    endpoint = next(r.endpoint for r in app.routes if getattr(r, 'path', None) == '/api/events')
                    class Connected:
                        async def is_disconnected(self):
                            return False
                    async def first_snapshot():
                        response = await endpoint(Connected(), os_user=os_user_id('kumarss'))
                        stream = response.body_iterator
                        first = await anext(stream)
                        await stream.aclose()
                        return json.loads(first.removeprefix('data: ').strip())
                    streamed = asyncio.run(first_snapshot())
                    self.assertEqual(streamed['origin'], 'aura')
                    self.assertEqual([r['host'] for r in streamed['routes']], [REMOTE])


class AccountGroupingTest(unittest.TestCase):
    def test_network_names_share_one_os_user_and_user_filter_includes_both(self):
        sources=FakeSources()
        other={**sources.rows[CONNECTIONS][1], 'connection':'network-alias', 'host':'MacBookPro.comcast.net'}
        sources.rows[CONNECTIONS].append(other)
        sources.rows[COUNTS].append({'username':'kumarss','agent':'codex','project':'git:github.com/team/repo','requests':2,'cyphers':0})
        topology=OSUserTopology(sources)
        topology.refresh()
        view=topology.view(local_snapshot(),os_user_id('kumarss'))
        self.assertEqual([u['name'] for u in view['os_users']],['kumarss','michael'])
        self.assertEqual({r['host'] for r in view['routes']},{REMOTE,'MacBookPro.comcast.net'})
        self.assertTrue(all(r['username']=='kumarss' for r in view['routes']))
        self.assertEqual(sum(g['requests'] for g in view['stats']['groups']),9)
