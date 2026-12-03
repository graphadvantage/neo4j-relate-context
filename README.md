# neo4j-relate-context

A federated capture and recall architecture for enterprise agent memory, built
with [Relate](https://relatedb.ai) and [Neo4j Aura](https://neo4j.com/cloud/platform/aura-graph-database/).

Claude Desktop, Claude Code, and Codex retain separate capture graphs and
contribute to a shared enterprise graph. Agents can recall prior work across
sessions and agents, with links back to the conversations, tool calls, and
queries that support it.

This is a working design experiment. The default deployment runs the memory
runtime and databases in Docker, with local taps around existing MCP servers.


## Code Cowork data flow

Codex and Claude Code capture repository work into separate Docker-hosted
Relate databases, `codex.rl` and `claude-code.rl`. Background replication brings
both into the shared Aura graph. Either agent can recall repository turns,
decisions, and sessions using full-text relevance and recency, without embeddings.

Repository identity is canonical across remotes: SSH and HTTPS origins for the
same repository share a key, and worktrees retain that identity. The host
launcher forwards repository metadata into Docker. Git anchors supplied by an
agent retain their reported provenance; live Git remains authoritative.

<img src="assets/codex-and-claude-code-cowork-recall.png" alt="Codex and Claude Code contributing separate capture graphs to shared enterprise recall" width="800">

## Chat data flow

The host tap forwards redacted domain MCP traffic to Docker for storage in
`claude-desktop.rl`; `record_turn` adds conversation context. The console
replicates this evidence to Aura and promotes saved question/query evidence into
searchable intents scoped to the project and domain MCP source.

Recall uses the current question, project, and actual domain
`mcp_source_id`. When a response marks a query `retrieval_required: true`, fetch
it with `get_query` before reuse. Check saved queries against the current schema
and task. Chat query recall returns the top 1–3 matching questions in descending
search rank to both the agent and recall chyron. Set `RELATE_RECALL_TOP_K=3`
in `.env` (valid values: 1–3) and `RELATE_RECALL_QUERY_LIMIT=1` (maximum complete
queries per question, positive integer), then recreate the console
with `docker compose up -d --no-deps console`. Requested limits can reduce this
setting but cannot exceed it. Associated queries have no separate semantic score;
recall selects complete queries by most recent execution within each question.
Across these top matches, identical Cypher and parameters appear only once,
under the highest-ranked question, even when the question wording differs.
Intent promotion currently processes Claude Desktop query evidence.

<img src="assets/context-harvest-and-recall.png" alt="Claude Desktop capturing domain MCP calls and recalling saved query evidence through Aura" width="800">

### Capture paths

Each agent writes to its matching database on a dedicated Docker volume.
`capture.rl` stores console capture history and metrics; a separate spool volume
holds transport events. One console-managed replication worker per agent
pushes consistent snapshots to Aura.

Two capture paths contribute different evidence: the tap observes wrapped MCP
traffic, while agents call `record_turn` to save conversations, decisions, and
reported coding evidence. MCP registration alone does not capture every chat
turn or every local coding action.

Capture and replication are asynchronous. A successful `record_turn` confirms
local storage; `flush_memory` queues replication.

### Recall paths

Recall distinguishes Aura results, pending local evidence, and degraded retrieval. Neither queued work nor
an animated topology path proves delivery to Aura.

| | Code | Chat |
| --- | --- | --- |
| Scope | Canonical Git repository, across agents | Project and domain MCP source |
| Retrieves | Recorded turns, decisions, memories, and sessions | Saved question intents, Cypher, parameters, and evidence |
| Search | Full-text relevance and recency, with a disclosed lexical fallback | Vector and full-text intent search |
| Embeddings | Not required | OpenAI key required for intent embeddings |


### Cross-agent coding recall

Omit `project` to use the Git-origin default advertised by the memory
server. Omit `source_agent` to recall work from all agents:

```json
{"context_kind": "Code", "query": "design decisions"}
```

Pass this to `recall_context`. Expand a returned turn with `get_evidence`, or a
session with `get_session`, using `context_kind: "Code"`.

## Architecture

The host runs the agents, domain MCP servers, and their stdio taps. Docker owns
the persisted spool, memory MCP processes, per-agent Relate databases, shared
recall API, and live console. Aura holds replicated enterprise memory.

Capture ownership is keyed by OS username: `CaptureUser` → `CaptureConnection`
→ `CaptureEvent`. The console calls this **Host OS User**. Reported hostnames
remain connection metadata; changes to them do not create a new user identity.

```mermaid
flowchart TB
    subgraph Machine["Agent machine"]
        User["Host OS User<br/>CaptureUser · OS username"]
        Agents["Claude Desktop / Claude Code / Codex"]
        Tap["Stdio tap"]
        Domain["Existing domain MCP server"]
        Launcher["Memory stdio launcher<br/>Forwards OS username"]
        User -->|OS account| Agents
        Agents <-->|MCP| Tap
        Tap <-->|MCP| Domain
        Agents <-->|MCP| Launcher
    end

    subgraph Docker["Local Docker runtime"]
        Ingest["Capture API"]
        Spool["Redacted capture spool"]
        Writer["Spool writer"]
        Memory["Tapped memory MCP"]
        Recall["Shared recall API"]
        UI["Topology and Cypher playground"]

        subgraph Storage["Persistent Relate graphs"]
            direction LR
            CodexDB[("codex.rl<br/>(local memory)")]
            ClaudeDB[("claude-code.rl<br/>(local memory)")]
            DesktopDB[("claude-desktop.rl<br/>(local memory)")]
            History[("capture.rl<br/>(console history and metrics)")]
            CodexDB ~~~ ClaudeDB ~~~ DesktopDB ~~~ History
        end

        Ingest --> Spool --> Writer
        Memory -->|Transport capture| Spool
        Writer -->|Persist transport in agent graph and console index| Storage
        Memory -->|record_turn / save_context in agent graph| Storage
        Memory <-->|Recall and evidence| Recall
        UI -->|Read topology, metrics, and local graphs| Storage
    end

    Tap -->|Redacted copies over HTTP| Ingest
    Launcher <-->|docker compose exec -T| Memory
    Storage -->|Agent graphs only: background snapshot pushes| Aura[("Shared Neo4j Aura Graph<br/>(enterprise memory)")]
    Aura -->|Scoped evidence| Recall
```

## Installation

For an agent-assisted macOS installation, give Claude Code or Codex the
[complete installer prompt](docs/agent-install-prompt.md).

The tap and `neo4j-mcp` are installed locally. Docker hosts Relate, the memory
service, console, and `.rl` databases, with one volume per database.

### 1. Install prerequisites

Install [Git](https://git-scm.com/downloads),
[uv](https://docs.astral.sh/uv/getting-started/installation/), and your chosen
agents: [Claude Desktop](https://claude.com/download),
[Claude Code](https://code.claude.com/docs/en/quickstart), and/or
[Codex](https://developers.openai.com/codex/quickstart/). Sign in to the agents.

We assume **neo4j-mcp v2** is installed locally. If you do not have it,
[install it here](https://github.com/neo4j/mcp/releases), choosing the archive
for your OS and CPU.

Existing Neo4j MCP installations and domain settings are left untouched.

```sh
uv --version
neo4j-mcp --version
git clone https://github.com/graphadvantage/neo4j-relate-context.git
cd neo4j-relate-context
```

Use your existing checkout if already cloned. An npm-based Claude Code install
also needs a supported host Node version; check the Claude Code installer's
requirements. Its native installer does not require host Node. No host Relate
install is needed.

### 2. Create the Aura database and update .env

1. Sign in to the [Aura console](https://console.neo4j.io/) and select or create
   your organization and project.
2. As an organization administrator, open the organization menu →
   [**Settings**](https://neo4j.com/docs/aura/visual-tour/#_organization_settings)
   and set **Default Cypher Version** to **Cypher 25** before creating the instance.
3. [Create an AuraDB instance](https://neo4j.com/docs/aura/getting-started/create-instance/)
   on **Professional or higher**, with **at least 4 GB memory**. Under additional
   settings, enable **Vector-optimized configuration**.
4. Download and retain the credentials, wait for the instance to be running, and
   copy its `neo4j+s://…databases.neo4j.io` URI. The default database is `neo4j`.
5. In Aura Query, verify the database default:

```cypher
SHOW DATABASE neo4j YIELD name, defaultLanguage
RETURN name, defaultLanguage;
```

For an existing database still using Cypher 5, an administrator can run
`ALTER DATABASE neo4j SET DEFAULT LANGUAGE CYPHER 25;`. See
[Cypher version selection](https://neo4j.com/docs/cypher-manual/current/queries/select-version/)
and [Aura vector optimization](https://neo4j.com/docs/aura/managing-instances/vector-optimization/).

Copy `.env.example` to `.env` if you do not already have it:

```sh
cp .env.example .env
chmod 600 .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `AURA_URI`, `AURA_USERNAME`, `AURA_PASSWORD`, and `AURA_DATABASE=neo4j` to
the shared memory instance. Set `OPENAI_API_KEY` for Chat intent embeddings;
Code recall does not require it. Keep `.env` private. It is excluded from Git
and the image build.

### 3. Install the tap locally

From this checkout, on macOS/Linux:

```sh
UV_TOOL_BIN_DIR="$HOME/.local/bin" uv tool install --python 3.12 --reinstall .
export PATH="$HOME/.local/bin:$PATH"
relate-tap --help
```

On Windows PowerShell:

```powershell
$env:UV_TOOL_BIN_DIR = "$HOME/.local/bin"
uv tool install --python 3.12 --reinstall .
$env:PATH = "$HOME/.local/bin;$env:PATH"
relate-tap --help
```

uv supplies Python if necessary. Persist the PATH export in your shell profile:
`~/.bash_profile` for macOS Bash, `~/.bashrc` for Linux Bash, or `~/.zshrc` for
Zsh. On Windows add `%USERPROFILE%\.local\bin` to your user PATH.

The Desktop template below uses `/usr/local/bin/relate-tap`. If that path is not
already installed or linked, create the link once on macOS/Linux:

```sh
sudo mkdir -p /usr/local/bin
sudo ln -s "$HOME/.local/bin/relate-tap" /usr/local/bin/relate-tap
```

Keep any existing link; do not overwrite it. Verify that it resolves to the
current installation with `/usr/local/bin/relate-tap --help`. Windows
configurations should use the absolute installed `relate-tap.exe` path instead.

Set the local tap's destination in `~/.relate-tap/config.json` (merge these
fields if the file already exists):

```json
{
  "writer": "remote",
  "console_url": "http://127.0.0.1:8080"
}
```

This sends capture to Docker and keeps graph writes there. The host tap can
buffer undelivered events in `~/.relate-tap/forward-spool/`. If console authentication is
enabled, also supply the matching `console_token` in this private file. Match
`console_url` to your published port if you change `RELATE_CONSOLE_PORT`. The
agent setup commands in step 5 also configure this destination.

### 4. Install and launch Docker

Install and start [Docker Desktop](https://www.docker.com/products/docker-desktop/).
On Windows select Linux containers and the WSL 2 backend.

For an existing native installation, prepare snapshots before the first Docker
launch using the [migration instructions](docs/relate-tap.md#docker-package-default).
The importer preserves originals and never replaces an existing volume database.
Fresh installations need no seed files.

From this checkout:

```sh
docker --version
docker compose version
docker compose up --build -d
```

Subsequent starts use **`docker compose up -d`**. Open [the console](http://localhost:8080/).
Docker creates persistent volumes for the agent databases and `capture.rl`
automatically on first launch.
Startup runs **`relate upgrade --yes`** before opening databases,
and logs the installed version. Network access to Relate releases is required.

```sh
docker compose ps
docker compose exec console relate --version
docker compose exec console node --version
```

The Dockerfile supplies Node 24; the version check shows the bundled patch.
Configure the agent connections below once, then restart clients to test.

### 5. Enable Agents

Enable only the clients you use. The setup commands below register memory in
Docker, back up changed configuration, install missing coding skills, and add
coding capture instructions. They preserve existing skills and domain MCP
entries. Omit `--apply` to preview the planned changes. Keep this checkout at its
configured location: the memory launchers reference it.

#### Enabling Claude Desktop

First register the Docker memory connection:

```sh
bash scripts/setup-agents.sh --apply --agent claude-desktop
```

Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-agents.ps1 --apply --agent claude-desktop
```

This adds `relate-memory-mcp` and configures host capture forwarding. It leaves
existing domain MCP entries intact; wrap the sources you want to capture next.

Open **Settings → Developer → Edit Config** and edit
`claude_desktop_config.json`. Wrap only the MCP entries you want to enroll in
the tap, using this template; leave the other entries unchanged. Fully quit and
reopen Desktop after saving.

```json
{
  "mcpServers": {
    "my-neo4j-mcp-source": {
      "command": "/usr/local/bin/relate-tap",
      "args": [
        "--name",
        "my-neo4j-mcp-source",
        "--project",
        "my-project-name",
        "--",
        "neo4j-mcp"
      ],
      "env": {
        "NEO4J_MCP_URI": "neo4j+s://AURA_URI",
        "NEO4J_MCP_USERNAME": "neo4j",
        "NEO4J_MCP_PASSWORD": "AURA_PASSWORD",
        "NEO4J_MCP_DATABASE": "neo4j",
        "NEO4J_MCP_READ_ONLY": "true",
        "NEO4J_MCP_TELEMETRY": "false",
        "NEO4J_MCP_LOG_LEVEL": "info",
        "NEO4J_MCP_LOG_FORMAT": "text",
        "NEO4J_MCP_SCHEMA_SAMPLE_SIZE": "200"
      }
    }
  }
}
```

Use the same chosen name for the Desktop entry and `--name`. Align
`--project` with the project supplied by the Chat memory skill; MCP does not
expose Desktop's active project name. Keep domain database credentials separate
from the Docker memory instance's `.env`. Preserve other entries, including the
`relate-memory-mcp` entry added by setup.

This example uses stock v2 `NEO4J_MCP_*` variables, including the required
explicit database. Existing v1-compatible launchers may translate `NEO4J_*`;
see the [v2 migration guide](https://neo4j.com/docs/mcp/current/migrate-v1-to-v2/).
Use an absolute `neo4j-mcp` path after `--` if it is absent from Desktop's PATH.

##### Claude Desktop memory skill

The Claude skill is in `skills/relate-chat-memory/SKILL.md`. Upload that file
or a ZIP containing its folder through Customize → Skills → Add skill →
Upload skill, and leave it enabled. It organizes coding context by repository,
other project context by Claude project name, and general context using POLE-O
entities.

In Claude's global Instructions for Claude, add this routing instruction once:

> When the relate-memory-mcp connector is available, use my enabled
> relate-chat-memory skill in every conversation to recall and record context
> automatically, following its project scoping, privacy, and retry rules. No
> separate request to save memory is needed; honor any request to pause or
> exclude capture.
>
> For each domain-data question, recall first. Reuse an applicable recalled
> query after checking the current schema, project, MCP source, and parameters.
> Adapt a recalled query when needed; generate a new query only when no recalled
> candidate can appropriately answer the question or recall is unavailable.
> Record whether the query was reused, adapted, or newly generated, the source
> query ID when applicable, and the reason for adaptation or generation.
> For reuse or adaptation, include `reused_query_id` and `reuse_kind` (`exact`
> or `adapted`) in the corresponding `record_turn.tool_calls` entry.

The skill guides model tool calls; it is not a guaranteed transcript hook.
Start a new chat after installation or a skill update to load the latest
instructions. For each substantive domain-data question, recall searches with
the current question and returns complete stored queries within its budget;
`retrieval_required: true` means fetch `get_query` before reuse. A successful
`record_turn` confirms local capture; `flush_memory` queues background
replication. Verify an exact record in Aura before claiming remote delivery.

Fully quit and reopen Claude Desktop after changing its MCP configuration.

##### Claude Desktop memory permissions

In **Settings → Plugins → relate-memory-mcp → Permissions**, configure the
memory tools as follows. Some Claude versions list connectors under
**Customize → Connectors** instead.

<img src="assets/claude-desktop-permissions.png" alt="Claude Desktop memory connector tool permissions set to Always allow" width="800">

| Tool | Permission | Purpose |
| --- | --- | --- |
| `record_turn` | **Always allow** | Automatic conversation capture. |
| `flush_memory` | **Always allow** | Request background replication to Aura. |
| `recall_context` | **Always allow** | Uninterrupted context recall. |
| `get_query` | **Always allow** | Retrieve complete saved Cypher and parameters. |
| `get_evidence` | **Always allow** | Retrieve original questions supporting an intent. |
| `get_session` | **Always allow** | Read captured session messages. |

The first two settings enable automatic capture and replication requests; the
remaining settings enable uninterrupted recall. `save_context` can remain
**Needs approval** for explicitly requested standalone notes. Set it to
**Always allow** too if those requested saves should run without approval.

If tool activity shows **“Didn't run”**, check these client permissions before
diagnosing the memory service. A call blocked by the client never reaches the
MCP server. Allow automatic writes only for the configured memory destination
you intend to use.

These are Claude application permissions, separate from the MCP launch entry
in `claude_desktop_config.json`, filesystem permissions, and Aura credentials.
No changes to those connection settings are needed for this approval issue.
After configuring permissions, test a new turn and inspect the actual
`record_turn` result to confirm that it saved successfully. A queued
`flush_memory` request still does not prove delivery to Aura.

See [Claude's connector permission behavior](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork).


#### Enabling Claude Code

From this checkout, register memory and install missing skills/instructions:

```sh
bash scripts/setup-agents.sh --apply --agent claude-code
```

On Windows:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-agents.ps1 --apply --agent claude-code
```

Restart Claude Code in your repository. Check `/mcp` for `relate-memory-mcp`
and `/skills` for `relate-tap-memory`. Registration is at user scope, so it
works across repositories.

Setup adds a managed capture instruction block to `~/.claude/CLAUDE.md`.
Verify that its instructions cover the following workflow:

> When relate-memory-mcp is connected, use the relate-tap-memory skill to recall
> repository context at session start and call record_turn after each completed
> exchange. Keep one session ID per chat and stable turn IDs for retries. Use the
> discovered Git-origin project default, report capture failures, and honor any
> request to pause or exclude capture. Keep live Git authoritative and save
> standalone project notes only when requested.

The setup command installs `relate-tap-memory` if it is missing and preserves
an existing installation. The skill supplies the capture workflow.
MCP registration alone does not record every chat turn or local coding tool
call; the tap records calls passing through it, and `record_turn` supplies
conversation context and observed coding evidence.

Restart an existing Claude Code session after changing MCP configuration or user
instructions. Run `/mcp` and confirm `relate-memory-mcp` is connected. If a route
is missing or attributed to another repository, check for a project/local entry
with the same server name overriding the user registration, or a fixed
`--project` argument. Capture failures should be reported; a queued flush is
not confirmation of delivery to Aura.

The `/mcp` view should show `relate-memory-mcp` under **User MCPs**, connected
with seven tools. User scope makes the connection available across repositories.

<img src="assets/claude-code-mcp-validation.png" alt="Claude Code MCP view showing the user-scoped relate-memory-mcp connection with seven tools" width="800">

Open `/skills` and confirm `relate-tap-memory` is listed as a user skill and
enabled. The screenshot also shows `relate` and `relate-context`; those are
separate skills, and the active MCP capture workflow uses `relate-tap-memory`.
If the newly installed skill is absent, restart Claude Code and check again.
The Claude Desktop permissions screenshot above applies to Desktop setup;
Claude Code connection and skill validation use these two views.

<img src="assets/claude-code-skills-validation.png" alt="Claude Code skills view showing relate-tap-memory enabled as a user skill" width="800">


#### Enabling Codex

From this checkout:

```sh
bash scripts/setup-agents.sh --apply --agent codex
```

On Windows:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-agents.ps1 --apply --agent codex
```

Setup registers `relate-memory-mcp` in `~/.codex/config.toml`, installs the
missing `relate-tap-memory` skill, and adds managed instructions to
`~/.codex/AGENTS.md` (or `AGENTS.override.md` when present). Start a new Codex
chat in your repository and confirm the memory tools and skill are available.
Configuration is shared by Codex CLI and the desktop app. No per-repository registration is needed.

If memory connects to the wrong repository, check for a more specific MCP
registration overriding the user entry or a fixed `--project` argument. The host
launcher derives canonical repository scope from Git origin and common-directory
metadata; no per-repository registration is needed.

After enabling any agent, test one exchange and inspect its `record_turn`
receipt. In the console, confirm the route reaches the matching agent database
and check the replication status separately.

## Memory tools

| Tool | Purpose |
| --- | --- |
| `record_turn` | Save an exchange, reported tool evidence, decisions, and optional entities or telemetry. |
| `recall_context` | Retrieve repository history or project/source-scoped Chat intents. |
| `get_evidence` | Expand a captured turn or supporting intent evidence. |
| `get_session` | Read session messages, with backward paging. |
| `get_query` | Retrieve complete saved Cypher and parameters. |
| `save_context` | Save an explicitly requested standalone note. |
| `flush_memory` | Request background replication to Aura. |

Memory status changes are explicit: `record_turn` can resolve, reopen, or
supersede a memory while retaining its evidence. See
[freshness and supersession](docs/freshness-and-supersession.md).

## Live context console

Open the console at [http://localhost:8080/](http://localhost:8080/).

The **Host OS User** selector defaults to your local OS account. Choose another
account or **All OS users** to inspect replicated topologies from Aura. Hostnames
remain connection metadata, so network name changes do not split an account.
Remote views show recorded connections; live heartbeat and replication status remain local. The console can map multiple hosts (users) and their agents interacting with the same repos/projects.

<img src="assets/claude-multi-user-cowork.png" alt="Application service architecture" width="800">


The [console](http://localhost:8080/) shows capture and recall routes, replication
status, saved totals, and a Cypher playground for inspecting local graphs.
Green paths show capture activity; cyan paths show recall. The single-line recall
chyron above the topology scrolls live returned questions and Cypher from right
to left. Each response finishes once, independently of the recall animation; new
responses queue behind it. Prior sessions are not replayed. Hover, focus, or use
its pause button to stop the text.

Code recall uses the same feed, with a `Code` label, the receiving agent, and
counts of returned turns and source sessions. Each turn shows its source agent,
short session ID, recorded activity date range, and plain-text `PROMPT` / `RECALL`
previews. Set `RELATE_CHYRON_PREVIEW_CHARS=150` in `.env` to control the characters
per preview (positive integer, default 150); restart the console after changing
it. Redaction and whitespace normalization happen before clipping. The additional
`[…N more chars]` suffix counts text omitted from the returned excerpt, while
`[evidence truncated]` marks clipping in retrieval itself. Partial turns and local
evidence awaiting replication are labeled. Date ranges describe captured activity,
not guaranteed conversation start/end times. Session counts describe the returned
context; they do not imply consecutive turn depth or cross-session recall without
the requesting session's identity. Chat recall retains its question/Cypher display.

The usage playground presets and `/api/usage` distinguish observed requests,
reported calls, and reported query reuse. Registration-only connections are
flagged as unverified coverage. See [enterprise analysis](docs/enterprise-analysis.md)
for project/session identity, deduplication, and evidence boundaries.

**Tool requests saved** and **Queries saved** count persisted transport
records; repeated executions count separately. **User intents saved** counts
promoted intents in Aura. **Queries recalled** counts full Cypher statements
returned by `recall_context`, including historical captured responses and repeated returns of
the same query. References omitted for the response budget do not count.
**Queries reused** and **Queries adapted** count explicit reuse receipts linked
by source query ID, classified as `exact` or `adapted`. Each saved execution
counts once; repeated executions count separately. These are client-reported
attributions, not inferred text matches. Historical unreported reuse or adaptation
remains unknown. The counters use replicated Aura evidence.
**Cowork recall hits** counts Code recall receipts
that return another agent's evidence in the same repository, once per receipt.
A hit measures retrieval; it does not prove reuse. Totals persist across restarts
and respect the applicable agent/project filters.

<img src="assets/application-diagram.png" alt="Application service architecture" width="800">

## Development and reference

```sh
python3 -B -m unittest discover -s tests -v
cd frontend
npm ci
npm test
npm run typecheck
npm run build
```

Python checks require the package and console/test extras; frontend development
uses Node 24.11.1 or newer. See the
[development guide](docs/relate-tap.md#development-and-checks) for setup.

- [Runtime, volumes, migration, and native compatibility](docs/relate-tap.md)
- [Shared coding recall and indexing](docs/relate-tap.md#shared-coding-recall)
- [Repository identity and legacy history](docs/relate-tap.md#repository-identity-and-legacy-history)
- [Evidence and retention](docs/relate-tap.md#evidence-and-retention)
- [Memory freshness and supersession](docs/freshness-and-supersession.md)

## Why federated memory

Capture stays close to each agent's work; shared recall makes that work available
beyond the originating session. Each agent has its own Relate database and
replicates evidence to Aura in the background.

- **Continuity across agents.** Codex can retrieve repository decisions recorded
  by Claude Code, and either can continue work from earlier sessions.
- **Independent capture stores.** Separate agent databases preserve source
  attribution and keep local writes independent of Aura availability once the
  Docker runtime is running.
- **Shared enterprise context.** A common graph brings evidence together while
  recall remains scoped to a repository or a project and domain MCP source.
- **Reuse of prior work.** Chat recall connects a new question to saved intents,
  complete Cypher, parameters, and supporting messages.

Federation here means separate capture graphs feeding shared recall through
asynchronous replication. Aura holds the shared graph; recall does not query a
fleet of live agent databases. Replication pushes local snapshots to Aura and
does not synchronize changes back to the agent stores.

## Why store enterprise memory as a graph

A graph makes the relationships around a memory directly queryable:

| Advantage | What this system connects |
| --- | --- |
| Traceable evidence | A decision or fact links to its supporting message, turn, session, and project. Recall can expand the original evidence. |
| Context across agents | Sessions from different agents join through the same canonical repository identity while retaining authorship. |
| Reusable query knowledge | A question links to an intent, its saved Cypher executions, the tool used, and the source messages. |
| Memory that changes over time | Resolution and supersession events preserve earlier evidence while identifying the current status of a memory. |
| Search with context | Full-text or vector search finds candidates; graph relationships constrain scope and retrieve related evidence. |
| Inspectable enterprise knowledge | Cypher can examine how projects, sessions, tools, queries, and decisions relate, supporting analysis beyond individual chat retrieval. |

For example, an enterprise memory graph can answer “What decision did another
agent record for this repository, what conversation supports it, and has it
been superseded?” The value comes from retaining those connections alongside
the text.

The implemented graph centers on conversation and provenance. Agents can also
supply Person, Object, Location, Event, and Organization entities linked to
messages. Automatic entity and relationship extraction is not implemented.
Project and source scoping constrain retrieval; they are not a tenant
authorization system.

## Notes

### Truncating context

These commands delete saved context. Back up anything you need first. Quit the
agent/MCP clients and stop capture on every participating installation before
clearing Aura, so another replica cannot republish its history.

From the repository root, clear the four Docker Relate graphs and capture queues.
Repeat this local reset on each installation:

```bash
docker compose stop console

# Discard host-side capture deliveries waiting to be forwarded.
context_forward_spool="${RELATE_TAP_HOME:-$HOME/.relate-tap}/forward-spool"
if [ -d "$context_forward_spool" ]; then
  find "$context_forward_spool" -maxdepth 1 -type f \
    \( -name '*.pending.jsonl' -o -name '*.inflight.jsonl' \) -delete
fi

# Run without starting the console, collectors, or seed importer.
docker compose run --rm --no-deps --entrypoint relate-start console sh -eu -c '
  for database in \
    /data/capture.rl \
    /data/agents/codex/codex.rl \
    /data/agents/claude-code/claude-code.rl \
    /data/agents/claude-desktop/claude-desktop.rl
  do
    if [ -f "$database" ]; then
      relate query --database "$database" "MATCH (n) DETACH DELETE n"
    fi
  done
  find /spool -maxdepth 1 -type f -delete
  rm -f /data/offsets.json /data/agents/*/*.offsets.json
'
```

In the shared Aura database, run this Cypher through Neo4j Query or another
write-enabled connection. It deletes all nodes and relationships in that
database while retaining indexes and constraints:

```cypher
MATCH (n) DETACH DELETE n
```

After all local stores and Aura have been cleared, restart each console, then
reconnect the clients. Skip the seed importer to avoid restoring old snapshots:

```bash
docker compose up -d --no-deps console
```

### Claude Desktop MCP example

1. "my-neo4j-mcp-source" -- a tapped domain mcp
2. "enterprise-memory-mcp" -- mcp to read from shared enterprse memory on Aura
3. "relate-memory-mcp" -- mcp to write to the claude-desktop.rl 

```json
"mcpServers": {
  "my-neo4j-mcp-source": {
    "command": "/usr/local/bin/relate-tap",
    "args": [
      "--name",
      "my-neo4j-mcp-source",
      "--project",
      "my-project-name",
      "--",
      "neo4j-mcp"
    ],
    "env": {
      "NEO4J_MCP_URI": "neo4j+s://AURA_URI",
      "NEO4J_MCP_USERNAME": "neo4j",
      "NEO4J_MCP_PASSWORD": "AURA_PASSWORD",
      "NEO4J_MCP_DATABASE": "neo4j",
      "NEO4J_MCP_READ_ONLY": "true",
      "NEO4J_MCP_TELEMETRY": "false",
      "NEO4J_MCP_LOG_LEVEL": "info",
      "NEO4J_MCP_LOG_FORMAT": "text",
      "NEO4J_MCP_SCHEMA_SAMPLE_SIZE": "200"
    }
  },
  "enterprise-memory-mcp": {
    "command": "/usr/local/bin/relate-tap",
    "args": [
      "--name",
      "enterprise-memory-mcp",
      "--project",
      "enterprise-memory-mcp",
      "--",
      "neo4j-mcp"
    ],
    "env": {
      "NEO4J_URI": "neo4j+s://AURA_URI",
      "NEO4J_USERNAME": "neo4j",
      "NEO4J_PASSWORD": "AURA_PASSWORD",
      "NEO4J_DATABASE": "neo4j",
      "NEO4J_READ_ONLY": "true",
      "NEO4J_TELEMETRY": "false",
      "NEO4J_LOG_LEVEL": "info",
      "NEO4J_LOG_FORMAT": "text",
      "NEO4J_SCHEMA_SAMPLE_SIZE": "200"
    }
  },
  "relate-memory-mcp": {
    "command": "/bin/bash",
    "args": [
      "/Users/michaelmoore/GitHub/neo4j-relate-context/scripts/relate-mcp.sh",
      "memory",
      "--agent",
      "claude-desktop"
    ]
  }
}
```
