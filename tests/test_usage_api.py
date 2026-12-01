import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from relate_tap.server import create_app
from relate_tap.usage_queries import QUERIES


class UsageApiTest(unittest.TestCase):
    def test_read_only_summaries_disclose_truncation_and_evidence_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch('relate_tap.server.OSUserTopology.refresh'), \
             patch('relate_tap.server.Sources.public',return_value=[{'id':'enterprise-relate-memory','kind':'aura'}]), \
             patch('relate_tap.server.Sources.query',return_value={'rows':[{'sample':1}],'truncated':True}) as query:
            with TestClient(create_app(Path(tmp)/'data',Path(tmp)/'spool')) as client:
                result=client.get('/api/usage').json()
            self.assertEqual(result['state'],'ready')
            self.assertEqual(set(result['rows']),set(QUERIES))
            self.assertTrue(all(result['truncated'].values()))
            self.assertEqual(result['time_window'],'all_recorded')
            self.assertTrue(any('never sum' in note for note in result['notes']))
            for call in query.call_args_list:
                self.assertIn(call.args[1],QUERIES.values())
