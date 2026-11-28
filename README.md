# neo4j-relate-context
A federated context engine using relate.ai with replication to Neo4j Aura.

## What it is

A design experiment for fast enterprise memory.

Implements a capture-and-recall system for coding/chat context backed by a local Relate.ai graph and a hosted Neo4j Aura graph accessible to the enterprise. A tap process wraps each MCP server, records tool calls to a local .rl database, and a native worker replicates to enterprise Aura. The relate-memory-mcp server exposes record_turn / recall_context / get_evidence / get_session / save_context / flush_memory. The conversation and provenance graph is the backbone, with optional agent-supplied POLE‑O entities linked to supporting messages. Automatic NER and relationship extraction are not implemented.

## Chat data flow

Chat context follows a project and domain MCP source. The tap captures wrapped
MCP requests and responses into the agent's local Relate database; `record_turn`
adds conversation context and reported evidence. Background snapshot pushes
replicate the local graph to enterprise Aura. For each new domain question,
`recall_context` searches saved intents within the same project and MCP source
using vector/full-text retrieval and returns complete saved Cypher, or a query
ID to fetch with `get_query`.

<img src="assets/context-harvest-and-recall.png" alt="Chat context capture from Claude Desktop through domain MCP sources to local memory and Aura, with a recall path back to the agent" width="800">

The highlighted Desktop route illustrates Chat capture through `neo4j-mcp-wam`
into `claude-desktop.rl` and onward to enterprise memory. Green marks capture
activity; cyan marks recall returning through the memory MCP. The screenshot's
`pushing` status indicates replication in progress, not confirmed delivery.


## Code Cowork data flow

Codex and Claude Code capture repository work into separate local databases,
`codex.rl` and `claude-code.rl`, then replicate to the same enterprise Aura
graph. Shared recall is scoped to the repository's `Code` projects and sessions,
with optional filtering by authoring agent. It retrieves recorded turns,
decisions and session evidence using full-text relevance and recency, without
requiring a domain MCP identifier, saved Cypher or embeddings.

<img src="assets/codex-and-claude-code-cowork-recall.png" alt="Codex and Claude Code sharing repository context through separate local databases and enterprise Aura, with recall paths back to both agents" width="800">

The highlighted routes show both coding agents working on
`neo4j-relate-context`, retaining separate capture paths while sharing the
repository through Aura. Cyan return paths illustrate recall by either agent.
This topology shows routing and activity; recalled claims still need checking
against the current working tree and Git history.

Coding recall is shared across agents through Aura.


## Architecture

Capture persists locally before background replication to Aura. The stdio tap
observes wrapped MCP traffic; the memory MCP records conversation turns when
called by the agent. Each agent owns a separate Relate database. The console
provides shared recall and the topology/playground UI.

```mermaid
flowchart TB
    subgraph Local["Local capture — separate database per agent"]
        Agent["Claude Desktop / Claude Code / Codex"]
        Tap["Stdio tap"]
        Server["Wrapped MCP server"]
        Spool["Redacted append-only spool"]
        Worker["Spool writer"]
        Memory["Memory MCP"]
        DB[("Agent Relate database")]
        Agent --> Tap --> Server
        Tap --> Spool --> Worker --> DB
        Agent -->|record_turn| Memory --> DB
    end

    DB -->|Background snapshot push| Aura[("Shared Neo4j Aura graph")]

    subgraph Shared["Console — shared recall and topology/playground UI"]
        Recall["Recall API"]
        Chat["Chat: project + domain MCP scope<br/>Vector / full-text intent and Cypher retrieval"]
        Code["Code: repository scope across agents<br/>Full-text relevance + recency"]
        Recall --> Chat
        Recall --> Code
    end

    Memory -->|recall_context / get_evidence / get_session / get_query| Recall
    Chat -->|Read| Aura
    Code -->|Read| Aura
    Recall -.->|Evidence returned through memory MCP| Agent
```

The memory MCP can itself be wrapped by the tap. Chat retrieval uses Aura and
an embedding provider; Code retrieval reads existing recorded history without
embeddings. Recall reports local pending evidence separately from Aura results.



## Installation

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
also needs host Node **v24.22.3**; check with `node --version`. Claude Code's
native installer does not require host Node. No host Relate install is needed.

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

Keep any existing link; do not overwrite it. Windows configurations should use
the absolute installed `relate-tap.exe` path instead.

Set the local tap's destination in `~/.relate-tap/config.json` (merge these
fields if the file already exists):

```json
{
  "writer": "remote",
  "console_url": "http://127.0.0.1:8080"
}
```

This keeps capture and database writes in Docker. If console authentication is
enabled, also supply the matching `console_token` in this private file.

### 4. Install and launch Docker

Install and start [Docker Desktop](https://www.docker.com/products/docker-desktop/).
On Windows select Linux containers and the WSL 2 backend. From this checkout:

```sh
docker --version
docker compose version
docker compose up --build -d
```

Subsequent starts use **`docker compose up`** (or `docker-compose up` with the
Compose v2 standalone command). Open [the console](http://localhost:8080/).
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

Enable only the clients you use. Existing domain MCP installations and settings
are preserved.

#### Enabling Claude Desktop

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
    }
  }
}
```

Use the same chosen name for the Desktop entry and `--name`. Keep your domain
database credentials independent of the Docker memory instance's `.env`.
The `NEO4J_*` names shown here use the local v2 compatibility launcher; a stock
v2 binary uses `NEO4J_MCP_*` as described in the
[migration guide](https://neo4j.com/docs/mcp/current/migrate-v1-to-v2/).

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

The skill guides model tool calls; it is not a guaranteed transcript hook.
Start a new chat after installation or a skill update to load the latest
instructions. For each substantive domain-data question, recall searches with
the current question and returns complete stored queries within its budget;
`retrieval_required: true` means fetch `get_query` before reuse. A successful
`record_turn` confirms local capture; `flush_memory` queues background
replication. Verify an exact record in Aura before claiming remote delivery.

Restart Claude Desktop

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

In **Auto** mode, tools set to **Needs approval** are subject to Claude's
automated safety check. That check can block a memory write as possible
sensitive-information sharing before the MCP server receives it. The tool
activity may show **“Didn't run”**, even though the server is connected and
can read/write its database. Setting a trusted tool to **Always allow** permits
automatic use without that check; captured exchanges are stored locally and
replicated to the configured Aura destination.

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

Automatic conversation capture also requires memory instructions. Add the
following to `~/.claude/CLAUDE.md` to enable it across repositories:

> When relate-memory-mcp is connected, use the relate-tap-memory skill to recall
> repository context at session start and call record_turn after each completed
> exchange. Keep one session ID per chat and stable turn IDs for retries. Use the
> discovered Git-origin project default, report capture failures, and honor any
> request to pause or exclude capture. Keep live Git authoritative and save
> standalone project notes only when requested.

The first tap connection installs `relate-tap-memory` if it is missing and
preserves an existing installation. The skill supplies the capture workflow.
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

Start a new Codex chat in your repository and confirm the memory tools and
`relate-tap-memory` skill are available. Configuration is shared by Codex CLI
and the desktop app. No per-repository registration is needed.

The coding setup backs up changed configuration, preserves existing skills,
and leaves domain MCP entries untouched. Omit `--apply` to preview changes.
For optional Desktop conversation memory and recall, use the same setup command
with `--agent claude-desktop`, then enable the
[Chat memory skill](#claude-desktop-memory-skill) and
[tool permissions](#claude-desktop-memory-permissions).

## Live Context Console

The console provides a Docker-hosted live topology and Relate playground, plus a
transparent MCP command wrapper:

```sh
relate-tap --name neo4j-fraud -- node server.js
```

See [setup, source selection, Aura replication and capture semantics](docs/relate-tap.md).

Connect to the console at http://localhost:8080






/// A BUNCH OF OTHER STUFF (?)






#### Automatic repository and agent discovery

The launcher reads host Git origin and common-directory metadata, and the
container derives the same canonical repository key as the native runtime.
User-scope memory configuration works across repositories and worktrees without
per-repository MCP entries. Start Claude Code or Codex in the intended project.
Git metadata is used for scope; container code does not claim to independently
observe the host commit or working-tree state. Explicitly reported Git anchors
retain their client-reported provenance.

The tap discovers MCP client identity; the memory launcher also selects its
agent explicitly. Claude Desktop's active project name is not exposed by MCP;
its Chat skill supplies conversation scope, aligned with each domain wrapper's
`--project`. Additional domain MCP sources still require explicit registration.
For optional native operation and PATH/symlink details, see the
[native instructions below](#native-claude-code-installation-across-repositories)
and [the detailed guide](docs/relate-tap.md).


## Captured context

Captured tool-call messages link through `USES_TOOL` to project-scoped
`ContextTool` catalog nodes. Each visible query execution has its own
`ContextQuery`, reached through `EXECUTES_QUERY`, containing Cypher, parameters,
and any supplied rationale and observed result summary.

Each turn links through `HAS_REASONING` to a `ContextReasoning` node with a
concise evidence-backed summary. Its `SUPPORTED_BY` links reference captured
tool calls and the final response. Optional telemetry includes `model`,
`model_version`, `model_effort`, `input_tokens`, `output_tokens`, `total_tokens`,
and `elapsed_ms`. The service sums input and output tokens when both are known,
and rejects an inconsistent supplied total. Model, usage, and timing provenance
are `client_reported` or `unavailable`; unknown values are absent, never zero
estimates. The MCP service cannot independently measure the entire model turn
or retrieve Claude's private usage telemetry. A UI label such as "Opus 5.5"
with "Medium" effort does not establish an exact backend model version.

To materialize tool/query nodes from existing captured messages, run
`python3 backfill_tool_context.py --database relate-dbs/claude-desktop.rl`.
This additive, idempotent backfill leaves historical model/usage/timing unknown
and does not invent historical reasoning summaries. All three new labels are
included in Aura replication.

Run the graph integration tests with `python3 -B -m unittest discover -s tests -v`.



### Console counters

| Metric | Meaning |
| --- | --- |
| Observed hosts | Hosts represented in the selected topology view. |
| MCP sources | Distinct MCP sources by host and agent in the selected view. |
| Tool requests saved | Persisted wrapped MCP tool requests, including failed calls. |
| User intents saved | Distinct promoted question intents stored in Aura. |
| Cypher queries saved | Persisted Cypher submissions; repeated executions count separately. |
| Cowork recall hits | Code recall requests returning evidence from another agent in the same canonical repository, counted once per receipt. |
| Aura snapshot replication | Replication status; `synced` reports the last confirmed push. |

Saved totals persist across restarts and respect the agent/project filters;
Cowork hits filter by the requesting agent. `—` means a total is unavailable or
still loading. Cowork tracking starts when enabled: legacy receipts and historical
estimates are not included automatically. New recalls of migrated older context
can qualify. A hit proves retrieval, not that the evidence was used.

Optional compatibility layout: `/usr/local/bin/relate-tap` can be a symlink to the user-owned
`~/.local/share/uv/tools/relate-tap/bin/relate-tap` installation. This is a `uv` installation, not a Homebrew package.
If you prefer `/usr/local/bin` paths, create the directory and links once with
administrator access (skip any link that already exists):

```sh
sudo mkdir -p /usr/local/bin
sudo ln -s "$HOME/.local/share/uv/tools/relate-tap/bin/relate-tap" /usr/local/bin/relate-tap
sudo ln -s "$HOME/.local/bin/neo4j-mcp" /usr/local/bin/neo4j-mcp
```

Subsequent builds update the user-owned installation behind that link; they
do not require administrator access or changes to the MCP executable path.
From this repository, reinstall the current build with:

```sh
UV_TOOL_BIN_DIR="$HOME/.local/bin" uv tool install --reinstall .
```

The `/usr/local/bin/relate-tap` link continues to point to the updated tool.
Use that path in MCP configurations, or `relate-tap` when `/usr/local/bin`
is on the client's `PATH`.

The first MCP connection discovers its agent, opens or creates `<agent>.rl`,
installs the memory skill for Claude Code or Codex if missing, and registers
its route with the console. Claude Desktop uses its memory MCP connector.
The topology separates current connections from capture history and shows
the per-agent database followed by the enterprise Aura destination.

## Native Claude Code installation across repositories

For optional native operation, register the memory MCP once at **user scope**, using the installed executable
path described above:

```sh
claude mcp add --scope user relate-memory-mcp -- \
  /usr/local/bin/relate-tap --name relate-memory-mcp -- \
  /usr/local/bin/relate-tap memory-server --agent claude-code
```

This makes the connection available across repositories without adding an MCP
entry to each repository. Do not supply a fixed `--project`. Start Claude Code
from the repository you want to work in:

```sh
cd ~/GitHub/your-repo
claude
```

The tap and memory server discover a canonical project key from the Git origin,
such as `git:github.com/graphadvantage/neo4j-relate-context`. SSH and HTTPS origins
for the same host and repository share a key; different owners or hosts remain
separate. Renamed checkouts and worktrees retain the same project attribution.
All Claude Code repositories write to `~/.relate-tap/databases/claude-code.rl`,
organized under their respective `ContextProject` nodes. Git-attributed projects
and sessions receive the secondary `Code` label. The native worker pushes this
database to the configured enterprise Aura instance.

Repositories without a usable origin use a `git-local:` hash of the host name
and Git common directory. This keeps worktrees together without publishing local paths. Local
keys are specific to that checkout and machine. Explicit `--project` overrides
remain exact user-selected scopes. Existing short-name history is retained and
never silently included in canonical recall; see
[binding verified legacy sessions](docs/relate-tap.md#repository-identity-and-legacy-history).


## Code Cowork data flow

Codex and Claude Code capture repository work into separate local databases,
`codex.rl` and `claude-code.rl`, then replicate to the same enterprise Aura
graph. Shared recall is scoped to the repository's `Code` projects and sessions,
with optional filtering by authoring agent. It retrieves recorded turns,
decisions and session evidence using full-text relevance and recency, without
requiring a domain MCP identifier, saved Cypher or embeddings.

<img src="assets/codex-and-claude-code-cowork-recall.png" alt="Codex and Claude Code sharing repository context through separate local databases and enterprise Aura, with recall paths back to both agents" width="800">

The highlighted routes show both coding agents working on
`neo4j-relate-context`, retaining separate capture paths while sharing the
repository through Aura. Cyan return paths illustrate recall by either agent.
This topology shows routing and activity; recalled claims still need checking
against the current working tree and Git history.

Coding recall is shared across agents through Aura. For example:

```json
{"context_kind": "Code", "query": "significant design decisions", "source_agent": "codex"}
```

Pass this to `recall_context`; omit `project` to accept the Git-origin default.
Omit `source_agent` to recall all agents' work. Matching Git provenance or a
stored Code-only project defaults to Code recall even without a query, regardless
of agent name. Use explicit `context_kind` for mixed or unknown projects. No
domain MCP name or saved Cypher is required.
Results include recent sessions, matching recorded turns and structured memories,
with author/session/turn provenance. Use `get_evidence` with `turn_id` or
`get_session` with the returned `session_key`/session `id`, both with
`context_kind: "Code"`, to expand evidence. Session reads support backward paging
with `before_position`. Existing captured Code sessions work immediately; no
re-embedding or summary migration is needed.

Coding retrieval uses an Aura full-text index and recency, without semantic
vectors. The console incrementally indexes existing and new recorded turns;
responses report `fulltext_recency` when the index is ready, or
`lexical_recency` for a scoped substring fallback while it builds or is
unavailable. Index failures are reported as degraded, and pending local evidence
uses the read-only fallback. Index maintenance does not require an OpenAI key.
Recalled statements still require checking against live Git. Empty topic matches
do not mean no sessions exist; inspect `sessions`, response state and
`pending_local`. Chatbot intent/Cypher recall retains its separate MCP-scoped
vector/full-text path.

New Code turns record full Git commit, branch, working-tree modification state
and provenance when observed. Server observation is limited to the matching
repository; historical unknowns remain unknown. Dirty-state and freshness
annotations describe the evidence, without asserting it is current.

Memories retain their original evidence when resolved, reopened or superseded.
`record_turn` returns `memory_ids`; a new memory can explicitly resolve or
replace an existing one using `resolves` or `supersedes`, while `memory_events`
records standalone lifecycle changes. Recall derives status from append-only
events and ranks active memories ahead of resolved or superseded history. See
[freshness and supersession](docs/freshness-and-supersession.md) for the schema,
scope checks and replication behavior.

The console's **Cowork recall hits** counter, beside **Cypher queries saved**,
counts Code recall requests that return repository evidence recorded by another
agent. Each receipt counts once, including usable pending local evidence; empty
results, same-agent evidence and session inventories do not count. Totals persist
in the console's capture graph across restarts and respect the requesting-agent
and project filters. Tracking starts when this metric is enabled; previous
unrecorded recall activity is not backfilled. A hit measures retrieval, not reuse.

## Chat and Code classification

Captured projects and sessions carry secondary `Chat` or `Code` labels:
chatbot/MCP project context is `Chat`, and Git-attributed repository work is
`Code`. Classification is independent of which coding agent captured it.
See [Chat and Code classification](docs/relate-tap.md#chat-and-code-classification)
for automatic discovery, explicit attribution, and existing-data labeling.
