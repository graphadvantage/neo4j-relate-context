"""Route taps hosted in Docker to databases owned by the console's Linux runtime."""
from pathlib import Path
import json
import os
import tempfile

from .bootstrap import agent_database, aura_configured, canonical_agent, resolved_route
from .store import CaptureStore
from memory_graph import direct_query


class ContainerRoutes:
    def __init__(self, data, spool):
        self.directory = Path(data)/'agents'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.spool, self.stores = Path(spool), {}
        self.locks, self.errors, self.syncs = {}, [], {}
        self.credentials = os.environ.get('RELATE_TAP_AURA_CREDENTIALS')
        if not self.credentials and aura_configured():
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

    def ensure_agent(self, agent, replicate=False):
        agent = canonical_agent(agent)
        store = self.stores.get(agent)
        if store is None:
            database = agent_database(self.directory, agent)
            store = CaptureStore(database, self.spool,
                database.with_suffix('.offsets.json'), route_agent=agent, route_writer='console')
            with store.graph_lock:
                if not store.database.exists():
                    direct_query(store.database, 'RETURN 1 AS initialized', {}, read_only=False)
            self.stores[agent] = store
            self.locks[str(store.database)] = store.graph_lock
        # Replication waits for a live client route (or an explicit flush) so an
        # imported or foreign seed is inventoried without being published to Aura.
        if replicate and self.credentials and agent not in self.syncs:
            from aura_sync import AuraSync
            self.syncs[agent] = AuraSync(store.database, Path(self.credentials), store.graph_lock)

    def poll(self):
        self.errors = []
        # Imported databases get locks and inventory before a client connects; a
        # leftover or foreign .rl must not wedge health, so unconfigured stems are skipped.
        per_agent = os.environ.get('RELATE_TAP_DATABASE_LAYOUT') == 'per-agent'
        configured = os.environ.get('RELATE_TAP_VOLUME_AGENTS')
        for database in self.directory.glob('*/*.rl' if per_agent else '*.rl'):
            if not database.is_file() or database.is_symlink():
                continue
            try:
                agent = canonical_agent(database.stem)
            except ValueError:
                continue
            if per_agent and configured and agent not in configured.split(','):
                continue
            try:
                self.ensure_agent(agent)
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
                    self.ensure_agent(agent, replicate=True)
            except Exception as exc:
                self.errors.append({'file': file.name, 'error': type(exc).__name__, 'offset': 0})
        for store in self.stores.values():
            store.poll()
        self.flush_requests()

    def flush_requests(self):
        # The volume-owning console performs every flush and consumes the request,
        # so a restart never replays a stale push and no cross-process clock is compared.
        for file in self.spool.glob('*.flush.json'):
            try:
                agent = canonical_agent(file.name.split('.', 1)[0])
                json.loads(file.read_text())
            except (OSError, ValueError) as exc:
                self.errors.append({'file': file.name, 'error': type(exc).__name__, 'offset': 0})
                continue
            if not self.credentials:
                # Replication is not configured here; drop the request rather than
                # leaving flush_memory reporting a push that can never happen.
                file.unlink(missing_ok=True)
                continue
            try:
                self.ensure_agent(agent, replicate=True)
                self.syncs[agent].flush()
                file.unlink(missing_ok=True)
            except Exception as exc:
                self.errors.append({'file': file.name, 'error': type(exc).__name__, 'offset': 0})

    def statuses(self):
        return [{'agent': agent, 'database': store.database.name, 'database_path': str(store.database),
                 'state': 'retrying' if store.errors else 'ready', 'offsets': dict(store.offsets),
                 'commits': list(store.commits),
                 'errors': store.errors, 'replication': dict(self.syncs[agent].status) if agent in self.syncs else {'state': 'disabled'}} for agent, store in self.stores.items()]
