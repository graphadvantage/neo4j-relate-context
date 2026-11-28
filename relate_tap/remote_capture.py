"""Forward redacted host capture to the Docker spool; never open a host database."""
import base64
import json
import os
from pathlib import Path
import uuid
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from database_lock import FileLock
from .bootstrap import agent_database, atomic_json, canonical_agent, settings
from .privacy import sanitize


class RemoteCapture:
    def __init__(self):
        config = settings()
        self.base = (os.environ.get('RELATE_TAP_CONSOLE_URL') or config.get('console_url') or 'http://127.0.0.1:8080').rstrip('/')
        parsed = urlparse(self.base)
        if parsed.scheme not in ('http','https') or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError('Invalid capture console URL')
        self.token = os.environ.get('RELATE_CONSOLE_TOKEN') or config.get('console_token')

    def post(self, kind, value):
        headers = {'Content-Type':'application/json'}
        if self.token:
            headers['Authorization'] = 'Basic '+base64.b64encode(('relate:'+self.token).encode()).decode()
        request = Request(self.base+'/api/capture',data=json.dumps({kind:sanitize(value)}).encode(),headers=headers)
        with urlopen(request,timeout=2) as response:
            receipt = json.load(response)
        if receipt.get('state') != 'spooled':
            raise OSError('Capture was not accepted by Docker')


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
