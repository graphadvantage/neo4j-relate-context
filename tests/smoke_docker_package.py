"""Disposable concurrency/restart check for the built Docker package. No Aura or real data."""
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import time
import uuid


def docker(*args, **kwargs):
    return subprocess.run(['docker',*args],check=True,capture_output=True,text=True,timeout=60,**kwargs).stdout


def main():
    name='relate-package-check-'+uuid.uuid4().hex[:8]
    volumes=[name+'-'+kind for kind in ('capture','desktop','claude','codex','spool')]
    try:
        for volume in volumes: docker('volume','create',volume)
        def start():
            args=['run','-d','--rm','--init','--name',name,'-p','127.0.0.1::8080','--entrypoint','relate-start',
                  '-e','RELATE_TAP_DATABASE_LAYOUT=per-agent','-e','RELATE_TAP_DATABASE_DIR=/data/agents',
                  '-e','RELATE_TAP_MANAGED_AURA=1']
            for volume,target in zip(volumes,('/data','/data/agents/claude-desktop','/data/agents/claude-code','/data/agents/codex','/spool')):
                args += ['--mount','type=volume,source='+volume+',target='+target]
            docker(*args,'relate-tap:local','relate-console')
            for _ in range(150):
                try:
                    docker('exec',name,'python3','-c',"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health',timeout=1)")
                    return
                except subprocess.CalledProcessError: time.sleep(.2)
            raise RuntimeError('Disposable console did not become ready')
        start()
        # Run a real host tap and host stdio child against the Docker ingest endpoint.
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            server=base/'host-mcp.py'
            server.write_text("import sys,json\nfor line in sys.stdin:\n m=json.loads(line); print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'structuredContent':{'rows':[{'value':42}]},'content':[]}}),flush=True)\n")
            port=docker('port',name,'8080/tcp').strip().rsplit(':',1)[1]
            messages=[{'jsonrpc':'2.0','id':0,'method':'initialize','params':{'clientInfo':{'name':'claude-ai','version':'fixture'}}},
                      {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'read-cypher','arguments':{'query':'RETURN $value AS value','parameters':{'value':42}}}}]
            env={**os.environ,'RELATE_TAP_WRITER':'remote','RELATE_TAP_HOME':str(base/'home'),
                 'RELATE_TAP_SPOOL':str(base/'host-spool'),'RELATE_TAP_DATABASE_DIR':str(base/'host-databases'),
                 'RELATE_TAP_CONSOLE_URL':'http://127.0.0.1:'+port}
            result=subprocess.run([sys.executable,'-B','-m','relate_tap.tap','--name','host-fixture','--project','fixture','--',sys.executable,str(server)],
                input=''.join(json.dumps(m)+'\n' for m in messages),text=True,capture_output=True,env=env,timeout=45,check=True)
            self_rows=[json.loads(line) for line in result.stdout.splitlines()]
            assert [row['id'] for row in self_rows]==[0,1]
            assert self_rows[1]['result']['structuredContent']['rows']==[{'value':42}]
            assert not (base/'host-spool').exists()
            assert not (base/'host-databases').exists()
        host_probe="""from pathlib import Path
from memory_graph import direct_query
from database_lock import DatabaseLock
path=Path('/data/agents/claude-desktop/claude-desktop.rl')
assert path.exists()
with DatabaseLock(path):
    rows=direct_query(path,'MATCH (q:ContextQuery) RETURN q.cypher AS cypher',{})
assert rows==[{'cypher':'RETURN $value AS value'}],rows
"""
        for attempt in range(30):
            try:
                docker('exec',name,'python3','-c',host_probe)
                break
            except subprocess.CalledProcessError:
                if attempt==29: raise
                time.sleep(.1)
        project='git:github.com/package-fixture/repository'
        def record(index):
            messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'clientInfo':{'name':'codex','version':'smoke'}}},
                      {'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'record_turn','arguments':{
                          'session':'package-smoke','turn':str(uuid.uuid4()),'prompt':'concurrent fixture '+str(index),
                          'response':'saved fixture'}}}]
            output=docker('exec','-i','-e','RELATE_TAP_CLIENT_GIT_DIR=/host/repo/.git',
                          '-e','RELATE_TAP_CLIENT_ORIGIN=https://github.com/package-fixture/repository.git',
                          '-e','RELATE_TAP_CLIENT_USERNAME='+getpass.getuser(),
                          name,'python3','-m','relate_tap.docker_mcp','memory','--agent','codex',
                          input=''.join(json.dumps(m)+'\n' for m in messages))
            rows=[json.loads(line) for line in output.splitlines()]
            assert project in rows[0]['result']['instructions']
            assert not rows[1]['result'].get('isError'),rows[1]
        reader = """import json,urllib.request
base='http://127.0.0.1:8080'
sources=json.load(urllib.request.urlopen(base+'/api/sources'))
source=next((s['id'] for s in sources if s['name']=='codex.rl'),None)
if source:
    body=json.dumps({'source':source,'query':'MATCH (t:ContextTurn) RETURN count(t) AS turns','parameters':{}}).encode()
    result=json.load(urllib.request.urlopen(urllib.request.Request(base+'/api/query',data=body,headers={'Content-Type':'application/json'})))
    assert 0 <= result['rows'][0]['turns'] <= 4,result
"""
        def read_concurrently():
            for _ in range(5):
                docker('exec',name,'python3','-c',reader)
                time.sleep(.05)
        with ThreadPoolExecutor(max_workers=5) as pool:
            reads=pool.submit(read_concurrently)
            list(pool.map(record,range(4)))
            reads.result()
        probe="""import json
from database_lock import DatabaseLock
from memory_graph import direct_query
path='/data/agents/codex/codex.rl'
with DatabaseLock(path):
    rows=direct_query(path,'MATCH (p:ContextProject:Code)-[:HAS_SESSION]->(:ContextSession)-[:HAS_TURN]->(t:ContextTurn) RETURN p.name AS project, count(t) AS turns',{})
assert rows==[{'project':'git:github.com/package-fixture/repository','turns':4}],rows
print(json.dumps(rows))
"""
        docker('exec',name,'python3','-c',probe)
        docker('stop',name)
        start()
        docker('exec',name,'python3','-c',probe)
        docker('exec',name,'python3','-c',host_probe)
        print('PASS: host stdio capture → Docker with no host DB;  four concurrent tapped MCP writers plus console reads; canonical Code scope; per-database volume; all four turns survived recreation.')
    finally:
        subprocess.run(['docker','stop',name],capture_output=True)
        for volume in volumes: subprocess.run(['docker','volume','rm',volume],capture_output=True)


if __name__=='__main__': main()
