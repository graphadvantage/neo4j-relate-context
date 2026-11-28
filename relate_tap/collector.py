"""Route taps hosted in Docker to databases owned by the console's Linux runtime."""
from pathlib import Path
import json
import os
import tempfile

from .bootstrap import agent_database, canonical_agent, resolved_route
from .store import CaptureStore
from memory_graph import direct_query


class ContainerRoutes:
    def __init__(self, data, spool):
        self.directory = Path(data)/'agents'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.spool, self.stores = Path(spool), {}
        self.locks, self.errors, self.syncs = {}, [], {}
        self.flushes = {}
        self.credentials = os.environ.get('RELATE_TAP_AURA_CREDENTIALS')
        if not self.credentials and all(os.environ.get('AURA_'+key) for key in ('URI','USERNAME','PASSWORD')):
            credentials = self.directory/'enterprise.env'
            fd, temporary = tempfile.mkstemp(dir=self.directory, prefix='.enterprise-')
            try:
                with os.fdopen(fd, 'w') as target:
                    for key in ('URI','USERNAME','PASSWORD','DATABASE'):
                        value = os.environ.get('AURA_'+key, 'neo4j' if key == 'DATABASE' else '')
                        if '\n' in value or '\r' in value:
                            raise ValueError('Invalid Aura connection value')
                        target.write('NEO4J_'+key+'='+value+'\n')
                os.replace(temporary, credentials)
            finally:
                if os.path.exists(temporary): os.unlink(temporary)
            self.credentials = str(credentials)

    def ensure_agent(self, agent):
        agent = canonical_agent(agent)
        if agent in self.stores:
            return
        database = agent_database(self.directory, agent)
        store = CaptureStore(database, self.spool,
            database.with_suffix('.offsets.json'), route_agent=agent, route_writer='console')
        with store.graph_lock:
            if not store.database.exists():
                direct_query(store.database, 'RETURN 1 AS initialized', {}, read_only=False)
        self.stores[agent] = store
        self.locks[str(store.database)] = store.graph_lock
        if self.credentials:
            from aura_sync import AuraSync
            self.syncs[agent] = AuraSync(store.database, Path(self.credentials), store.graph_lock)

    def poll(self):
        self.errors = []
        # Imported databases get locks, replication, and inventory before a client connects.
        pattern = '*/*.rl' if os.environ.get('RELATE_TAP_DATABASE_LAYOUT') == 'per-agent' else '*.rl'
        for database in self.directory.glob(pattern):
            try:
                if database.is_file() and not database.is_symlink():
                    self.ensure_agent(database.stem)
            except Exception as exc:
                self.errors.append({'file': database.name, 'error': type(exc).__name__, 'offset': 0})
        for file in self.spool.glob('*.route.json'):
            try:
                raw = file.read_text()
            except FileNotFoundError:
                continue
            try:
                route = resolved_route(json.loads(raw))
                agent = canonical_agent(route.get('agent'))
                if agent and route.get('writer') == 'console':
                    self.ensure_agent(agent)
            except Exception as exc:
                self.errors.append({'file': file.name, 'error': type(exc).__name__, 'offset': 0})
        for agent, store in self.stores.items():
            store.poll()
            file = self.spool/(agent+'.flush.json')
            try:
                if file.exists() and agent in self.syncs:
                    requested = json.loads(file.read_text())['requested_at']
                    if requested > self.flushes.get(agent, 0):
                        self.syncs[agent].flush()
                        self.flushes[agent] = requested
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.errors.append({'file': file.name, 'error': type(exc).__name__, 'offset': 0})

    def statuses(self):
        return [{'agent': agent, 'database': store.database.name, 'database_path': str(store.database),
                 'state': 'retrying' if store.errors else 'ready', 'offsets': dict(store.offsets),
                 'commits': list(store.commits),
                 'errors': store.errors, 'replication': dict(self.syncs[agent].status) if agent in self.syncs else {'state': 'disabled'}} for agent, store in self.stores.items()]
