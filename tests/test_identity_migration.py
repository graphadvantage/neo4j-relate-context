import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory_graph import direct_query
from relate_tap.identity_migration import migrate_local
from relate_tap.os_user import client_username
from relate_tap.store import CaptureStore


class IdentityMigrationTest(unittest.TestCase):
    def test_automatic_migration_reads_beyond_cli_row_limit_merges_aliases_and_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            db=root/'capture.rl'
            for alias in ['laptop.local','network.example']:
                event={'host':alias,'username':'person','project':'chat:'+alias,
                       'project_origin':'generated','project_original':'','kind':'request','arguments':{'keep':True}}
                direct_query(db,'''MERGE(h:CaptureHost {id:$input.alias,name:$input.alias})
                    MERGE(p:ContextProject {name:$input.project,origin:'generated'})
                    WITH h,p UNWIND range(1,65) AS n
                    CREATE(c:CaptureConnection {id:$input.alias+toString(n),username:'person',agent:'codex',
                        project:$input.project,project_origin:'generated',project_display_name:'General chat',server:'memory'})
                    CREATE(h)-[:HAS_CONNECTION]->(c)
                    CREATE(c)-[:IN_PROJECT]->(p)
                    CREATE(c)-[:HAS_EVENT]->(:CaptureEvent {id:c.id,timestamp:'2026-11-30',payload:$input.payload})''',
                    {'alias':alias,'project':event['project'],'payload':json.dumps(event)},read_only=False)
            CaptureStore(db,root,root/'offsets.json',window=2)
            users=direct_query(db,'MATCH(u:CaptureUser) RETURN u.name AS name,labels(u) AS labels',{})
            self.assertEqual(len(users),1)
            self.assertEqual(users[0]['name'],'person')
            self.assertNotIn('CaptureHost',users[0]['labels'])
            counts=direct_query(db,'''MATCH(:CaptureUser {name:'person'})-[:HAS_CONNECTION]->(c)
                WITH count(c) AS connections MATCH(e:CaptureEvent) RETURN connections,count(e) AS events''',{})
            self.assertEqual(counts,[{'connections':130,'events':130}])
            self.assertEqual(direct_query(db,'MATCH(p:ContextProject) RETURN count(p) AS n',{}),[{'n':1}])
            payloads=direct_query(db,'MATCH(e:CaptureEvent) RETURN e.payload AS payload',{},max_rows=0)
            self.assertEqual({json.loads(r['payload'])['host'] for r in payloads},{'laptop.local','network.example'})
            for row in payloads:
                event=json.loads(row['payload'])
                self.assertEqual(event['arguments'],{'keep':True})
                self.assertEqual(event['project_original'],'')
                self.assertTrue(event['project'].startswith('chat:os-user:'))
            self.assertIsNone(migrate_local(db))
            self.assertEqual(len(list((root/'backups').iterdir())),1)

    def test_container_does_not_substitute_root_when_host_user_is_missing(self):
        with patch.dict(os.environ,{'RELATE_TAP_MANAGED_AURA':'1','RELATE_TAP_CLIENT_USERNAME':''}):
            with self.assertRaisesRegex(ValueError,'must be forwarded'): client_username()

    def test_duplicate_user_nodes_merge_without_losing_connections(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'test.rl'
            direct_query(db,'''UNWIND [1,2] AS n
                CREATE(u:CaptureUser {name:'person'})
                CREATE(u)-[:HAS_CONNECTION]->(:CaptureConnection {id:toString(n),username:'person',
                    host:'laptop',server:'memory',agent:'codex',project:'repo'})''',{},read_only=False)
            migrate_local(db)
            self.assertEqual(direct_query(db,'MATCH(u:CaptureUser) RETURN count(u) AS n',{}),[{'n':1}])
            self.assertEqual(direct_query(db,'MATCH(:CaptureUser)-[r:HAS_CONNECTION]->() RETURN count(r) AS n',{}),[{'n':2}])
