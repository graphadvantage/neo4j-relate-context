"""HTTP endpoints for the capture console, grouped by concern.

Each ``_*_routes`` helper registers one cohesive group of endpoints against a
shared :class:`~relate_tap.server.Console`. ``register`` wires them all in the
same order ``create_app`` used to, so route matching is unchanged.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .recall_chyron import recalled_queries, recalled_code


class ErrorBody(BaseModel):
    source: str = Field(min_length=1, max_length=120)
    error: str = Field(min_length=1, max_length=4000)


class QueryBody(BaseModel):
    source: str
    query: str = Field(min_length=1, max_length=200000)
    parameters: dict = Field(default_factory=dict)


def register(app, console):
    """Register every console endpoint on ``app``, backed by ``console``."""
    _memory_routes(app, console)
    _capture_routes(app, console)
    _system_routes(app, console)
    _topology_routes(app, console)
    _frontend_routes(app, console)


def _memory_routes(app, c):
    @app.get('/api/memory/status')
    def memory_status():
        return c.recall.status if c.recall.enabled() else {'state':'disabled'}

    @app.post('/api/memory/{operation}')
    async def memory_request(operation: str, body: dict):
        client=body.pop('_client',None)
        activity=None
        tools={'recall':'recall_context','query':'get_query','evidence':'get_evidence','session':'get_session'}
        if operation in tools and isinstance(client,dict) and all(
            isinstance(client.get(k),str) and 0<len(client[k])<=200 for k in ('agent','host')):
            activity={'id':str(uuid.uuid4()),'agent':client['agent'],'host':client['host'],
                'username':client.get('username') if isinstance(client.get('username'),str) else None,
                'project':body.get('project'),'tool':tools[operation],
                'context_kind':body.get('context_kind','Chat'),
                'started_at':datetime.now(timezone.utc).isoformat(),'state':'running'}
            with c.recall_activity_lock:
                c.recall_activity.append(activity)
        state='error'
        try:
            result=await asyncio.to_thread(c.recall.request,operation,body)
            state=result.get('state','ready')
            if activity:
                with c.recall_activity_lock:
                    kind = result.get('scope', {}).get('context_kind', body.get('context_kind', 'Chat'))
                    activity.update(context_kind=kind, result_receipt_id=result.get('receipt_id'))
                    if kind == 'Code':
                        activity.update(recalled_code=recalled_code(result, c.chyron_preview_chars))
                    elif operation in ('recall', 'query'):
                        activity.update(recalled_queries=recalled_queries(result))
            try:
                await asyncio.to_thread(c.cowork_metrics.record,operation,body,result,client)
            except Exception as exc:
                c.diagnostics.report('Cowork recall hits','Could not persist hit ('+type(exc).__name__+').')
            try:
                await asyncio.to_thread(c.query_recall_metrics.record,operation,body,result,client)
            except Exception as exc:
                c.diagnostics.report('Cypher queries recalled','Could not persist count ('+type(exc).__name__+').')
            return result
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from None
        except Exception as exc:
            c.diagnostics.report('Intent recall','Recall failed ('+type(exc).__name__+').')
            raise HTTPException(503,'Shared recall unavailable ('+type(exc).__name__+')') from None
        finally:
            if activity:
                with c.recall_activity_lock:
                    activity.update(state=state,finished_at=datetime.now(timezone.utc).isoformat())


def _capture_routes(app, c):
    @app.post('/api/capture')
    async def capture_ingest(body: dict):
        from .remote_capture import ingest
        try:
            return await asyncio.to_thread(ingest, c.spool, c.container_routes.directory, body)
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/query")
    async def query(body: QueryBody):
        try:
            return await asyncio.to_thread(c.sources.query, body.source, body.query, body.parameters)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except Exception as exc:
            raise HTTPException(503, f"Source unavailable ({type(exc).__name__})") from None


def _system_routes(app, c):
    @app.get("/api/sources")
    def list_sources():
        return c.sources.public()

    @app.get('/api/usage')
    def usage():
        try:
            return c.usage()
        except Exception as exc:
            raise HTTPException(503,'Usage evidence unavailable ('+type(exc).__name__+')') from None

    @app.get("/api/health")
    def health():
        snapshot = c.store.snapshot()
        errors = snapshot['errors'] + c.container_routes.errors
        return JSONResponse({"state": "backlog" if errors else "ready"}, status_code=503 if errors else 200)

    @app.get('/api/errors')
    def error_history():
        return c.diagnostics.snapshot()

    @app.post('/api/errors/clear')
    def clear_errors():
        return c.diagnostics.clear()

    @app.get('/api/errors/log')
    def error_log():
        if not c.diagnostics.log.exists():
            return JSONResponse([])
        return FileResponse(c.diagnostics.log, media_type='application/x-ndjson', filename='relate-console-errors.jsonl')

    @app.post('/api/errors')
    def report_error(body: ErrorBody):
        return c.diagnostics.report(body.source, body.error)


def _topology_routes(app, c):
    @app.get("/api/topology")
    def topology(os_user: str = "local"):
        return c.topology(os_user)

    @app.get("/api/events")
    async def events(request: Request, os_user: str = "local"):
        async def stream():
            previous = None
            while not await request.is_disconnected():
                snapshot = c.topology(os_user)
                # Full bounded snapshots make reconnects safe without per-browser cursors.
                current = json.dumps([snapshot["revision"], snapshot["errors"], snapshot["replication"],
                                      snapshot['routes'], snapshot['agents'], snapshot['enterprise'], snapshot['error_history'], snapshot['recalls'],snapshot['stats'],snapshot['intent_stats'],snapshot['cowork_stats'],snapshot['query_recall_stats'],snapshot['query_reuse_stats'], snapshot['os_users'],snapshot['os_user_status'],snapshot['os_user_revision'],snapshot['local_os_user_id']])
                if current != previous:
                    yield "data: " + json.dumps(snapshot) + "\n\n"
                    previous = current
                else:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(1)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _frontend_routes(app, c):
    if (c.frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=c.frontend / "assets"), name="assets")

    @app.get("/")
    def index():
        if not (c.frontend / "index.html").is_file():
            raise HTTPException(503, "Build the frontend first: cd frontend && npm ci && npm run build")
        return FileResponse(c.frontend / "index.html")
