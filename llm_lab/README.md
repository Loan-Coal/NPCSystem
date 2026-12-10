# `llm_lab/` — LLM experiments without the game stack

Measures the engine's LLM offline: which judge to trust, which model to ship, which prompt text matters.

## Belongs here

- `golden/` — review batches and the human labels given to them. Labels are only ever added.
  Labelled scenes are frozen in `golden/batch_NN_scenes.jsonl`: change one by adding a new variant id, never by editing it.
- `prompts/`, `runs/` — judge prompts, every verdict a judge gave and every replayed reply.
- `training/` — invented worlds and target outputs to train on. Never the demo or eval worlds.
- Judge, model and prompt experiments, and the documents used for human review.

## Does not belong here

Runtime code and prompts live in `src/npc_engine/`. The live-stack eval harness lives in `evals/`.
Generated PDFs go to `llm_lab/out/`, which git ignores.

## Entry points

- `python -m llm_lab review-pdf` — build the blind review PDF (needs XeLaTeX).
- `python -m llm_lab save-labels FILE --batch N` — check a JSONL file of verdicts; add `--confirmed` to store it, `--correct` to change stored ones.
- `python -m llm_lab todo-pdf` — one PDF of every reply still to label, blind integer ids (`golden/todo_ids.json`, append-only); rebuilt after each round.
- `python -m llm_lab save-todo FILE` — store labels given by to-do id (`{"item": 12, ...}`), all or none; add `--confirmed`.
- `python -m llm_lab target-batch` — freeze the written targets no batch holds yet as the next batch (keys `scene@opus-<hash>`).
- `python -m llm_lab freeze-batch N` — one-off: snapshot an older batch's scenes after proving the ladders still match what the models saw.
- `python -m llm_lab check-golden` — fail if a labelled scene was edited or deleted, or a label has no snapshot.
- `python -m llm_lab judge MODEL` — run a judge (needs Ollama); it continues where it stopped.
- `python -m llm_lab replay MODEL` — play saved scenes without chat history, using the engine's prompt.
- `python -m llm_lab judge-report` — compare judges with the human labels.
- `python -m llm_lab.training` — check the training examples and build their review PDF.
