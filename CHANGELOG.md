# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Per-release notes live in [`docs/releases/`](docs/releases/).

## [Unreleased]

## [0.1.0] - 2026-12-01

First tagged release. `relate-tap` is an MCP stdio capture layer and a live
Relate context console that records coding and chat turns into a local Relate
graph, replicates them to Aura, and serves cross-agent recall.

### Added
- **MCP capture tap and live context console** — the `relate-tap` stdio capture
  layer plus a FastAPI/console UI that visualizes the execution-context graph,
  topology, and playground (#1).
- **Scoped context recall with complete Cypher reuse** — recall that preserves
  and replays the full submitted Cypher, with repository-scoped coding recall and
  context labels (#2).
- **Repository identity by canonical Git origin** — memory is scoped to the
  canonical `git:host/owner/repo` key rather than a bare checkout name (#2).
- **Memory lifecycle: freshness, supersession, and full-text recall** — Git
  freshness capture, append-only lifecycle evidence, and a full-text index over
  recorded coding turns; fixes intent promotion starving newer candidates behind
  durable rejections (#3).
- **Cowork recall-hit metrics** — a durable Cowork recall-hits counter shown
  beside saved Cypher queries in the console (#4).
- **Dockerized runtime** — the Relate memory runtime runs in Docker with
  per-agent volumes and hardened capture recovery and agent setup (#5).
- **Federated OS-user identity** — capture and the console attribute turns to the
  host OS user, preserving host ownership through Docker and rejecting root
  attribution (#6).
- **Query-recall and reuse metrics** — compact console metrics tracking query
  recall and explicit reuse, with normalized context metadata and clearer
  enterprise-usage evidence (#7).
- **Live recall chyron** — a scrolling recall ticker with queued playback and
  syntax coloring, returning distinct queries from top-ranked matches (#8);
  extended with Code-recall snippets, console project links, and a responsive
  header (#10), ordered newest-first (#11).

### Changed
- Rebranded the console to relatedb.ai (#5).
- Established a ruff lint baseline matched to the repo's dense house style and
  modularized the console server (`server.py` → `Console` class + `routes.py`),
  dropping `create_app` complexity without changing behavior (#9).

### Fixed
- Title-link styling and empty recall-ticker entries are now skipped (#11).

[Unreleased]: https://github.com/graphadvantage/neo4j-relate-context/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/graphadvantage/neo4j-relate-context/releases/tag/v0.1.0
