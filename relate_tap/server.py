"""Docker-hosted console and single Relate spool collector."""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import subprocess
import threading
from collections import deque
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .sources import Sources
from .store import CaptureStore
from .registry import registry
from .collector import ContainerRoutes
from .bootstrap import agent_database
from .diagnostics import Diagnostics
from .intent_recall import IntentRecall
from .cowork_metrics import CoworkMetrics
from .query_recall_metrics import QueryRecallMetrics
from .query_reuse_metrics import QueryReuseMetrics
from .os_user_topology import OSUserTopology
from .routes import register
from .recall_chyron import preview_limit
from memory_graph import RELATE, direct_query


class Console:
    """Owns the console's collaborators and shared runtime state.

    Grouping the stores, metrics and background loops here keeps ``create_app``
    a thin wiring step and lets the route handlers in ``routes.py`` depend on a
    single object instead of a dozen closures.
    """

    def __init__(self, data, spool, frontend, config):
        self.data = data
        self.spool = spool
        self.frontend = frontend
        self.chyron_preview_chars = preview_limit()
        self.store = CaptureStore(data / "capture.rl", spool, data / "offsets.json")
        self.container_routes = ContainerRoutes(data, spool)
        self.sources = Sources(self.store.database, config, self.store.graph_lock,
                               os.environ.get("RELATE_CONSOLE_SOURCE_DIR"), self.container_routes.directory)
        self.sources.database_locks = self.container_routes.locks
        self.sync = None
        self.recall = IntentRecall(self.sources)
        self.cowork_metrics = CoworkMetrics(self.store.database, self.store.graph_lock)
        self.query_recall_metrics = QueryRecallMetrics(self.store.database, self.store.graph_lock)
        self.query_reuse_metrics = QueryReuseMetrics(self.recall.run)
        self.os_user_topology = OSUserTopology(self.sources)
        self.diagnostics = Diagnostics(data)
        self.stop = asyncio.Event()
        self.recall_activity = deque(maxlen=100)
        self.recall_activity_lock = threading.Lock()

    # -- shared helpers -----------------------------------------------------
    def recall_receipts(self):
        with self.recall_activity_lock:
            return [dict(row) for row in self.recall_activity]

    def capture_errors(self, agents, snapshot=None):
        snapshot = snapshot or self.store.snapshot()
        errors = [{**e, 'source': 'console collector'} for e in snapshot['errors']]
        errors.extend({**e, 'source': 'container capture'} for e in self.container_routes.errors)
        for agent in agents:
            errors.extend({**e, 'source': agent['agent']} for e in agent.get('errors', []))
            push = agent.get('replication', {})
            if push.get('error'):
                errors.append({'source': agent['agent']+' Aura push', 'error': push['error'], 'file': agent.get('database', '')})
        return errors

    # -- background loops ---------------------------------------------------
    async def collect(self):
        while not self.stop.is_set():
            await asyncio.to_thread(self.store.poll)
            await asyncio.to_thread(self.container_routes.poll)
            errors = self.capture_errors(registry(self.spool)['agents'] + self.container_routes.statuses())
            await asyncio.to_thread(self.diagnostics.update, errors)
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass

    async def promote_intents(self):
        while not self.stop.is_set():
            if all(os.environ.get('AURA_'+key) for key in ('URI','USERNAME','PASSWORD')):
                await asyncio.to_thread(self.recall.coding_search.prepare)
            try:
                if self.recall.enabled():
                    await asyncio.to_thread(self.recall.promote)
            except Exception as exc:
                self.recall.status={'state':'retrying','error':type(exc).__name__}
                self.diagnostics.report('Intent promotion','Promotion failed ('+type(exc).__name__+'); retrying.')
            # Count saved intents in the background, even when promotion fails.
            # The topology event stream never waits for a remote Aura query.
            await asyncio.to_thread(self.recall.refresh_intent_statistics)
            try:
                await asyncio.wait_for(self.stop.wait(),timeout=30)
            except asyncio.TimeoutError:
                pass

    async def refresh_users(self):
        while not self.stop.is_set():
            await asyncio.to_thread(self.os_user_topology.refresh)
            await asyncio.to_thread(self.query_reuse_metrics.refresh)
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=10)
            except asyncio.TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(self):
        # One app process per data volume, including when launched manually.
        import fcntl
        owner = (self.data / "collector.lock").open("a")
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            owner.close()
            raise RuntimeError("A collector already owns this data volume") from None
        # Fail startup when the binary cannot execute (e.g. incompatible libc).
        try:
            subprocess.run([RELATE, "--version", "--json"], check=True, capture_output=True, timeout=10)
            with self.store.graph_lock:
                if not self.store.database.exists():
                    direct_query(self.store.database, 'RETURN 1 AS initialized', {}, read_only=False)
        except (OSError, subprocess.SubprocessError):
            owner.close()
            raise RuntimeError("Relate CLI cannot run in this environment") from None
        credentials = os.environ.get("RELATE_TAP_AURA_CREDENTIALS")
        if credentials:
            from aura_sync import AuraSync
            self.sync = AuraSync(self.store.database, Path(credentials), self.store.graph_lock)
        task = asyncio.create_task(self.collect())
        promotion = asyncio.create_task(self.promote_intents())
        users = asyncio.create_task(self.refresh_users())
        try:
            yield
        finally:
            self.stop.set()
            await task
            await promotion
            await users
            self.recall.close()
            self.sources.close()
            owner.close()

    # -- topology snapshot --------------------------------------------------
    def topology(self, os_user="local"):
        inventory = registry(self.spool)
        container_status = self.container_routes.statuses()
        inventory['agents'].extend(container_status)
        self._annotate_routes(inventory['routes'], container_status)
        enterprise = next((s for s in self.sources.public() if s['kind'] == 'aura' and s['id'] == 'enterprise-relate-memory'), None)
        replication = dict(self.sync.status) if self.sync else {"state": self._replication_state(inventory['agents'], enterprise)}
        snapshot = self.store.snapshot()
        errors = self.capture_errors(inventory['agents'], snapshot)
        self.diagnostics.update(errors)
        stats = self._capture_stats()
        cowork_stats = self._cowork_stats()
        query_recall_stats = self._query_recall_stats()
        self._annotate_coverage(inventory['routes'], stats)
        result = {**snapshot, 'errors': errors, 'error_history': self.diagnostics.snapshot(), **inventory, 'enterprise': enterprise,
                'recalls':self.recall_receipts(),'stats':stats,'intent_stats':self.recall.intent_stats,'cowork_stats':cowork_stats,'query_recall_stats':query_recall_stats,'query_reuse_stats':self.query_reuse_metrics.statistics,
                "replication": replication}
        return self.os_user_topology.view(result, os_user)

    def _annotate_routes(self, routes, container_status):
        # The console index spans local agent routes; enrich each with its
        # container's durable storage, offset and replication state.
        for route in routes:
            if route.get('writer') == 'console':
                if route.get('agent'):
                    route['storage_id'] = 'console:'+str(agent_database(self.container_routes.directory, route['agent']))
                status = next((a for a in container_status if a['agent'] == route.get('agent')), {})
                route['database_state'] = status.get('state', 'pending')
                route['persisted_offset'] = status.get('offsets', {}).get(route['connection']+'.jsonl', 0)
                route['commits'] = [c for c in status.get('commits', []) if c.get('connection') == route['connection']]
                route['replication'] = status.get('replication', {'state': 'disabled'})

    @staticmethod
    def _replication_state(agents, enterprise):
        statuses = [a['replication']['state'] for a in agents if a.get('replication')]
        return ('retrying' if 'retrying' in statuses else 'pushing' if 'pushing' in statuses else 'pending' if 'pending' in statuses
                else 'synced' if statuses and all(s == 'synced' for s in statuses) else 'waiting' if enterprise and not statuses else 'disabled')

    @staticmethod
    def _annotate_coverage(routes, stats):
        # Count durable requests per connection, not just the live event window.
        coverage = {r['connection']:r['captured_requests'] for r in (stats or {}).get('coverage',[])}
        for route in routes:
            route['captured_requests'] = coverage.get(route['connection'])

    def _capture_stats(self):
        try:
            return self.store.statistics()
        except Exception as exc:
            self.diagnostics.report('Capture totals','Stored totals unavailable ('+type(exc).__name__+').')
            return None

    def _cowork_stats(self):
        try:
            return self.cowork_metrics.statistics()
        except Exception as exc:
            self.diagnostics.report('Cowork recall hits','Stored totals unavailable ('+type(exc).__name__+').')
            return {'state':'unavailable','groups':[]}

    def _query_recall_stats(self):
        try:
            return self.query_recall_metrics.statistics()
        except Exception as exc:
            self.diagnostics.report('Cypher queries recalled','Stored totals unavailable ('+type(exc).__name__+').')
            return {'state':'unavailable','groups':[]}

    # -- usage evidence -----------------------------------------------------
    def usage(self):
        """Gather Aura usage evidence, or a disabled marker when unconfigured.

        Real query failures propagate to the route, which maps them to 503.
        """
        from .usage_queries import QUERIES, NOTES
        source=next((s for s in self.sources.public() if s['id']=='enterprise-relate-memory' and s['kind']=='aura'),None)
        if not source:
            return {'state':'disabled','notes':NOTES,'rows':{}}
        evidence={key:self.sources.query(source['id'],query,{}) for key,query in QUERIES.items()}
        return {'state':'ready','origin':'aura','time_window':'all_recorded','notes':NOTES,
                'rows':{key:value['rows'] for key,value in evidence.items()},
                'truncated':{key:value.get('truncated',False) for key,value in evidence.items()}}


def authorize(request):
    """Return a rejection response when the request is unauthorized, else None."""
    token = os.environ.get("RELATE_CONSOLE_TOKEN")
    if token:
        import base64
        expected = "Basic " + base64.b64encode(("relate:" + token).encode()).decode()
        if not secrets.compare_digest(request.headers.get("authorization", ""), expected):
            return JSONResponse({"detail": "Authentication required"}, 401, {"WWW-Authenticate": 'Basic realm="Relate console"'})
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Cross-origin requests are disabled"}, 403)
    return None


def create_app(data=None, spool=None, config=None, frontend=None):
    data = Path(data or os.environ.get("RELATE_CONSOLE_DATA", "/data"))
    spool = Path(spool or os.environ.get("RELATE_TAP_SPOOL", "/spool"))
    frontend = Path(frontend or os.environ.get("RELATE_CONSOLE_FRONTEND", str(Path(__file__).resolve().parent.parent / "frontend/dist")))
    config = config or os.environ.get("RELATE_CONSOLE_SOURCES")
    console = Console(data, spool, frontend, config)

    @asynccontextmanager
    async def lifespan(app):
        async with console.lifespan():
            yield

    app = FastAPI(title="Relate capture console", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get(
        "RELATE_CONSOLE_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver").split(","))
    app.state.store = console.store
    app.state.os_user_topology = console.os_user_topology

    @app.middleware("http")
    async def access(request, call_next):
        rejection = authorize(request)
        if rejection is not None:
            return rejection
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    register(app, console)
    return app


def main():
    import uvicorn
    uvicorn.run(create_app(), host=os.environ.get("RELATE_CONSOLE_HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8080")), workers=1)
