import json
import tempfile
import unittest
from pathlib import Path

from memory_graph import direct_query
from relate_tap.project_context import capture_context
from relate_tap.identity_migration import plan, apply
from relate_tap.store import CaptureStore


class ProjectContextTests(unittest.TestCase):
    def test_fallback_is_stable_and_scoped_by_host_agent_source(self):
        event = dict(host='one', username='person', agent='claude-desktop', server='memory', project='')
        general = capture_context(event)
        self.assertEqual(general['project_display_name'], 'relate general chat')
        self.assertEqual(general, capture_context(general))
        self.assertEqual(general['project'], capture_context(dict(event, host='two'))['project'])
        self.assertNotEqual(general['project'], capture_context(dict(event, username='other'))['project'])
        self.assertNotEqual(general['project'], capture_context(dict(event, agent='codex'))['project'])
        domain = capture_context(dict(event, server='robot-twin'))
        self.assertEqual(domain['project_display_name'], 'robot-twin')
        self.assertNotEqual(general['project'], domain['project'])
        for name in ['Named project', 'git:github.com/team/repo']:
            explicit = dict(event, project=name)
            self.assertEqual(capture_context(explicit), explicit)

    def test_writer_persists_display_metadata_and_never_creates_blank_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = CaptureStore(root/'test.rl', root, root/'offsets.json')
            event = dict(id='one', kind='connected', timestamp='2026-11-30', connection='c',
                         host='host', username='user', agent='codex', server='memory', project='  ')
            store.persist(event)
            store.persist(event)
            with self.assertRaisesRegex(ValueError,"OS username"):
                store.persist(dict(event,username="",project="Named"))
            with self.assertRaisesRegex(ValueError,"root cannot be"):
                store.persist(dict(event,username="root",project="Named"))
            projects = direct_query(store.database, 'MATCH(p:ContextProject) RETURN p.name AS name,p.display_name AS display,labels(p) AS labels', {})
            self.assertEqual(len(projects), 1)
            self.assertTrue(projects[0]['name'].startswith('chat:'))
            self.assertEqual(projects[0]['display'], 'relate general chat')
            self.assertIn('Chat', projects[0]['labels'])
            self.assertEqual(direct_query(store.database, 'MATCH(e:CaptureEvent) RETURN count(e) AS n', {}), [{'n':1}])

    def test_repair_preserves_events_named_projects_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/'test.rl'
            def run(q, p, **kw): return direct_query(db, q, p, **kw)
            run('''CREATE(p:ContextProject {name:''})
                WITH p UNWIND ['one','two'] AS host
                CREATE(h:CaptureHost {id:host,name:host})-[:HAS_CONNECTION]->
                (c:CaptureConnection {id:host,server:'memory',agent:'codex',username:host,project:''})
                CREATE(c)-[:IN_PROJECT]->(p)
                CREATE(c)-[:HAS_EVENT]->(:CaptureEvent {id:host,payload:$input.payload})''',
                {'payload':json.dumps({'project':'','kind':'request','arguments':{'keep':'this'}})},read_only=False)
            run("CREATE(:ContextProject {name:'named'})-[:HAS_SESSION]->(:ContextSession {id:'preserved'})",{},read_only=False)
            repair = plan(run)
            self.assertEqual(len(repair['connections']),2)
            self.assertEqual(len(repair['backup']['events']),2)
            result = apply(run,repair)
            self.assertEqual(len(run("MATCH(p:ContextProject) WHERE p.name='' RETURN p",{})),0)
            projects = run('MATCH(p:ContextProject) RETURN p.name AS name',{})
            self.assertEqual(len(projects),3)
            self.assertIn({'name':'named'}, projects)
            for row in run('MATCH(e:CaptureEvent) RETURN e.payload AS payload',{}):
                event=json.loads(row['payload'])
                self.assertEqual(event['arguments'],{'keep':'this'})
                self.assertEqual(event['project_original'],'')
                self.assertTrue(event['project'].startswith('chat:'))
            second = plan(run)
            self.assertEqual(len(second['connections']),2)
            self.assertEqual(second['events'],[])
            apply(run,second)
