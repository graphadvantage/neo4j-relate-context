import os
import tempfile
from pathlib import Path
from memory_graph import direct_query
import unittest
from unittest.mock import Mock, patch

from relate_tap.query_reuse_metrics import QueryReuseMetrics, COUNTS
from relate_tap.os_user_topology import OSUserTopology
from relate_tap.os_user import os_user_id
from tests.test_os_user_topology import FakeSources, local_snapshot


class QueryReuseMetricsTest(unittest.TestCase):
    def test_refresh_exposes_aggregates_and_does_not_report_failed_query_as_zero(self):
        run = Mock(return_value=[{'username':'michael','agent':'codex','project':'repo','queries':3}])
        metric = QueryReuseMetrics(run)
        with patch.dict(os.environ, {'AURA_URI':'configured','AURA_USERNAME':'configured','AURA_PASSWORD':'configured'}):
            self.assertEqual(metric.refresh()['groups'][0]['queries'], 3)
            run.assert_called_once_with(COUNTS)
            run.side_effect = RuntimeError('private detail')
            self.assertEqual(metric.refresh(), {'state':'unavailable','groups':[],'error':'RuntimeError'})
        with patch.dict(os.environ, {}, clear=True):
            run.reset_mock()
            self.assertEqual(metric.refresh()['state'], 'disabled')
            run.assert_not_called()

    def test_query_counts_source_id_receipts_without_text_comparison(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory)/'test.rl'
            direct_query(db, """CREATE(s:ContextSession {username:'analyst',source:'claude-desktop'})
              -[:HAS_TURN]->(t:ContextTurn {id:'turn'})
              CREATE(original:ContextQuery {id:'source',cypher:'RETURN 1'})
              WITH s,t,original UNWIND ['exact-1','exact-2','adapted-1'] AS id
              CREATE(t)-[:HAS_MESSAGE]->(:ContextMessage)-[:EXECUTES_QUERY]->
                (q:ContextQuery {id:id,cypher:'RETURN 2'})
              CREATE(q)-[:REPORTED_REUSE_OF {project:'risk',
                kind:CASE WHEN id='adapted-1' THEN 'adapted' ELSE 'exact' END}]->(original)
              RETURN count(q) AS n""", {}, read_only=False)
            result = direct_query(db,COUNTS,{})
            self.assertEqual(result,[{'username':'analyst','agent':'claude-desktop',
                                     'project':'risk','queries':2,'adapted':1}])

    def test_enterprise_metric_respects_local_remote_and_all_user_selections(self):
        topology = OSUserTopology(FakeSources())
        topology.refresh()
        snapshot = {**local_snapshot(), 'query_reuse_stats': {'state':'ready','groups':[
            {'username':'michael','agent':'codex','project':'repo','queries':3},
            {'username':'kumarss','agent':'claude-code','project':'repo','queries':2}]}}
        self.assertEqual(topology.view(snapshot)['query_reuse_stats']['groups'][0]['queries'], 3)
        remote = topology.view(snapshot,os_user_id('kumarss'))['query_reuse_stats']
        self.assertEqual([g['queries'] for g in remote['groups']], [2])
        self.assertEqual(len(topology.view(snapshot,'all')['query_reuse_stats']['groups']), 2)
