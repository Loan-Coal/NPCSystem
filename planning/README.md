# `planning/` — project working memory

No product code lives here. Auto-loaded via `CLAUDE.md` → `ROADMAP.md` → task.

**Start with [`CLAUDE.md`](CLAUDE.md).** Its *Orientation* table is the canonical
index; this file maps the folder.

## The four live ledgers

| File | Why |
|---|---|
| `ROADMAP.md` | What to work on next. Canonical. Everything else defers to it. |
| `ISSUES.md` | Open issues only. Fixed ones move to `archive/ISSUES_RESOLVED.md`. |
| `DECISIONS.md` | Architecture decisions and open questions. |
| `PATTERNS.md` | Reusable patterns, added on second use. |

`CLAUDE.md` names these as the **only** copies — never create root-level duplicates.

## Folders

| Folder | What it is |
|---|---|
| `archive/` | Retired docs: `ISSUES_RESOLVED.md`, superseded roadmaps, old reviews. |
| `proposals/` | Historical `PROJECT_PLAN_v1.*.xml` and an older phase 0–13 roadmap. |
| `evidence/` | Owner-run gate evidence files, referenced by T-task specs. |

## Not in git — local artifacts only

`logs/`, `overnight_logs/`, `.loop-logs/`, `.loop-state/` and `PROMPT_*.md` are
gitignored and absent from a fresh clone. Do not commit them.
