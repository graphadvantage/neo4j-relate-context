import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from memory_graph import direct_query
from relate_tap.remote_capture import ingest
from relate_tap.server import create_app
from relate_tap.tap import Recorder


class RemoteCaptureTest(unittest.TestCase):
    def test_host_recorder_forwards_without_spool_database_or_worker(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            'RELATE_TAP_WRITER':'remote','RELATE_TAP_HOME':folder}), patch('relate_tap.remote_capture.RemoteCapture') as remote, patch('relate_tap.tap.start_worker') as worker:
            spool=Path(folder)/'must-not-exist'
            recorder=Recorder(spool,'host-neo4j','claude-desktop','project')
            recorder.emit('connected')
            recorder.observe(json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'read-cypher','arguments':{'query':'RETURN 1','password':'fixture-private'}}}).encode(),'request')
            recorder.close(0)
            self.assertFalse(spool.exists())
            worker.assert_not_called()
            events=[call.args[1] for call in remote.return_value.post.call_args_list if call.args[0]=='event']
            request=next(e for e in events if e['kind']=='request')
            self.assertEqual(request['arguments']['password'],'[REDACTED]')
            self.assertIsNone(recorder.fd)

    def test_ingest_rejects_path_traversal_and_redacts_again(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            with self.assertRaises(ValueError):
                ingest(base/'spool',base/'agents',{'route':{'connection':'../escape'}})
            connection=str(uuid.uuid4())
            event={'id':str(uuid.uuid4()),'connection':connection,'kind':'connected',
                   'server':'host-neo4j','host':'host','username':'user','timestamp':'2026-11-28T00:00:00+00:00','password':'private'}
            ingest(base/'spool',base/'agents',{'event':event})
            saved=json.loads((base/'spool'/(connection+'.jsonl')).read_text())
            self.assertEqual(saved['password'],'[REDACTED]')
            self.assertTrue(saved['redacted'])

    def test_api_route_and_event_reach_docker_agent_database(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{'RELATE_TAP_DATABASE_LAYOUT':'per-agent'}):
            base=Path(folder); app=create_app(base/'data',base/'spool')
            connection=str(uuid.uuid4())
            with TestClient(app) as client:
                route={'connection':connection,'agent':'claude-desktop','host':'host','server':'local-neo4j',
                       'last_seen':'2026-11-28T00:00:00+00:00','connected':True,'username':'user'}
                self.assertEqual(client.post('/api/capture',json={'route':route}).status_code,200)
                event={'id':str(uuid.uuid4()),'connection':connection,'kind':'request','timestamp':'2026-11-28T00:00:00+00:00',
                       'server':'local-neo4j','host':'host','username':'user','agent':'claude-desktop',
                       'tool':'read-cypher','call_id':str(uuid.uuid4()),'cypher':'RETURN 1 AS n','parameters':{}}
                response=client.post('/api/capture',json={'event':event})
                self.assertEqual(response.json()['state'],'spooled')
                import time
                path=base/'data/agents/claude-desktop/claude-desktop.rl'
                for _ in range(40):
                    if path.exists():
                        from database_lock import DatabaseLock
                        with DatabaseLock(path):
                            rows=direct_query(path,'MATCH (q:ContextQuery) RETURN q.cypher AS cypher',{})
                        if rows: break
                    time.sleep(.05)
                self.assertEqual(rows,[{'cypher':'RETURN 1 AS n'}])
            self.assertFalse((base/'host-databases').exists())

class ClientIdentityTest(unittest.TestCase):
    def test_container_recorder_uses_only_forwarded_host_identity(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            'RELATE_TAP_WRITER':'console','RELATE_TAP_MANAGED_AURA':'1',
            'RELATE_TAP_CLIENT_HOST':'My-MacBook.local','RELATE_TAP_CLIENT_USERNAME':'person',
            'RELATE_TAP_HOME':folder}), patch('relate_tap.tap.socket.gethostname',side_effect=AssertionError('Container hostname must not be resolved')), \
             patch('relate_tap.os_user.os_username',side_effect=AssertionError('Container username must not be resolved')):
            recorder=Recorder(Path(folder)/'spool','memory','claude-desktop')
            recorder.emit('connected')
            self.assertEqual(recorder.route['host'],'My-MacBook.local')
            self.assertEqual(recorder.route['username'],'person')
            self.assertNotIn('runtime_host',recorder.route)
            self.assertNotIn('runtime_username',recorder.route)
            self.assertEqual(recorder.route['host_identity_source'],'client_reported')
            event=json.loads(recorder.path.read_text().splitlines()[0])
            self.assertEqual(event['host'],'My-MacBook.local')
            self.assertEqual(event['username'],'person')
            self.assertNotIn('runtime_host',event)
            self.assertNotIn('runtime_username',event)
            recorder.close(0)


if __name__=='__main__': unittest.main()
