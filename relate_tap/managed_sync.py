"""Ask the volume-owning console to replicate; MCP processes never start extra push workers."""
import os
from pathlib import Path
import time

from .bootstrap import atomic_json, aura_configured, canonical_agent


class ManagedSync:
    def __init__(self, agent):
        self.agent = canonical_agent(agent)

    def flush(self):
        if not aura_configured():
            return {'queued': False, 'state': 'disabled'}
        spool = Path(os.environ.get('RELATE_TAP_SPOOL', '/spool'))
        atomic_json(spool/(self.agent+'.flush.json'), {'requested_at':time.time()})
        return {'queued':True, 'state':'pending'}
