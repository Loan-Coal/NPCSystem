# `prompts/` — LLM prompt templates (eval harness only)

Versioned YAML prompt templates used by the **eval harness** and judge scripts.
Runtime engine prompts live in `src/npc_engine/prompts/`; nothing here is loaded at
server start.

## Belongs here

- `canned/` — per-NPC canned prompts for eval scenarios.
- `eval/` — judge prompts (`tone_judge.yaml`, etc.).
- Top-level YAML files — default and per-role system prompts for eval runs.

## Does not belong here

Runtime prompts used by the server live in `src/npc_engine/prompts/`.
No Python code belongs here.

## Entry points

`prompts/eval/tone_judge.yaml` — the tone-judge prompt (most referenced judge).

## Read more

- `evals/` — the eval harness that loads these prompts
- `planning/CLAUDE.md` — the rule: no prompt strings outside `prompts/`
