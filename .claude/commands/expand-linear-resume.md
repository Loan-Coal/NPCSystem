---
description: Sent by scripts/expand_loop.sh to continue a worker session that ended without a status token or was cut off by a usage limit. Not for interactive use.
---

# Continue your task

The loop driver has resumed this same session, in the same worktree, with your edits as you left
them. Do not start over, and do not re-read what you have already read. The worker contract at the
start of this session is still binding, its three rules included. If this turn also ends without a
token, the task is blocked.

1. `git status --porcelain` and `git log --oneline -3`: what is done, what is not.
2. **Anything you started in the background is dead.** Never background anything.
3. Finish the task **in the foreground, inside this turn**: targeted tests,
   `python scripts/quiet_gate.py` (wait for it), then ONE commit with the `Loop-Task: <TASK>` and
   `Loop-Status: TASK_COMPLETE` trailers. Never tick the roadmap.
4. If it cannot be finished (a command that outlives the session, a missing prerequisite), leave a
   clean tree: `git checkout -- . && git clean -fd`. Then emit
   `AUTO_STATUS: HALT blocked-prerequisite <what>`.
5. Confirm `git status --porcelain` prints nothing.

The **last line** of your response must be exactly one bare status token from the contract, with no
backticks and nothing after it.
