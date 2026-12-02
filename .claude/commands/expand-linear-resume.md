---
description: Sent by scripts/expand_loop.sh, once, to a /expand-linear-next worker session that ended without a status token. Finish the task's contract and print the token. Not for interactive use.
---

# /expand-linear-resume

Your previous turn in this session ended **without** the bare `AUTO_STATUS:` line that
`/expand-linear-next` requires. The loop driver has resumed this same session **once** to let
you finish. It will not resume it again: if this turn also ends without a token, your task halts.

Do not start the task over. Look at where you are and finish the `/expand-linear-next`
contract, which is still binding (all three of its "rules that lose nights" included — no
ledger edits, no `make check`, no Docker unless the task needs the eval stack):

1. `git status --porcelain` and `git log --oneline -3`: what is done, what is not.
2. **Anything you started in the background is dead.** Do not restart it in the background
   either. Never background anything: no `run_in_background`, no `&`, no `nohup`, no
   `start`, no waiting on a job.
3. If the task can still be finished **in the foreground, inside this turn**, finish it:
   targeted tests, `make check-fast` in the foreground (wait for it), then ONE commit with the
   `Loop-Task: <TASK>` and `Loop-Status: TASK_COMPLETE` trailers. Never tick the roadmap.
4. If it cannot (a command that outlives the session, a lost connection, a missing
   prerequisite), leave a clean tree: `git checkout -- . && git clean -fd`. Then emit
   `AUTO_STATUS: HALT blocked-prerequisite <what>`.
5. Confirm `git status --porcelain` prints nothing.

The **last line** of your response must be exactly one bare status token from the
`/expand-linear-next` output contract, with no backticks and nothing after it.
