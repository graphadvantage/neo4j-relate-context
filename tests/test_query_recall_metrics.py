import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from database_lock import DatabaseLock
from memory_graph import direct_query
from relate_tap.query_recall_metrics import QueryRecallMetrics, query_recall
from relate_tap.server import create_app

REQUEST = {'context_kind': 'Chat', 'project': 'risk', 'mcp_source_id': 'risk-mcp'}
CLIENT = {'agent': 'claude-desktop', 'host': 'laptop', 'username': 'analyst'}
RESULT = {'receipt_id': 'first', 'scope': {'project': 'risk'}, 'state': 'ready',
          'matches': [{'queries': [{'id': 'same', 'cypher': 'RETURN 1'},
                                   {'id': 'same', 'cypher': 'RETURN 1'},
                                   {'id': 'omitted', 'retrieval_required': True}]}]}


class QueryRecallMetricsTest(unittest.TestCase):
    def test_counts_returned_occurrences_only(self):
        self.assertEqual(query_recall('recall', REQUEST, RESULT, CLIENT)['queries'], 2)
        self.assertIsNone(query_recall('query', REQUEST, RESULT, CLIENT))
        self.assertIsNone(query_recall('recall', REQUEST, {**RESULT, 'matches': []}, CLIENT))
        self.assertIsNone(query_recall('recall', REQUEST, {**RESULT, 'state': 'error'}, CLIENT))
        self.assertIsNone(query_recall('recall', {**REQUEST, 'project': 'other'}, RESULT, CLIENT))

    def test_repeated_queries_count_across_calls_and_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'capture.rl'
            metric = QueryRecallMetrics(db, DatabaseLock(db))
            metric.record('recall', REQUEST, RESULT, CLIENT)
            metric.record('recall', REQUEST, RESULT, CLIENT)  # Same receipt retry.
            metric.record('recall', REQUEST, {**RESULT, 'receipt_id': 'second'}, CLIENT)
            reopened = QueryRecallMetrics(db, DatabaseLock(db))
            self.assertEqual(reopened.statistics()['groups'], [
                {'agent': 'claude-desktop', 'project': 'risk', 'username': 'analyst', 'queries': 4}])
            self.assertNotIn('RETURN 1', str(direct_query(db,
                'MATCH(r:CypherRecallReceipt) RETURN properties(r) AS metadata', {})))

    def test_historical_capture_backfill_is_idempotent_and_counts_repeats(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'capture.rl'
            request = {**CLIENT, 'kind': 'request', 'call_id': 'call', 'tool': 'recall_context'}
            response = {'kind': 'response', 'call_id': 'call', 'timestamp': '2026-11-29T00:00:00Z',
                        'response': {'result': {'structuredContent': RESULT,
                            'content': [{'type': 'text', 'text': json.dumps(RESULT)}]}}}
            for event_id, event in [('request', request), ('response', response)]:
                direct_query(db, 'CREATE(e:CaptureEvent {id:$input.id,kind:$input.kind,payload:$input.payload}) RETURN e.id AS id',
                    {'id': event_id, 'kind': event['kind'], 'payload': json.dumps(event)}, read_only=False)
            metric = QueryRecallMetrics(db, DatabaseLock(db))
            metric.record('recall', REQUEST, RESULT, CLIENT)  # Same live receipt is already counted.
            self.assertEqual(metric.statistics()['groups'][0]['queries'], 2)
            reopened = QueryRecallMetrics(db, DatabaseLock(db))
            self.assertEqual(reopened.statistics()['groups'][0]['queries'], 2)
            rows = direct_query(db, 'MATCH(r:CypherRecallReceipt) RETURN count(r) AS n', {})
            self.assertEqual(rows[0]['n'], 1)

    def test_api_exposes_persistent_metric_and_remote_unavailability(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch('relate_tap.server.IntentRecall.request', return_value=RESULT), \
                 patch('relate_tap.server.IntentRecall.enabled', return_value=False), \
                 patch('relate_tap.coding_search.CodingSearch.prepare'):
                with TestClient(create_app(root/'data', root/'spool')) as client:
                    response = client.post('/api/memory/recall', json={**REQUEST, '_client': CLIENT})
                    self.assertEqual(response.status_code, 200)
                    stats = client.get('/api/topology').json()['query_recall_stats']
                    self.assertEqual(stats['state'], 'ready')
                    self.assertEqual(stats['groups'][0]['queries'], 2)
                    remote = client.get('/api/topology?os_user=all').json()['query_recall_stats']
                    self.assertEqual(remote['state'], 'unavailable')
