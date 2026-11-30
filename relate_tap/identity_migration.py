"""Migrate hostname-based capture ownership to durable Host OS User ownership."""
import json

from .project_context import capture_context
from .os_user import os_user_id

CONNECTIONS = '''MATCH(c:CaptureConnection)
OPTIONAL MATCH(h:CaptureHost)-[:HAS_CONNECTION]->(c) WHERE NOT h:CaptureUser
RETURN properties(c) AS connection,h.name AS host,h.id AS legacy_host_id'''
EVENTS = '''MATCH(c:CaptureConnection)-[:HAS_EVENT]->(e:CaptureEvent)
RETURN c.id AS connection,e.id AS id,e.payload AS payload'''
LEGACY = '''MATCH(h:CaptureHost) WHERE NOT h:CaptureUser RETURN properties(h) AS properties'''
PROJECTS = '''MATCH(p:ContextProject) WHERE p.origin='generated'
RETURN properties(p) AS properties,labels(p) AS labels'''
USER_NODES = """MATCH(u:CaptureUser) OPTIONAL MATCH(u)-[:HAS_CONNECTION]->(c)
RETURN properties(u) AS properties,collect(c.id) AS connections"""
MERGE_USERS = """MATCH(u:CaptureUser)
WITH u.name AS name,collect(u) AS users WHERE size(users)>1
WITH head(users) AS canonical,tail(users) AS duplicates
UNWIND duplicates AS duplicate
OPTIONAL MATCH(duplicate)-[r:HAS_CONNECTION]->(c)
FOREACH(_ IN CASE WHEN c IS NULL THEN [] ELSE [1] END |
 MERGE(canonical)-[:HAS_CONNECTION]->(c) DELETE r)
WITH DISTINCT duplicate DELETE duplicate RETURN count(*) AS removed"""
DUPLICATE_USERS = """MATCH(u:CaptureUser) WITH u.name AS name,count(u) AS n
WHERE n>1 RETURN name,n"""
USER_CONSTRAINT = 'CREATE CONSTRAINT capture_user_name IF NOT EXISTS FOR (u:CaptureUser) REQUIRE u.name IS UNIQUE'

UPDATE_CONNECTIONS = '''UNWIND $input.rows AS row
MATCH(c:CaptureConnection {id:row.connection})
SET c.username=row.username,c.host=row.host,c.project=row.project,
    c.project_display_name=row.project_display_name,c.project_kind=row.project_kind,
    c.project_origin=row.project_origin,c.project_original=row.project_original,
    c.context_kind=row.context_kind
MERGE(u:CaptureUser {name:row.username})
SET u.username=row.username,u.id=row.os_user_id
MERGE(u)-[:HAS_CONNECTION]->(c)
MERGE(p:ContextProject {name:row.project})
FOREACH(_ IN CASE WHEN row.project_origin='generated' THEN [1] ELSE [] END |
 SET p.display_name=row.project_display_name,p.origin='generated',p.kind='Project',
     p.os_user=row.username,p.agent=row.agent,p.host_id=null)
FOREACH(_ IN CASE WHEN row.context_kind='Chat' THEN [1] ELSE [] END | SET p:Chat)
FOREACH(_ IN CASE WHEN row.context_kind='Code' THEN [1] ELSE [] END | SET p:Code)
MERGE(c)-[:IN_PROJECT]->(p)
WITH c,row
OPTIONAL MATCH(c)-[old:IN_PROJECT]->(previous:ContextProject)
WHERE previous.name=row.previous_project AND previous.name<>row.project
FOREACH(rel IN CASE WHEN old IS NULL THEN [] ELSE [old] END | DELETE rel)
WITH DISTINCT c
OPTIONAL MATCH(legacy:CaptureHost)-[old:HAS_CONNECTION]->(c) WHERE NOT legacy:CaptureUser
FOREACH(rel IN CASE WHEN old IS NULL THEN [] ELSE [old] END | DELETE rel)
RETURN count(DISTINCT c) AS connections'''
UPDATE_EVENTS = '''UNWIND $input.rows AS row
MATCH(e:CaptureEvent {id:row.id}) SET e.payload=row.payload RETURN count(e) AS events'''
CLEAN_PROJECTS = '''MATCH(p:ContextProject)
WHERE (p.name IN $input.names OR p.name IS NULL OR trim(p.name)='') AND NOT EXISTS { MATCH(p)--() }
DELETE p RETURN count(*) AS removed'''
CLEAN_HOSTS = '''MATCH(h:CaptureHost) WHERE NOT h:CaptureUser AND NOT EXISTS { MATCH(h)--() }
DELETE h RETURN count(*) AS removed'''
NEEDS_MIGRATION = '''MATCH(c:CaptureConnection)
WHERE EXISTS { MATCH(h:CaptureHost)-[:HAS_CONNECTION]->(c) WHERE NOT h:CaptureUser }
 OR NOT EXISTS { MATCH(:CaptureUser)-[:HAS_CONNECTION]->(c) }
 OR c.project IS NULL OR trim(c.project)=''
 OR (c.project_origin='generated' AND NOT c.project STARTS WITH 'chat:os-user:')
RETURN count(c) AS connections'''


def plan(run):
    originals = run(CONNECTIONS, {})
    events = run(EVENTS, {})
    rows, by_connection = [], {}
    for original in originals:
        c = original['connection']
        username = str(c.get('username') or '').strip()
        if username.casefold()=='root':
            raise ValueError('Root ownership must be imputed before identity migration: '+c['id'])
        if not username:
            raise ValueError('Capture connection lacks OS username: '+c['id'])
        context = {**c, 'username':username}
        if c.get('project_origin') == 'generated':
            context['project'] = None
        context = capture_context(context)
        row = {k:context.get(k) for k in ('project','project_display_name','project_kind','project_origin','project_original','context_kind','agent')}
        row.update(connection=c['id'],username=username,os_user_id=os_user_id(username),host=c.get('host') or original['host'],previous_project=c.get('project'))
        # Keep original submitted attribution across repeated migrations.
        row['project_original'] = c.get('project_original',c.get('project') if context.get('project_origin')=='generated' else None)
        rows.append(row)
        by_connection[c['id']] = row
    payloads = []
    for original in events:
        event = json.loads(original['payload'])
        context = by_connection[original['connection']]
        if not event.get('username'):
            event['username'] = context['username']
        if context['project_origin']=='generated' and (not event.get('project') or event.get('project')==context['previous_project'] or event.get('project_origin')=='generated'):
            event.setdefault('project_original',event.get('project'))
            event.update({k:context[k] for k in ('project','project_display_name','project_origin','project_kind','context_kind')})
        payload = json.dumps(event,ensure_ascii=False)
        if json.loads(original['payload']) != event:
            payloads.append({'id':original['id'],'payload':payload})
    return {'connections':rows,'events':payloads,
            'backup':{'connections':originals,'events':events,'hosts':run(LEGACY,{}),'users':run(USER_NODES,{}),'projects':run(PROJECTS,{})}}


def apply(run, repair):
    run(MERGE_USERS,{},read_only=False)
    for query,rows in ((UPDATE_CONNECTIONS,repair['connections']),(UPDATE_EVENTS,repair['events'])):
        for start in range(0,len(rows),100):
            run(query,{'rows':rows[start:start+100]},read_only=False)
    run(CLEAN_PROJECTS,{'names':[r['previous_project'] for r in repair['connections'] if r['previous_project'] != r['project']]},read_only=False)
    run(CLEAN_HOSTS,{},read_only=False)
    if run(NEEDS_MIGRATION,{})[0]['connections']:
        raise ValueError('Capture ownership migration is incomplete')
    if run(LEGACY,{}):
        raise ValueError('Legacy hosts have unexpected relationships; preserved for inspection')
    return {'connections':len(repair['connections']),'events_updated':len(repair['events']),
            'os_users':sorted({r['username'] for r in repair['connections']})}


def migrate_local(database):
    """Caller owns the database lock. Back up before the first migration write."""
    import os
    import subprocess
    import uuid
    from pathlib import Path
    from memory_graph import direct_query, RELATE
    def run(q,p,**kw): return direct_query(database,q,p,max_rows=0,**kw)
    if not run(NEEDS_MIGRATION,{})[0]['connections'] and not run(LEGACY,{}) and not run(DUPLICATE_USERS,{}):
        return None
    backup = Path(database).parent/'backups'/('os-user-'+str(uuid.uuid4()))
    backup.mkdir(parents=True,mode=0o700)
    subprocess.run([RELATE,'clone',str(database),str(backup/Path(database).name)],
                   capture_output=True,check=True,timeout=60)
    repair=plan(run)
    path=backup/'migration.json'
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as target: json.dump(repair,target)
    return apply(run,repair)


def main():
    """Explicit maintenance entry point; default is a read-only plan."""
    import argparse
    import os
    from pathlib import Path
    import uuid
    from contextlib import ExitStack
    from database_lock import DatabaseLock, FileLock
    from memory_graph import direct_query, RELATE
    import subprocess
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aura',action='store_true')
    parser.add_argument('--all-local',action='store_true')
    parser.add_argument('--database',type=Path,action='append',default=[])
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--backup-dir',type=Path,default=Path('/data/backups'))
    args=parser.parse_args()
    databases=list(args.database)
    if args.all_local:
        databases.extend([Path('/data/capture.rl'),*sorted(Path('/data/agents').glob('*/*.rl'))])
    databases=sorted({db.resolve() for db in databases if db.is_file()})
    if not databases and not args.aura: parser.error('Choose --database, --all-local or --aura')
    backup=args.backup_dir/('os-user-'+str(uuid.uuid4()))
    if args.apply: backup.mkdir(parents=True,mode=0o700)
    def private_json(path,value):
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as target: json.dump(value,target)
    counts='''MATCH(c:CaptureConnection) WITH count(c) AS connections
              MATCH(e:CaptureEvent) RETURN connections,count(e) AS events'''
    report={}
    with ExitStack() as locks:
        for db in databases: locks.enter_context(FileLock(db.with_suffix('.rl.sync.lock')))
        for db in databases: locks.enter_context(DatabaseLock(db))
        pending=[]
        for index,db in enumerate(databases):
            def run(q,p,read_only=True,db=db): return direct_query(db,q,p,read_only=read_only,max_rows=0)
            repair=plan(run)
            before=run(counts,{})
            if args.apply:
                subprocess.run([RELATE,'clone',str(db),str(backup/(str(index)+'-'+db.name))],
                               capture_output=True,check=True,timeout=60)
                private_json(backup/(str(index)+'-plan.json'),repair)
            pending.append((db,run,repair,before))
        if args.aura:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(os.environ['AURA_URI'],auth=(os.environ['AURA_USERNAME'],os.environ['AURA_PASSWORD'])) as driver:
                with driver.session(database=os.environ.get('AURA_DATABASE','neo4j')) as session:
                    def migrate(tx):
                        def run(q,p,read_only=True): return tx.run(q,input=p).data()
                        repair=plan(run)
                        before=run(counts,{})
                        if args.apply:
                            # The backup exists before the transaction makes any changes.
                            private_json(backup/('aura-plan-'+str(uuid.uuid4())+'.json'),repair)
                            result=apply(run,repair)
                            if run(counts,{})!=before: raise ValueError('Aura capture counts changed')
                            return result
                        return {'connections':len(repair['connections']),'events':len(repair['events'])}
                    report['aura']=(session.execute_write if args.apply else session.execute_read)(migrate)
                    if args.apply: session.run(USER_CONSTRAINT).consume()
        for db,run,repair,before in pending:
            if args.apply:
                report[str(db)]=apply(run,repair)
                if run(counts,{})!=before: raise ValueError('Local capture counts changed')
            else: report[str(db)]={'connections':len(repair['connections']),'events':len(repair['events'])}
    if args.apply:
        report['backup']=str(backup)
        private_json(backup/'report.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
