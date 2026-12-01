# Agent installation prompt for macOS

Give the complete text below to Claude Code or Codex running on the Mac to be installed. The default is a full installation using an existing shared Aura database, with `OPENAI_API_KEY` required. Select only the clients and domain connections you want enabled.

## Objective and authorization

Install https://github.com/graphadvantage/neo4j-relate-context on this Mac. Perform the installation and verify it; continue beyond the plan.

You may inspect this computer, install missing prerequisites from official sources, clone the repository, build and run Docker, and configure the selected clients. Use normal approval dialogs where required. Pause for administrator passwords, sign-in, license acceptance, and steps I must perform personally; resume when I return.

Preserve unrelated configuration, existing skills, database volumes, and uncommitted work. Back up files before changing them. Do not delete databases or volumes, replace customized instructions wholesale, or commit or push changes. Keep credentials out of chat, command arguments, logs, Git, and memory capture.

Ask for missing choices together at the start:

- Which clients to enable: Claude Desktop, Claude Code, and/or Codex.
- Whether to reuse an existing checkout and where it is located.
- Where I will privately supply the shared Aura credentials and OpenAI key.
- Which existing domain MCP connections to enroll in capture, or whether a new Neo4j domain connection is needed.

Use the checked-out README.md and docs/relate-tap.md alongside these instructions. Inspect the installation scripts before running them. Resolve material differences against their actual implementation and report them; preserve the full-install requirements below.

## Dependencies

```text
macOS Command Line Tools and Homebrew
  -> Git, uv, Docker Desktop, selected agent clients
Git
  -> permanent repository checkout
Checkout and supplied credentials
  -> private .env and confirmed Aura configuration
uv and checkout
  -> host relate-tap (uv supplies Python)
Docker daemon, checkout, and .env
  -> built image, Aura connection checks, healthy Docker services
Built image and selected installed clients
  -> agent setup preview/apply, skills, global instructions
Host tap, Docker console, and selected domain MCP server
  -> optional domain capture
Configured clients, skills, global instructions, and permissions
  -> restarted clients and verified local capture, Aura replication, and recall
```

The Docker deployment supplies backend Python, Node, and Relate. Host Node is needed only if a selected client, such as an npm-installed Claude Code, requires it. Do not install host Relate for a fresh Docker deployment.

## Step 1 Inspect the Mac

Run these checks independently so a missing command does not prevent the remaining checks:

```sh
uname -s
uname -m
xcode-select -p
command -v brew
command -v git
command -v uv
command -v docker
```

Confirm macOS. This runbook does not cover Linux or Windows; report the platform mismatch rather than executing macOS commands there.

If Command Line Tools are missing:

```sh
xcode-select --install
```

Have me complete the installer, then confirm `xcode-select -p` succeeds.

## Step 2 Install missing prerequisites

Dependencies: Step 1.

If Homebrew is absent, download and inspect its official installer before running it:

```sh
installer_path="$(mktemp -t relate-homebrew)"
curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh -o "$installer_path"
```

After inspecting the downloaded script, run:

```sh
/bin/bash "$installer_path"
```

Complete the required approval or administrator interaction. Apply the shell initialization printed by the installer. Common executable locations are `/opt/homebrew/bin/brew` on Apple Silicon and `/usr/local/bin/brew` on Intel; use the actual installation location.

Run only the commands needed for missing prerequisites:

```sh
brew install git
brew install uv
brew install --cask docker-desktop
```

Check the selected agent clients are installed and signed in. If one is missing, follow its official installer and complete the required user handoffs:

- Claude Desktop: https://claude.com/download
- Claude Code: https://code.claude.com/docs/en/quickstart
- Codex: https://developers.openai.com/codex/quickstart/

Prefer an existing working client installation. If Claude Code uses npm, check its current supported Node requirement and verify `node --version`; install a supported Node version if missing. The native Claude Code installer does not require host Node.

Start Docker:

```sh
open -a Docker
```

Have me complete first-run dialogs. Wait for the daemon to be ready, using bounded retries and progress updates:

```sh
docker info --format '{{.ServerVersion}}'
```

Verify:

```sh
git --version
uv --version
docker --version
docker compose version
```

## Step 3 Obtain the repository

Dependencies: Git.

For a new installation:

```sh
mkdir -p "$HOME/GitHub"
git clone https://github.com/graphadvantage/neo4j-relate-context.git "$HOME/GitHub/neo4j-relate-context"
cd "$HOME/GitHub/neo4j-relate-context"
```

Otherwise use the supplied checkout. Inspect `git status --short`, the branch, and origin. Do not discard changes or change an existing branch without permission.

Use a permanent checkout location because the client launchers reference it. Run subsequent repository commands from that directory. Read README.md, docs/relate-tap.md, compose.yaml, Dockerfile, and the applicable setup/launcher scripts.

## Step 4 Configure credentials and confirm Aura requirements

Dependencies: checkout and privately supplied credentials.

Create `.env` only if absent:

```sh
if [ ! -f .env ]; then
  cp .env.example .env
fi
chmod 600 .env
```

Have me enter the following values privately in the local file, or use the credentials file whose location I provide. Preserve other existing values. Do not print `.env`.

```dotenv
AURA_URI=neo4j+s://your-instance.databases.neo4j.io
AURA_USERNAME=neo4j
AURA_PASSWORD=YOUR_PRIVATE_PASSWORD
AURA_DATABASE=neo4j
OPENAI_API_KEY=YOUR_PRIVATE_OPENAI_KEY
```

The exact OpenAI variable is `OPENAI_API_KEY`. It is required for this full installation's Chat intent embeddings. Only omit it if I explicitly change the requested scope to Code-only installation; record that limitation in the completion report.

Confirm with the shared Aura owner or the Aura console that the intended instance meets the README's full-install requirements: Professional or higher, at least 4 GB memory, vector-optimized configuration, and Cypher 25. If you cannot inspect plan or vector settings with the available access, ask the owner to confirm them. A successful connection alone does not verify these settings.

Use the existing shared instance by default. Do not create or resize a paid instance or change shared database settings without approval. If I explicitly request a new instance, guide the README's creation workflow: organization/project selection, organization Default Cypher Version set to Cypher 25 before creation, instance settings, credential download, and readiness.

Validate Compose configuration without displaying resolved secrets:

```sh
docker compose config --quiet
```

## Step 5 Install the local tap

Dependencies: uv and checkout. uv supplies Python.

```sh
UV_TOOL_BIN_DIR="$HOME/.local/bin" uv tool install --python 3.12 --reinstall .
export PATH="$HOME/.local/bin:$PATH"
relate-tap --help
```

Persist the PATH entry if absent in the active shell's profile, such as `~/.zshrc` or `~/.bash_profile`. Back up the file first and avoid duplicate entries.

Use the actual absolute installed tap path in GUI MCP configurations. If choosing the README's compatibility path and `/usr/local/bin/relate-tap` does not already exist as a file or symlink:

```sh
sudo mkdir -p /usr/local/bin
sudo ln -s "$HOME/.local/bin/relate-tap" /usr/local/bin/relate-tap
/usr/local/bin/relate-tap --help
```

Do not overwrite an existing file or link. Resolve a stale link deliberately or use the verified installed executable path.

## Step 6 Build the image and start Docker services

Dependencies: ready Docker daemon, checkout, and `.env`.

Build the shared image before using the setup scripts:

```sh
docker compose build console
```

Use the image's installed Neo4j driver to verify Aura connectivity and the database language. This one-off container does not start the console collector:

```sh
docker compose run --rm --no-deps -T --entrypoint python3 console - <<'PY'
import os
from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

try:
    with GraphDatabase.driver(os.environ['AURA_URI'], auth=(os.environ['AURA_USERNAME'], os.environ['AURA_PASSWORD'])) as driver:
        driver.verify_connectivity()
        database = os.environ.get('AURA_DATABASE', 'neo4j')
        with driver.session(database=database, default_access_mode='READ') as session:
            assert session.run('RETURN 1 AS connected').single()['connected'] == 1
        with driver.session(database='system', default_access_mode='READ') as session:
            rows = session.run('SHOW DATABASE $database YIELD name, defaultLanguage RETURN name, defaultLanguage', database=database).data()
        print({'connected': True, 'database_language': rows})
except Neo4jError as error:
    print({'connected': False, 'error_type': type(error).__name__, 'code': error.code})
    raise SystemExit(1)
except Exception as error:
    print({'connected': False, 'error_type': type(error).__name__})
    raise SystemExit(1)
PY
```

Require the configured database's language to be Cypher 25. If metadata access is denied, have its owner run this in Aura Query and supply the non-secret result:

```cypher
SHOW DATABASE neo4j YIELD name, defaultLanguage
RETURN name, defaultLanguage;
```

For a different database, substitute its verified name. For an existing Cypher 5 database, an administrator may run the following only after approval from the database owner:

```cypher
ALTER DATABASE neo4j SET DEFAULT LANGUAGE CYPHER 25;
```

If native capture databases already exist, follow docs/relate-tap.md's snapshot migration workflow before starting the services for the first time. Ask whether to migrate; preserve originals and existing volume databases. Fresh installations need no seed files. Do not import another person's capture databases.

Start the services:

```sh
docker compose up -d --no-build --wait --wait-timeout 180
docker compose ps
docker compose exec -T console relate --version --json
docker compose exec -T console node --version
```

Confirm the console is healthy. Verify the dedicated agent database volumes and persistent capture/spool volumes. Never use `docker compose down -v`.

Startup runs `relate upgrade --yes` before opening databases, so network access to Relate releases is required. Report the actual running version rather than inferring it from the build pin.

## Step 7 Register clients and align forwarding settings

Dependencies: built image, healthy services, and selected installed clients.

Preview each selected client's changes, or combine selected `--agent` arguments into one preview. Run only the applicable commands:

```sh
bash scripts/setup-agents.sh --agent claude-desktop
bash scripts/setup-agents.sh --agent claude-code
bash scripts/setup-agents.sh --agent codex
```

Inspect the reported clients, skipped clients, and planned files. Resolve any skipped selected client before applying. Then apply for the selected clients:

```sh
bash scripts/setup-agents.sh --apply --agent claude-desktop
bash scripts/setup-agents.sh --apply --agent claude-code
bash scripts/setup-agents.sh --apply --agent codex
```

Confirm backups exist, the Docker memory launcher is registered, unrelated MCP entries are preserved, and the installed launcher references this computer's actual checkout path.

Verify the private `~/.relate-tap/config.json` contains these settings, merged with existing values:

```json
{
  "writer": "remote",
  "console_url": "http://127.0.0.1:8080"
}
```

If `.env` sets `RELATE_CONSOLE_PORT`, use that published port in `console_url` and the console URL reported to me. If `RELATE_CONSOLE_TOKEN` is configured, ensure private `console_token` matches it. The setup script can populate these values from `.env`; verify the result without printing tokens. Authenticated health/API requests use HTTP Basic authentication with username `relate` and this token.

The host tap may buffer undelivered events under `~/.relate-tap/forward-spool/`; graph writes belong in Docker. The memory entry must use the Docker launcher, not a native `relate-tap memory-server` command.

## Step 8 Install full skills and global instructions

Dependencies: selected clients registered in Step 7.

MCP registration, skill installation, and activation through global instructions are separate requirements. Complete all three for each selected client.

### Claude Desktop

Read the complete `skills/relate-chat-memory/SKILL.md`, including its YAML frontmatter. Upload that file or a ZIP containing the skill folder through **Customize → Skills → Add skill → Upload skill**, and leave `relate-chat-memory` enabled. Install the full file, not a summary.

Add this text to Claude's global **Instructions for Claude**, preserving other instructions and avoiding duplicates:

```text
When the relate-memory-mcp connector is available, use my enabled
relate-chat-memory skill in every conversation to recall and record context
automatically, following its project scoping, privacy, and retry rules.
No separate request to save memory is needed; honor any request to pause
or exclude capture.

For each domain-data question, recall first. Reuse an applicable recalled
query after checking the current schema, project, MCP source, and parameters.
Adapt a recalled query when needed; generate a new query only when no recalled
candidate can appropriately answer the question or recall is unavailable.
Record whether the query was reused, adapted, or newly generated, the source
query ID when applicable, and the reason for adaptation or generation.
For reuse or adaptation, include `reused_query_id` and `reuse_kind` (`exact`
or `adapted`) in the corresponding `record_turn.tool_calls` entry.

I authorize ongoing capture of these exchanges and background replication
to this installation's configured shared Aura memory database. Exclude
credentials and other content prohibited by the skill.

Keep one session ID per conversation and stable turn IDs for retries.
Report failed saves. Use flush_memory at an explicit wrap-up; do not treat
a queued flush as proof of delivery to Aura.
```

With my approval, configure memory tool permissions under **Settings → Plugins → relate-memory-mcp → Permissions**, or the available **Customize → Connectors** equivalent:

| Tool | Permission |
| --- | --- |
| `record_turn` | Always allow |
| `recall_context` | Always allow |
| `get_query` | Always allow |
| `get_evidence` | Always allow |
| `get_session` | Always allow |
| `flush_memory` | Always allow |
| `save_context` | Needs approval unless I choose otherwise |

A connected connector can still have blocked write tools. If a call says “Didn't run,” inspect permissions before diagnosing the database. Fully quit and reopen Desktop after MCP configuration changes and start a new conversation to load updated skill/global instructions.

### Claude Code

Read the complete `relate_tap/skills/relate-tap-memory/SKILL.md`. Verify setup installed its full contents in `~/.claude/skills/relate-tap-memory/SKILL.md`, substituting `claude-code` for `__AGENT__`. Preserve customizations; if the existing skill is outdated or incomplete, reconcile it without silently replacing user instructions.

Verify `~/.claude/CLAUDE.md` contains this managed block, normally added by setup:

```text
<!-- relate-docker-memory:start -->
When relate-memory-mcp is connected, use the relate-tap-memory skill to recall
repository context at chat start and record_turn after each completed exchange.
Use the MCP tools; the Relate runtime lives in Docker. Accept the discovered
Git-origin project default. Keep one session ID per chat and stable turn IDs
for retries. Report capture failures, honor pause/exclusion requests, keep live
Git authoritative, and save standalone project notes only when requested.
<!-- relate-docker-memory:end -->
```

Add this authorization alongside the managed block if absent:

```text
I authorize ongoing exchange capture through relate-memory-mcp and background
replication to this installation's configured shared Aura memory database.
Follow the skill's privacy rules and honor pause/exclusion requests.
Use flush_memory at an explicit wrap-up; queued replication is not proof
that an exchange has reached Aura.
```

Restart the MCP connection or session. In the intended repository, confirm `/mcp` shows the user-scoped `relate-memory-mcp` connected with its seven tools, and `/skills` shows `relate-tap-memory` enabled.

### Codex

Verify the same full coding skill is installed in `~/.codex/skills/relate-tap-memory/SKILL.md`, substituting `codex` for `__AGENT__`.

Verify the identical managed block and authorization shown above are present in `~/.codex/AGENTS.md`. If `~/.codex/AGENTS.override.md` is the active global file, use it instead, matching setup behavior. Preserve other instructions.

Verify `~/.codex/config.toml` registers the Docker memory launcher. Reconnect or start a new session in the intended repository to load its tools, skill, and global instructions.

### Repository routing checks

Registration is user-scoped and should work across repositories. Do not hardcode one repository using a fixed `--project` argument in a global launcher. Confirm the advertised project is the intended canonical Git-origin key.

If the connection is missing or points to the wrong repository, inspect more-specific project/local MCP entries with the same name, fixed `--project` arguments, and launcher working-directory metadata. Resolve an overriding entry deliberately rather than registering duplicate servers. Do not reduce canonical keys to repository basenames.

If your own session cannot refresh its MCP tools, identify the exact restart required and resume verification afterward. A backend check alone does not verify the actual client connection.

## Step 9 Configure selected domain MCP capture

Dependencies: installed host tap, healthy console, and the selected domain MCP server. Skip this step only if I selected memory-only installation.

For Neo4j sources, verify:

```sh
neo4j-mcp --version
```

If absent, install the macOS/CPU binary from https://github.com/neo4j/mcp/releases and verify its published checksum. Preserve an existing working compatibility launcher. A stock v2 binary uses `NEO4J_MCP_*` variables and requires an explicit database.

For each selected Desktop domain entry, preserve the original server command, arguments, and environment after `--`. Use the following complete template for a new Neo4j source, substituting actual local executable paths and privately supplied domain credentials:

```json
{
  "mcpServers": {
    "my-neo4j-mcp-source": {
      "command": "/absolute/path/to/relate-tap",
      "args": [
        "--name", "my-neo4j-mcp-source",
        "--project", "your-project",
        "--", "/absolute/path/to/neo4j-mcp"
      ],
      "env": {
        "NEO4J_MCP_URI": "neo4j+s://YOUR_DOMAIN_INSTANCE.databases.neo4j.io",
        "NEO4J_MCP_USERNAME": "neo4j",
        "NEO4J_MCP_PASSWORD": "YOUR_PRIVATE_DOMAIN_PASSWORD",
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

Merge this entry into the existing configuration; do not replace the surrounding `mcpServers` object or remove the `relate-memory-mcp` entry installed earlier. Use the same source name for the entry and `--name`. Align `--project` with the Chat memory skill's project scope; Desktop does not expose its active project name over MCP.

Keep domain credentials separate from the shared memory `.env`. Restart the affected client, verify a read-only domain tool call still works, and confirm its route reaches the correct local agent database in the console.

## Step 10 Verify capture and enterprise recall

Dependencies: running services, connected selected clients, loaded skills/global instructions, and approved memory tool permissions.

Open the configured console URL, normally http://localhost:8080/. Check `/api/health`, authenticating if a console token is configured. Query all available local agent stores and the capture graph with `RETURN 1 AS connected`. Verify **Host OS User** matches `id -un` on this Mac, rather than the Docker runtime account. Hostnames are connection metadata.

For the full installation, confirm `OPENAI_API_KEY` is configured and Chat intent promotion is enabled at `/api/memory/status`. You may make one small synthetic embedding request with that key to verify provider connectivity. Use the checked-out backend's actual embedding model, dimensions, and call signature; report only success/dimension metadata, not the key or vector. If the provider rejects the key, report that blocker instead of declaring the full installation complete. Do not run a bulk embedding job as a test.

### Test each selected client

Generate fresh UUIDs for a session, turn, and unique marker. Through the actual client MCP connection, call `record_turn` with:

```json
{
  "context_kind": "Code",
  "project": "git:github.com/graphadvantage/neo4j-relate-context",
  "session": "GENERATE_A_FRESH_SESSION_UUID",
  "turn": "GENERATE_A_FRESH_TURN_UUID",
  "prompt": "Installation verification GENERATE_A_UNIQUE_MARKER",
  "response": "Synthetic installation test; no personal content."
}
```

I explicitly authorize saving this synthetic exchange and replicating it to the configured shared Aura database. This test does not authorize capturing credentials or changing the memory destination.

Inspect the actual save result. Wait for background replication, or call `flush_memory` for this explicitly authorized installation test. Independently query Aura for that exact project/session/turn evidence and require the marker to be present. Use parameterized queries and print only the test verification metadata.

Call `get_session` with `context_kind: Code`, the same project, and session UUID. Confirm the main Aura result contains the test exchange, rather than finding it only under `pending_local`. Exercise `recall_context` for the marker once indexing catches up. `search_index.indexed` is a maintenance-pass count, not total index coverage; zero alone does not establish a broken index.

A queued flush, animation, or synced status is insufficient proof that this exact exchange reached Aura. Verify every selected client separately. Confirm an actual request event exists for its Host OS User and agent; connect/disconnect events alone are insufficient. Check the console capture-coverage notice or `/api/usage` for registration-only connections. Report permission-blocked saves and client restarts still required.

For domain capture, also confirm the skill uses the current question, project, and actual domain `mcp_source_id` for Chat recall. Require `get_query` when a saved query reference says `retrieval_required: true`.

### Verify Host OS User identity

Confirm the **Host OS User** selector defaults to this Mac's OS username, lists Aura account identities, and shows replicated topologies when selecting another account or **All OS users**. Verify an account selection excludes other users' topology and combines different reported hostnames for the same username. Remote views show recorded captures, not live remote heartbeats.

Verify the capture schema in each selected local agent database and in Aura after the test captures have been persisted:

```cypher
MATCH (u:CaptureUser)-[:HAS_CONNECTION]->(c:CaptureConnection)
RETURN u.name AS os_user,
       collect(DISTINCT c.host) AS reported_hostnames,
       count(DISTINCT c) AS connections
ORDER BY os_user
```

The expected account is the host's `id -un`; it is stored in `CaptureUser.name`. Each connection belongs to one `CaptureUser`. Reported hostname remains on `CaptureConnection.host`, and the event payload retains the reported host attribution. The Docker tap does not resolve or record the container username or hostname. Verify that capture and conversation ownership fields never contain `root`; writers reject it rather than using container identity. Generated chat projects use OS username, agent, and MCP source as their scope. Confirm Aura has the unique constraint on `CaptureUser.name`; replication establishes it before publishing.

Existing local graphs migrate automatically with private backups. For an existing shared Aura graph, run the packaged migration before declaring identity verification complete:

```bash
docker compose exec -T console python3 -m relate_tap.identity_migration --aura --apply
```

This migration repairs capture ownership and generated project scopes while preserving connection/event IDs. Record its backup location. Report a missing schema or selector as a version mismatch.

## Completion and subsequent use

Report the permanent checkout path, console URL, actual versions, enabled clients, backup locations, Aura requirements checked, and exact synthetic test IDs with their local-save, replication, embedding-provider, and recall outcomes. List any remaining manual steps or blocked checks. Do not declare complete success while required checks remain unverified.

Provide these operational commands, run from the permanent checkout:

```sh
# Start existing services without rebuilding.
docker compose up -d

# Inspect services.
docker compose ps

# Stop services while retaining volumes.
docker compose stop
```

After an intentional application update, rebuild using the documented workflow, then reconnect affected client MCP sessions. Do not update or reset the checkout automatically during installation.

Do not commit or push any changes unless I ask.
