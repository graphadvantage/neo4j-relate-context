"""Count explicit source-query-ID reuse receipts, separately for exact/adapted."""
import os

COUNTS = """MATCH(s:ContextSession)-[:HAS_TURN]->(:ContextTurn)
  -[:HAS_MESSAGE]->(message:ContextMessage)-[:EXECUTES_QUERY]->(execution:ContextQuery)
  -[claim]->(original:ContextQuery)
WHERE type(claim)='REPORTED_REUSE_OF' AND claim.kind IN ['exact','adapted']
  AND claim.project IS NOT NULL AND original.id IS NOT NULL
RETURN s.username AS username,s.source AS agent,claim.project AS project,
       count(DISTINCT CASE WHEN claim.kind='exact' THEN execution.id END) AS queries,
       count(DISTINCT CASE WHEN claim.kind='adapted' THEN execution.id END) AS adapted
ORDER BY username,agent,project"""


class QueryReuseMetrics:
    def __init__(self, run):
        self.run = run
        self.statistics = {'state': 'pending', 'groups': []}

    def refresh(self):
        if not all(os.environ.get('AURA_' + key) for key in ('URI', 'USERNAME', 'PASSWORD')):
            self.statistics = {'state': 'disabled', 'groups': []}
        else:
            try:
                self.statistics = {'state': 'ready', 'groups': self.run(COUNTS)}
            except Exception as exc:
                self.statistics = {'state': 'unavailable', 'groups': [], 'error': type(exc).__name__}
        return self.statistics
