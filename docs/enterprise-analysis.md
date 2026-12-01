# Enterprise agent usage analysis

The console's **Project and repository sessions**, **Observed tool usage**,
**Reported tool usage**, **Capture coverage**, and **Reported query reuse**
playground queries provide separate views of the stored evidence. The same
read-only summaries are available at `/api/usage`. They cover all recorded time;
response truncation is disclosed per section. Add an explicit timestamp filter
when answering a time-bounded question.

## Interpret the schema

- `CaptureUser.name` is the Host OS User. Hostname is connection metadata.
- Use `ContextProject` for projects/repositories and `ContextSession` for sessions.
  `Code` and `Chat` classify both; a hashed session ID is not a project name.
- A session's project/repository is available through
  `(:ContextProject)-[:HAS_SESSION]->(:ContextSession)`.
- Generated project keys remain stable. Their readable name is `display_name`;
  the default is `relate general chat`.
- Legacy and canonical project names may reference the same session. Count
  distinct session/turn IDs, rather than adding totals across those aliases.

## Keep evidence streams separate

`CaptureEvent` requests are observed MCP submissions. `ContextMessage` tool
calls are agent-reported activity. Both retain raw names. `canonical_tool` and
`mcp_source_id` provide analytics grouping; catalog `ContextTool` nodes also carry
`canonical_name` and `evidence_type`. Source attribution for reported calls is on
the message, since one short-name catalog entry can span multiple MCP sources.

Separate memory-service calls from domain MCP calls when describing business
activity. Never add observed and reported counts as a total execution count: the same
activity can occur in both streams. A captured submission is not proof that a
query completed successfully or that its result was used.

A registration-only connection has no captured requests. It may be an idle or
installation-test connection; it does not establish inactivity or a recording
failure. An unclosed history may reflect an active connection or abrupt exit.
Aura topology is recorded history, not a remote heartbeat service.

## Record subsequent query reuse

When a stored query informs a later call, the agent may add `reused_query_id` and
`reuse_kind` (`exact` or `adapted`) to that call in `record_turn.tool_calls`.
Validation requires an existing query from an earlier turn in the same project
and MCP source. Exact reuse retains the Cypher text; bound parameters may differ.

For a source query held by another agent, validation retrieves its scoped metadata
from Aura and stores a reference with the original query ID. This does not create
a synthetic source session or count as a new execution.

The resulting `REPORTED_REUSE_OF` relationship is explicitly
`client_reported_unverified`. It is not proof of independently observed execution,
causal influence, or better outcomes. No links are inferred from matching text,
retrieval counts, or same-turn intent/query associations.

## Verify capture on every installation

Through each actual Claude Desktop, Claude Code, and Codex MCP connection, make
an authorized `record_turn` call and verify its request appears in that user's
agent database and then Aura. Initialization or connect/disconnect events alone
do not validate request capture. Ordinary terminal/editor activity is outside
the memory MCP's transport coverage; saving conversational work requires the
installed skill/global capture instructions to be active.

## Recall budgets

Shared recall accepts `max_chars` from 2,000 through 64,000 (default 12,000).
Smaller values are invalid. The forwarder validates these budgets locally so a
caller sees the parameter error instead of an unexplained HTTP 400.

## Upgrade existing evidence

After deploying the updated runtime, add analytics metadata and update generated
`relate general chat` display labels with:

```sh
docker compose exec -T console python3 -m relate_tap.usage_backfill --all-local --aura --apply
```

The backfill takes database/replication locks and creates private backups before
writing. It preserves raw tool names, project/session/query IDs, recorded text,
and evidence relationships. It does not invent historical reuse links or repair
uncaptured remote activity. Omit `--apply` for an inventory without data changes.
