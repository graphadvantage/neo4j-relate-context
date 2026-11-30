"""Create the account key constraint before concurrent capture publishers run."""
from .identity_migration import USER_CONSTRAINT


def ensure_user_schema(credentials):
    values={}
    for line in credentials.read_text().splitlines():
        line=line.strip()
        if line.startswith('export '): line=line[7:].strip()
        key,sep,value=line.partition('=')
        if not sep or key.strip().startswith('#'): continue
        value=value.strip()
        if len(value)>1 and value[0]==value[-1] and value[0] in "\"'": value=value[1:-1]
        values[key.strip()]=value
    try:
        from neo4j import GraphDatabase
        with GraphDatabase.driver(values['NEO4J_URI'],auth=(values['NEO4J_USERNAME'],values['NEO4J_PASSWORD'])) as driver:
            with driver.session(database=values.get('NEO4J_DATABASE','neo4j')) as session:
                session.run(USER_CONSTRAINT).consume()
    except ImportError:
        raise ValueError('Aura replication schema setup requires relate-tap[console]') from None
    except Exception:
        raise ValueError('CaptureUser key constraint unavailable; check Aura or run identity migration') from None
