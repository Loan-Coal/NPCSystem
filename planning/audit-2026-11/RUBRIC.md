# Rubric — one definition for every agent

## Severity
| | Meaning | Test |
|---|---|---|
| **P0** | Broken or unsafe today | A studio integrating, or a player, can hit it now: data loss, auth bypass, injection, a gate that is green while the thing it guards is broken. |
| **P1** | Will block or badly slow the feature push | Makes the next engine / backend / prompt / demo change materially harder or riskier. |
| **P2** | Real cost, not blocking | Extra code to read, duplicated concept, misleading doc, slow clone-to-demo. |
| **P3** | Polish | Naming, ordering, small tidy-ups. |

## Effort (one loop session = one task)
**S** under 1 hour · **M** under 1 day · **L** over 1 day (propose how to split it).

## Confidence
- **high** — you read the code or ran a command and the evidence proves it.
- **medium** — strong signal, one link in the chain unverified.
- **low** — suspicion. Say what would confirm it. Low-confidence deletions need `action: decide`.

## Evidence (at least one item, measured beats asserted)
- `path/to/file.py:123` or `path/to/file.py:123-140`
- a repo path with no line (folder or whole file)
- `measurements/<file>#<key>` — a number or row the runner measured

"The test exists" is not evidence. "I ran X and it printed Y" and "I traced the call site from A to B" are.

## Actions
`delete | merge | move | rename | rewrite | split | simplify | add-gate | add-test | document | decide`.
Git history is the archive: propose **delete**, never "move to archive/". An existing `archive/`
folder is itself a candidate for delete.

## Finding shape
See `finding.schema.json`. Per agent: `findings/<id>.json` plus `findings/<id>.md` (≤600 words:
top findings, what you could not check, and why).

`loc_delta_estimate` — signed integer of non-test LOC the proposal adds (+) or removes (−).
`challenges_rule` — null, or "<rule or DEC id>: why it is wrong or too costly".
`needs_decision` — null, or the question the owner must answer before this can become a task.
Use it for anything needing taste, a public-interface change, a graph-schema change, a new
dependency, or a deletion you cannot prove safe.

## The legibility bar
A new engineer can say what every top-level folder is for in 5 minutes, and no folder is a heap
of loose files. "Heap" is judged by `measurements/loose_files.json`, not by feel.
