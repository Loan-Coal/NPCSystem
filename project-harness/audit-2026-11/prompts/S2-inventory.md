# Stage 2 — Inventory: what is every folder and loose-file cluster for?

You are the only inventory agent. Every Stage 3 agent reads your map instead of re-discovering the repo,
and D05 (organisation) builds on it, so be accurate and terse. You produce **no findings**.

## Method
1. Read `measurements/loc.json`, `files_per_dir.json`, `loose_files.json`, `recency.json`, `reference_orphans.json`.
2. For **every top-level folder and every root file** (use `git ls-files | cut -d/ -f1 | sort -u`; also the
   ignored clutter listed in `recency.json#root_ignored_or_untracked_entries`), look at what is inside (sample
   files, README/docstrings, who imports or runs it: `Makefile`, compose files, `Dockerfile`, `.claude/`, docs).
3. For every **loose-file cluster** (a folder in `loose_files.json#heaps`, and any family of root files that
   share a purpose, e.g. `docker-compose*.yml`, `p04_*.log`) describe the cluster as one entry.
4. Descend one level where a top-level folder hides distinct subsystems (e.g. `src/npc_engine/*`,
   `project-harness/*`, `evals/*`, `docs/*`), with one entry per subfolder that deserves it.

## Outputs
**`AUDIT/inventory/MAP.md`** — human-readable: a table per top-level folder
(`path | purpose (one line) | who reads it | last touched | guessable from the name?`), then a section
"Loose-file clusters", then a section "Things a newcomer could not place in 5 minutes". Plain facts, no recommendations
(D05 recommends).

**`AUDIT/inventory/MAP.json`** — the same data for downstream agents:

```json
{"entries": [
  {"path": "project-harness", "kind": "folder",
   "purpose": "one line", "readers": "who/what reads it (humans, loop, make, CI...)",
   "last_touched": "2026-11-10", "guessable_from_name": false,
   "notes": "optional"}
]}
```
`kind` is `folder`, `root-file` or `loose-cluster`. `guessable_from_name` is a boolean: could a newcomer guess the
purpose from the name alone? `last_touched` comes from `measurements/recency.json` (newest file inside, for folders).
Every top-level name from `git ls-files` must appear as an entry's first path component.

Validate: `.venv/Scripts/python.exe project-harness/audit-2026-11/validate.py S2-inventory` until it prints `VALID`.
Last chat message: `DONE S2-inventory: <n> entries`.
