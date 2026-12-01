import tempfile
import unittest
from pathlib import Path
from memory_graph import direct_query,exchange,EXCHANGE
from relate_tap.store import CaptureStore
from relate_tap.reuse_evidence import validate_reuse
from relate_tap.usage_backfill import backfill
from relate_tap.usage_queries import PROJECT_SESSIONS,OBSERVED_TOOLS,REPORTED_TOOLS,COVERAGE


class UsageCleanupTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.db=self.root/'test.rl'
        self.store=CaptureStore(self.db,self.root,self.root/'offsets')
        self.store.persist(dict(id='observed',kind='request',timestamp='2026-11-30',connection='c',
            server='neo4j-mcp-wam',tool='read-cypher',host='laptop',username='person',agent='codex',project='repo'))
        self.store.persist(dict(id='idle',kind='connected',timestamp='2026-11-30',connection='idle',
            server='memory',host='laptop',username='person',agent='codex',project=''))
        self.args={'session':'s','turn':'one','context_kind':'Code','prompt':'Count nodes','response':'one',
            'tool_calls':[{'name':'mcp__remote-devices__neo4j-mcp-wam__read-cypher','arguments':{'query':'RETURN 1 AS n'}}]}
        self.first=exchange('repo','codex',self.args)
        self.runq(EXCHANGE,self.first,read_only=False)

    def runq(self,q,p=None,**kw):return direct_query(self.db,q,p or {},max_rows=0,**kw)

    def test_aliases_and_evidence_streams_do_not_double_count(self):
        self.runq("MATCH(p:ContextProject {name:'repo'})-[:HAS_SESSION]->(s) MERGE(a:ContextProject {name:'alias'}) MERGE(a)-[:HAS_SESSION]->(s)",read_only=False)
        sessions=self.runq(PROJECT_SESSIONS)
        self.assertEqual(len(sessions),1);self.assertEqual(sessions[0]['turns'],1)
        self.assertEqual(set(sessions[0]['project_names']),{'repo','alias'})
        observed=self.runq(OBSERVED_TOOLS);reported=self.runq(REPORTED_TOOLS)
        self.assertEqual(observed[0]['observed_requests'],1)
        self.assertEqual(reported[0]['reported_calls'],1)
        self.assertEqual(reported[0]['tool'],'read-cypher')
        self.assertEqual(reported[0]['mcp_source_id'],'neo4j-mcp-wam')
        idle=next(r for r in self.runq(COVERAGE) if r['connection']=='idle')
        self.assertEqual(idle['capture_coverage'],'registration_only')

    def test_reported_reuse_is_scoped_and_explicit(self):
        query=self.first['tools'][0]['query_id']
        args={**self.args,'turn':'two','tool_calls':[{**self.args['tool_calls'][0],'reused_query_id':query}]}
        payload=exchange('repo','codex',args)
        validate_reuse(self.runq,payload)
        self.runq(EXCHANGE,payload,read_only=False);self.runq(EXCHANGE,payload,read_only=False)
        rows=self.runq('MATCH(:ContextQuery)-[r:REPORTED_REUSE_OF]->(:ContextQuery) RETURN r.validation AS validation,r.kind AS kind')
        self.assertEqual(rows,[{'validation':'client_reported_unverified','kind':'exact'}])
        with self.assertRaises(ValueError):validate_reuse(self.runq,exchange('other','codex',args))
        with self.assertRaises(ValueError):validate_reuse(self.runq,self.first | {'tools':[self.first['tools'][0] | {'reused_query_id':query,'reuse_kind':'exact'}]})
        changed={**args,'tool_calls':[{**args['tool_calls'][0],'arguments':{'query':'RETURN 2 AS n'}}]}
        with self.assertRaisesRegex(ValueError,'Exact reuse'):validate_reuse(self.runq,exchange('repo','codex',changed))

    def test_backfill_is_idempotent_and_preserves_custom_names_and_ids(self):
        before=self.runq('MATCH(n) RETURN count(n) AS n')
        self.runq("CREATE(:ContextProject {name:'General chat',display_name:'My own label'})",read_only=False)
        for _ in range(2):backfill(self.runq)
        self.assertEqual(self.runq('MATCH(n) RETURN count(n) AS n')[0]['n'],before[0]['n']+1)
        self.assertEqual(self.runq("MATCH(p:ContextProject {name:'General chat'}) RETURN p.display_name AS name"),[{'name':'My own label'}])
        self.assertEqual(self.runq("MATCH(p:ContextProject {origin:'generated'}) RETURN p.display_name AS name"),[{'name':'relate general chat'}])

    def test_federated_reuse_imports_a_reference_without_fabricating_a_session(self):
        args={**self.args,'turn':'remote-reuse','tool_calls':[{**self.args['tool_calls'][0],'reused_query_id':'remote-query'}]}
        payload=exchange('repo','codex',args)
        remote={'project':'repo','mcp_source_id':'neo4j-mcp-wam','cypher':'RETURN 1 AS n',
                'turn':'remote-prior-turn','parameters':None,'timestamp':'2026-11-29','owner':'other-user'}
        validate_reuse(self.runq,payload,resolve=lambda source,query:{'query':remote})
        self.runq(EXCHANGE,payload,read_only=False)
        reference=self.runq("MATCH(q:ContextQuery {id:'remote-query'}) RETURN q.evidence_type AS evidence,q.username AS owner")
        self.assertEqual(reference,[{'evidence':'reference','owner':'other-user'}])
        self.assertEqual(self.runq('MATCH(s:ContextSession) RETURN count(s) AS n'),[{'n':1}])
        self.assertEqual(self.runq('MATCH()-[r:REPORTED_REUSE_OF]->() RETURN count(r) AS n'),[{'n':1}])

    def test_existing_turn_fingerprint_is_unchanged_by_analytics_metadata(self):
        # Recorded from main before analytics metadata and reuse support.
        self.assertEqual(self.first['fingerprint'],'485be90bed404a54c430ef66d6444a838360b7ce4dfa10ffc68bb3e92c022d9c')
