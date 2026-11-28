"""Forward redacted host capture to the Docker spool; never open a host database."""
import base64
import json
import os
from pathlib import Path
import queue
import tempfile
import threading
import uuid
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from database_lock import FileLock
from .bootstrap import agent_database, atomic_json, canonical_agent, settings, tap_home
from .privacy import sanitize

_CLOSED = object()


class RemoteCapture:
    """Deliver capture off the live MCP path; spill to a private file on any blip.

    Each connection owns its own spool files so concurrent taps never rewrite or
    delete one another's buffered events. A per-connection lock (held for the
    process lifetime) lets a later tap adopt the files of one that died, so nothing
    is stranded. Delivery happens off the queue and outside every lock.
    """

    def __init__(self):
        config = settings()
        self.base = (os.environ.get('RELATE_TAP_CONSOLE_URL') or config.get('console_url') or 'http://127.0.0.1:8080').rstrip('/')
        parsed = urlparse(self.base)
        if parsed.scheme not in ('http','https') or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError('Invalid capture console URL')
        self.token = os.environ.get('RELATE_CONSOLE_TOKEN') or config.get('console_token')
        self.directory = tap_home()/'forward-spool'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.cid = uuid.uuid4().hex
        self.pending, self.inflight, self.lockpath = self._paths(self.cid)
        self.spool_lock = threading.Lock()
        self._inflight = None
        # Hold the ownership lock for our lifetime so peers can tell us from a
        # crashed tap whose spool files are safe to adopt.
        self._ownership = None
        try:
            ownership = FileLock(self.lockpath)
            ownership.__enter__()
            self._ownership = ownership
        except OSError:
            pass
        self.queue = queue.Queue(maxsize=10000)
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def _paths(self, cid):
        base = str(self.directory/cid)
        return Path(base+'.pending.jsonl'), Path(base+'.inflight.jsonl'), Path(base+'.lock')

    def post(self, kind, value):
        payload = {kind: sanitize(value)}
        try:
            self.queue.put_nowait(payload)
        except queue.Full:
            self._spool([payload])

    def close(self, timeout=5):
        # Give queued events a bounded chance to deliver, then persist whatever the
        # worker still holds — queued, in-flight, or mid-delivery — so the final
        # turn is never silently lost when the wrapper exits.
        try:
            self.queue.put_nowait(_CLOSED)
        except queue.Full:
            pass
        self.worker.join(timeout)
        leftover = self._drain()
        inflight = self._inflight
        if inflight is not None and inflight is not _CLOSED:
            leftover.append(inflight)
        self._spool(leftover)
        if self._ownership is not None:
            try:
                self._ownership.__exit__(None, None, None)
            except Exception:
                pass
            self._ownership = None

    def _drain(self):
        pending = []
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            if item is not _CLOSED:
                pending.append(item)
            self.queue.task_done()
        return pending

    def _run(self):
        while True:
            payload = self.queue.get()
            self._inflight = payload
            try:
                if payload is _CLOSED:
                    return
                self._flush_spool()
                self._deliver(payload)
            except Exception:
                self._spool([payload])
            finally:
                self._inflight = None
                self.queue.task_done()

    def _deliver(self, payload):
        headers = {'Content-Type':'application/json'}
        if self.token:
            headers['Authorization'] = 'Basic '+base64.b64encode(('relate:'+self.token).encode()).decode()
        request = Request(self.base+'/api/capture',data=json.dumps(payload).encode(),headers=headers)
        with urlopen(request,timeout=3) as response:
            receipt = json.load(response)
        if receipt.get('state') != 'spooled':
            raise OSError('Capture was not accepted by Docker')

    def _spool(self, payloads):
        if payloads:
            with self.spool_lock:
                self._append(self.pending, payloads)

    def _flush_spool(self):
        # Claim everything into our private in-flight file under the lock, then
        # deliver outside it (never stall peers or shutdown on the network). The
        # claimed batch stays on disk until acked, so a crash mid-delivery loses
        # nothing — a later tap adopts the file and retries (duplicates, not loss).
        batch = self._claim()
        if not batch:
            return
        remaining = []
        for index, payload in enumerate(batch):
            try:
                self._deliver(payload)
            except Exception:
                remaining = batch[index:]
                break
        with self.spool_lock:
            self._rewrite(self.inflight, remaining)

    def _claim(self):
        with self.spool_lock:
            self._absorb_orphans()
            payloads = self._read(self.inflight) + self._read(self.pending)
            self._rewrite(self.inflight, payloads)
            try:
                self.pending.unlink()
            except OSError:
                pass
            return payloads

    def _absorb_orphans(self):
        # Merge the spool files of crashed taps into our own before delivering them.
        seen = set()
        candidates = list(self.directory.glob('*.pending.jsonl')) + list(self.directory.glob('*.inflight.jsonl'))
        for path in candidates:
            cid = path.name.split('.', 1)[0]
            if cid == self.cid or cid in seen:
                continue
            pending, inflight, lockpath = self._paths(cid)
            try:
                with FileLock(lockpath, blocking=False):
                    self._append(self.pending, self._read(pending) + self._read(inflight))
                    for stale in (pending, inflight):
                        try:
                            stale.unlink()
                        except OSError:
                            pass
                seen.add(cid)
            except (BlockingIOError, OSError):
                continue
            try:
                lockpath.unlink()
            except OSError:
                pass

    def _read(self, path):
        try:
            text = path.read_text(encoding='utf-8')
        except OSError:
            return []
        payloads = []
        for line in text.splitlines():
            if line.strip():
                try:
                    payloads.append(json.loads(line))
                except ValueError:
                    pass
        return payloads

    def _append(self, path, payloads):
        if not payloads:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_APPEND, 0o600)
            try:
                for payload in payloads:
                    view = memoryview((json.dumps(payload, ensure_ascii=False)+'\n').encode())
                    while view:
                        view = view[os.write(fd, view):]
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass

    def _rewrite(self, path, payloads):
        # Replace the spool atomically, keeping 0600 throughout so redacted-but-still
        # sensitive content never becomes world-readable on a retry.
        if not payloads:
            try:
                path.unlink()
            except OSError:
                pass
            return
        try:
            fd, temporary = tempfile.mkstemp(dir=self.directory, prefix='.rewrite-')
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    for payload in payloads:
                        output.write(json.dumps(payload, ensure_ascii=False)+'\n')
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        except OSError:
            pass


def identifier(value):
    if not isinstance(value,str) or str(uuid.UUID(value)) != value:
        raise ValueError('Invalid capture identifier')
    return value


def ingest(spool, agents, payload):
    """Validate and append capture copies. Acknowledgement proves spool persistence only."""
    if not isinstance(payload,dict) or len(payload)!=1:
        raise ValueError('Expected one capture route or event')
    kind = next(iter(payload))
    if kind not in ('route','event') or not isinstance(payload[kind],dict):
        raise ValueError('Invalid capture payload')
    original = payload[kind]
    value = sanitize(original)
    connection = identifier(value.get('connection'))
    spool = Path(spool)
    if kind=='route':
        agent = canonical_agent(value.get('agent'))
        if agent:
            value['database_path'] = str(agent_database(agents,agent))
            value['database'] = agent+'.rl'
        value['writer'] = 'console'
        value['transport'] = 'host_forwarded'
        atomic_json(spool/(connection+'.route.json'),value)
    else:
        identifier(value.get('id'))
        if value.get('kind') not in ('connected','disconnected','request','response'):
            raise ValueError('Invalid capture event kind')
        for field in ('timestamp','server','host','username'):
            if not isinstance(value.get(field),str) or not value[field]:
                raise ValueError('Missing capture event attribution')
        value['redacted'] = bool(value.get('redacted') or value != original)
        data = (json.dumps(value,ensure_ascii=False)+'\n').encode()
        if len(data) > 16*1024*1024:
            raise ValueError('Capture event exceeds 16 MiB')
        spool.mkdir(parents=True,exist_ok=True)
        with FileLock(spool/(connection+'.ingest.lock')):
            fd = os.open(spool/(connection+'.jsonl'),os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
            try:
                pending = memoryview(data)
                while pending:
                    pending = pending[os.write(fd,pending):]
                os.fsync(fd)
            finally:
                os.close(fd)
    return {'state':'spooled','connection':connection}
