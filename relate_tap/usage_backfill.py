"""Add analytics metadata without changing raw names, IDs, or recorded content."""
import json
from .tool_identity import tool_identity
OBSERVED = '''MATCH(e:CaptureEvent)-[:USES_TOOL]->(t:ContextTool)
RETURN e.id AS id,t.id AS tool_id,t.name AS name,t.server AS source'''
REPORTED = '''MATCH(m:ContextMessage)-[:USES_TOOL]->(t:ContextTool)
OPTIONAL MATCH(m)-[:EXECUTES_QUERY]->(q:ContextQuery)
RETURN m.id AS id,t.id AS tool_id,t.name AS name,coalesce(m.mcp_source_id,q.mcp_source_id) AS source,q.id AS query_id'''
WRITE_OBSERVED = '''UNWIND $input.rows AS row
MATCH(e:CaptureEvent {id:row.id})-[:USES_TOOL]->(t:ContextTool {id:row.tool_id})
SET e.canonical_tool=row.canonical_name,e.mcp_source_id=row.mcp_source_id,e.evidence_type='observed',
 t.canonical_name=row.canonical_name,t.mcp_source_id=row.mcp_source_id,t.evidence_type='observed'
WITH e,row OPTIONAL MATCH(e)-[:SUBMITTED_QUERY]->(q:ContextQuery)
FOREACH(_ IN CASE WHEN q IS NULL THEN [] ELSE [1] END | SET q.evidence_type='observed',q.mcp_source_id=row.mcp_source_id)
RETURN count(DISTINCT e) AS n'''
WRITE_REPORTED = '''UNWIND $input.rows AS row
MATCH(m:ContextMessage {id:row.id})-[:USES_TOOL]->(t:ContextTool {id:row.tool_id})
SET m.canonical_tool=row.canonical_name,m.mcp_source_id=row.mcp_source_id,m.evidence_type='reported',
 t.canonical_name=row.canonical_name,t.evidence_type='reported'
WITH row OPTIONAL MATCH(q:ContextQuery {id:row.query_id})
FOREACH(_ IN CASE WHEN q IS NULL THEN [] ELSE [1] END |
 SET q.mcp_source_id=coalesce(q.mcp_source_id,row.mcp_source_id),q.evidence_type='reported')
RETURN count(*) AS n'''


def backfill(run):
    original={'observed':run(OBSERVED,{}),'reported':run(REPORTED,{})}
    for key,query in [('observed',WRITE_OBSERVED),('reported',WRITE_REPORTED)]:
        rows=[{**row,**tool_identity(row['name'],row['source'])} for row in original[key]]
        for start in range(0,len(rows),100):run(query,{'rows':rows[start:start+100]},read_only=False)
    run("MATCH(p:ContextProject {origin:'generated'}) WHERE p.name ENDS WITH ':general' SET p.display_name='relate general chat' RETURN count(p) AS n",{},read_only=False)
    run("MATCH(c:CaptureConnection {project_origin:'generated'}) WHERE c.project ENDS WITH ':general' SET c.project_display_name='relate general chat' RETURN count(c) AS n",{},read_only=False)
    payloads=run('MATCH(e:CaptureEvent) RETURN e.id AS id,e.payload AS payload',{})
    changes=[]
    for row in payloads:
        try: event=json.loads(row['payload'])
        except (ValueError,TypeError): continue
        if not isinstance(event,dict):continue
        if event.get('project_origin')=='generated' and str(event.get('project','')).endswith(':general'):
            event['project_display_name']='relate general chat'
            changes.append({'id':row['id'],'payload':json.dumps(event,ensure_ascii=False)})
    for start in range(0,len(changes),100):
        run('UNWIND $input.rows AS row MATCH(e:CaptureEvent {id:row.id}) SET e.payload=row.payload RETURN count(e) AS n',{'rows':changes[start:start+100]},read_only=False)
    return {'observed':len(original['observed']),'reported':len(original['reported']),'general_chat_payloads':len(changes)}


def main():
    import argparse
    import os
    import uuid
    import subprocess
    from pathlib import Path
    from contextlib import ExitStack
    from memory_graph import direct_query,RELATE
    from database_lock import DatabaseLock,FileLock
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-local',action='store_true')
    parser.add_argument('--aura',action='store_true')
    parser.add_argument('--seed',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    databases=[]
    if args.all_local:databases=[Path('/data/capture.rl'),*sorted(Path('/data/agents').glob('*/*.rl'))]
    if args.seed:databases+=sorted(args.seed.glob('*.rl'))
    databases=[db for db in databases if db.is_file()]
    if not databases and not args.aura:parser.error('Choose --all-local, --aura, or --seed')
    backup=Path('/data/backups')/('usage-'+str(uuid.uuid4()))
    if args.apply:backup.mkdir(parents=True,mode=0o700)
    def private_json(path,value):
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as target:json.dump(value,target)
    snapshot='''MATCH(n) WHERE n:ContextTool OR n:ContextMessage OR n:CaptureEvent OR n:ContextQuery
        OR (n:ContextProject AND n.origin='generated') OR (n:CaptureConnection AND n.project_origin='generated')
        RETURN labels(n) AS labels,properties(n) AS properties'''
    counts='MATCH(n) RETURN count(n) AS n'
    report={}
    with ExitStack() as locks:
        for db in databases:locks.enter_context(FileLock(db.with_suffix('.rl.sync.lock')))
        for db in databases:locks.enter_context(DatabaseLock(db))
        for index,db in enumerate(databases):
            def run(q,p,read_only=True,db=db):return direct_query(db,q,p,read_only=read_only,max_rows=0)
            before=run(counts,{})
            if args.apply:
                subprocess.run([RELATE,'clone',str(db),str(backup/(str(index)+'-'+db.name))],capture_output=True,check=True,timeout=60)
                report[str(db)]=backfill(run)
                if before!=run(counts,{}):raise ValueError('Backfill changed node count')
            else:
                report[str(db)]={'observed':len(run(OBSERVED,{})),'reported':len(run(REPORTED,{}))}
        if args.aura:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(os.environ['AURA_URI'],auth=(os.environ['AURA_USERNAME'],os.environ['AURA_PASSWORD'])) as driver:
                with driver.session(database=os.environ.get('AURA_DATABASE','neo4j')) as session:
                    def migrate(tx):
                        def run(q,p,read_only=True):return tx.run(q,input=p).data()
                        if args.apply:
                            private_json(backup/('aura-'+str(uuid.uuid4())+'.json'),run(snapshot,{}))
                            return backfill(run)
                        return {'observed':len(run(OBSERVED,{})),'reported':len(run(REPORTED,{}))}
                    report['aura']=(session.execute_write if args.apply else session.execute_read)(migrate)
        if args.seed and args.apply and (args.seed/'manifest.json').exists():
            import hashlib
            path=args.seed/'manifest.json';manifest=json.loads(path.read_text())
            private_json(backup/'seed-manifest.json',manifest)
            for row in manifest['databases']:
                row['sha256']=hashlib.sha256((args.seed/row['database']).read_bytes()).hexdigest()
            path.write_text(json.dumps(manifest))
    if args.apply:
        report['backup']=str(backup);private_json(backup/'report.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
