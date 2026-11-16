#!/usr/bin/env python3
"""tools.py -- small helpers the bash runner calls (manifest, scheduling, status, limits).

Subcommands (all print to stdout; the runner reads the output):
    ready <N> [--max-stage S] [--min-stage S]   next runnable ids, or a sentinel line
    status                                      rewrite STATUS.md
    fail <id> <reason>                          count a non-limit failure (2nd one = FAILED)
    running <id> on|off                         mark an agent in flight
    mark <id> fence|blind                       set the violation flag in the agent's json
    runinfo set <key> <value> | get <key>       run-level facts (limit hits, next wake, ...)
    is-limit <logfile>                          exit 0 when the log TAIL is a usage-limit hit
    limit-wait <logfile>                        seconds to sleep, or empty if no reset time given
    inputs <stage>                              write state/_inputs_stage<stage>.json
    reset-running                               clear stale 'running' flags after a crash
    field <id> <col>                            one manifest column (stage|shard|prompt|deps|timeout)
    render <id>                                 assemble logs/<id>.prompt.md, print its path
    plan                                        print dependency waves (read-only; for --dry-run)
    blind-check <logfile>                       print banned-file reads found in a stream-json log

Sentinels from ``ready``: ``IDS a b``, ``WAIT`` (nothing runnable yet), ``BLOCKED <why>``,
``DONE`` (every agent in range is DONE or FAILED).
``ready`` also takes ``--only a,b`` to restrict the scope to those ids.
Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402

AUDIT_DIR = validate.AUDIT_DIR
STATE = AUDIT_DIR / "state"
STAGE_THRESHOLD = 0.70
MAX_ATTEMPTS = 2
LIMIT_RE = re.compile(r"usage limit reached|approaching your usage limit|resets at|rate.?limit exceeded", re.I)
RESET_CLOCK_RE = re.compile(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)?", re.I)
RESET_EPOCH_RE = re.compile(r"\|(\d{10})\b")
TAIL_BYTES = 3000          # only the end of a log: stream-json logs quote repo source mid-file
RESET_PAD_SECS = 300
RESET_CAP_SECS = 8 * 3600


def load_state(agent: str) -> dict:
    """Read state/<agent>.json (empty dict when absent)."""
    p = STATE / f"{agent}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(agent: str, data: dict) -> None:
    """Write state/<agent>.json."""
    STATE.mkdir(exist_ok=True)
    (STATE / f"{agent}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def runinfo(key: str, value: str | None = None) -> str:
    """Get (value None) or set a run-level fact in state/_run.json."""
    p = STATE / "_run.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if value is None:
        return str(data.get(key, ""))
    STATE.mkdir(exist_ok=True)
    p.write_text(json.dumps({**data, key: value}, indent=1), encoding="utf-8")
    return value


def classify(rows: list[dict[str, str]]) -> dict[str, str]:
    """Map agent id -> DONE | FAILED | PENDING (outputs valid beats a stale FAILED flag)."""
    out: dict[str, str] = {}
    for r in rows:
        if not validate.run_checks(r["id"]):
            out[r["id"]] = "DONE"
        elif load_state(r["id"]).get("failed"):
            out[r["id"]] = "FAILED"
        else:
            out[r["id"]] = "PENDING"
    return out


def dep_verdict(dep: str, rows: list[dict[str, str]], st: dict[str, str]) -> str:
    """Return 'ok', 'wait' or a BLOCKED reason for one depends-on token."""
    if dep == "-":
        return "ok"
    if dep.startswith("stage:"):
        members = [r["id"] for r in rows if r["stage"] == dep[6:]]
        if any(st[m] == "PENDING" for m in members):
            return "wait"
        done = sum(1 for m in members if st[m] == "DONE")
        if members and done / len(members) < STAGE_THRESHOLD:
            return f"BLOCKED only {done}/{len(members)} {dep} agents valid (need 70%)"
        return "ok"
    if st.get(dep) == "DONE":
        return "ok"
    return f"BLOCKED required input {dep} FAILED" if st.get(dep) == "FAILED" else "wait"


def cmd_ready(n: int, lo: int, hi: int, only: set[str] | None = None) -> str:
    """Compute the scheduling sentinel line."""
    rows = validate.load_manifest()
    st = classify(rows)
    scope = [r for r in rows if lo <= int(r["stage"]) <= hi and (not only or r["id"] in only)]
    pending = [r for r in scope if st[r["id"]] == "PENDING"]
    if not pending:
        return "DONE"
    ready: list[str] = []
    for r in pending:
        verdicts = [dep_verdict(d, rows, st) for d in r["depends-on"].split(",")]
        blocked = next((v for v in verdicts if v.startswith("BLOCKED")), None)
        if blocked:
            return f"{blocked[:7]} {r['id']}: {blocked[8:]}"
        if all(v == "ok" for v in verdicts):
            ready.append(r["id"])
    if not ready:
        return "WAIT"
    if ready[0].startswith(("S0", "S1")) or load_manifest_prompt(ready[0]) == "@runner":
        return "IDS " + ready[0]            # runner-internal stages run alone
    llm = [i for i in ready if load_manifest_prompt(i) != "@runner"]
    return "IDS " + " ".join(llm[:n])


def load_manifest_prompt(agent: str) -> str:
    """The manifest prompt column for ``agent``."""
    row = validate.row_for(agent)
    return row["prompt"] if row else ""


def cmd_status() -> None:
    """Rewrite STATUS.md from manifest, validation and state files."""
    rows = validate.load_manifest()
    st = classify(rows)
    frozen = load_json(STATE / "frozen.json")
    part1 = [r for r in rows if int(r["stage"]) <= 5]
    p1_done = all(st[r["id"]] != "PENDING" for r in part1)
    p1_ok = st.get("S5-report") == "DONE"
    lines = [
        "# audit-2026-11 STATUS", "",
        f"_Rewritten {datetime.now():%Y-%m-%d %H:%M:%S} by the runner._", "",
        f"- **Frozen at:** `{frozen.get('sha', 'not frozen yet')}` on `{frozen.get('branch', '?')}`"
        f" (mode: {frozen.get('mode', '?')})",
        f"- **Part 1 (stages 0-5):** {'COMPLETE -- answer OWNER_DECISIONS_2026-11.md, then run `run_audit.sh --stage roadmap`' if p1_ok else ('STOPPED, not complete (see FAILED/BLOCKED below)' if p1_done else 'in progress')}",
        f"- **Part 2 (stage 6 roadmap):** {st.get('S6-roadmap', 'PENDING')}",
        f"- **Last usage-limit hit:** {runinfo('last_limit') or 'none'}",
        f"- **Next wake-up:** {runinfo('next_wake') or 'n/a'}",
        f"- **Runner note:** {runinfo('note') or '-'}",
        f"- **Counts:** " + ", ".join(f"{k}={sum(1 for v in st.values() if v == k)}" for k in ("DONE", "FAILED", "PENDING")),
        "", "| agent | stage | state | attempts | flags | last error |", "|---|---|---|---|---|---|",
    ]
    for r in rows:
        s = load_state(r["id"])
        state = "RUNNING" if s.get("running") and st[r["id"]] == "PENDING" else st[r["id"]]
        flags = ",".join(k for k in ("fence_violation", "blind_violation") if s.get(k)) or "-"
        lines.append(f"| {r['id']} | {r['stage']} | {state} | {s.get('attempts', 0)} | {flags} | "
                     f"{str(s.get('last_error', ''))[:90]} |")
    (AUDIT_DIR / "STATUS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_json(p: Path) -> dict:
    """Load a JSON object or {}."""
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cmd_mark(agent: str, flag: str) -> None:
    """Record a violation in state and in the agent's findings json."""
    key = f"{flag}_violation"
    s = load_state(agent)
    save_state(agent, {**s, key: True})
    p = AUDIT_DIR / "findings" / f"{agent}.json"
    data = load_json(p)
    if data:
        p.write_text(json.dumps({**data, key: True}, indent=1), encoding="utf-8")


def tail_text(path: Path) -> str:
    """Last TAIL_BYTES of a log, decoded leniently."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - TAIL_BYTES))
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def limit_wait_secs(text: str, now: datetime | None = None) -> int | None:
    """Seconds until the reset the message names (+5 min), or None when it names none."""
    now = now or datetime.now()
    m = RESET_EPOCH_RE.search(text)
    if m:
        return min(RESET_CAP_SECS, max(60, int(m.group(1)) - int(now.timestamp())) + RESET_PAD_SECS)
    m = RESET_CLOCK_RE.search(text)
    if not m:
        return None
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return min(RESET_CAP_SECS, int((target - now).total_seconds()) + RESET_PAD_SECS)


BANNED_RE = re.compile(r"DECISIONS\.md|ISSUES\.md|ISSUES_RESOLVED|ROADMAP\.md|project-harness[/\\]archive|REVIEW_FINDINGS|"
                       r"REVIEW_2026|OWNER_DECISIONS|review-2026-08|review-fixes|roadmap-review|CODEBASE_REVIEW")
READ_CMD_RE = re.compile(r"(?<![\w-])(cat|head|tail|sed|grep|rg|awk|less|more|Get-Content|type|cp)(?![\w-])")
COUNT_ONLY_RE = re.compile(r"(?<![\w-])wc(?![\w-])|\s-c(?![\w-])|--count|(?<![\w-])ls(?![\w-])")


def blind_hits(logfile: Path) -> list[str]:
    """Banned-file reads in a claude stream-json log (Read paths, and read-ish shell commands)."""
    hits: list[str] = []
    for line in logfile.read_text(encoding="utf-8", errors="replace").splitlines():
        if '"tool_use"' not in line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        for part in (msg.get("message") or {}).get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "tool_use":
                continue
            inp = part.get("input") or {}
            if part.get("name") in {"Read", "Grep", "Glob"}:
                target = f"{inp.get('file_path', '')} {inp.get('path', '')} {inp.get('pattern', '')}"
                if part["name"] != "Grep" or inp.get("path"):
                    target = f"{inp.get('file_path', '')} {inp.get('path', '')}"
                if BANNED_RE.search(target):
                    hits.append(f"{part['name']}: {target.strip()[:160]}")
            elif part.get("name") in {"Bash", "PowerShell"}:
                cmd = str(inp.get("command", ""))
                if BANNED_RE.search(cmd) and READ_CMD_RE.search(cmd) and not COUNT_ONLY_RE.search(cmd):
                    hits.append(f"{part['name']}: {cmd[:160]}")
    return hits


def cmd_render(agent: str) -> str:
    """Assemble the agent's full prompt (common + own, variables substituted)."""
    row = validate.row_for(agent)
    assert row, f"unknown agent {agent}"
    stage = int(row["stage"])
    common = (AUDIT_DIR / "prompts" / "_common.md").read_text(encoding="utf-8")
    if stage >= 4:
        common = re.sub(r"<!--BLIND-->.*?<!--/BLIND-->", "", common, flags=re.S)
    if stage != 3:
        common = re.sub(r"<!--S3-->.*?<!--/S3-->", "", common, flags=re.S)
    body = (AUDIT_DIR / row["prompt"]).read_text(encoding="utf-8")
    scope = "\n".join(f"- `{p}`" for p in row["shard"].split(";"))
    frozen = load_json(STATE / "frozen.json")
    subs = {"AGENT_ID": agent, "DIM": agent[:3], "STAGE": row["stage"], "SHARD": agent[4:] or "all",
            "SCOPE": scope, "SHA": frozen.get("sha", "unknown"), "DATE": datetime.now().strftime("%Y-%m-%d")}
    text = common + "\n\n---\n\n" + body
    for k, v in subs.items():
        text = text.replace("{{" + k + "}}", v)
    out = AUDIT_DIR / "logs" / f"{agent}.prompt.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return str(out)


def cmd_plan() -> str:
    """Dependency waves from the manifest alone (no state, no validation, no writes)."""
    rows = validate.load_manifest()
    placed: dict[str, int] = {}
    waves: list[list[str]] = []
    remaining = list(rows)
    while remaining:
        wave = []
        for r in remaining:
            ok = True
            for d in r["depends-on"].split(","):
                need = [x["id"] for x in rows if x["stage"] == d[6:]] if d.startswith("stage:") else ([] if d == "-" else [d])
                ok = ok and all(n in placed for n in need)
            if ok:
                wave.append(r["id"])
        if not wave:
            return "CYCLE or missing dependency among: " + ", ".join(r["id"] for r in remaining)
        for i in wave:
            placed[i] = len(waves)
        waves.append(wave)
        remaining = [r for r in remaining if r["id"] not in placed]
    return "\n".join(f"wave {i}: {' '.join(w) if len(w) < 12 else ' '.join(w[:6]) + f' ... ({len(w)} agents)'}" for i, w in enumerate(waves))


COLS = {"stage": "stage", "shard": "shard", "prompt": "prompt", "deps": "depends-on", "timeout": "timeout_min"}


def cmd_inputs(stage: str) -> None:
    """Write which upstream agents are valid / failed, for a stage's agents to read."""
    rows = validate.load_manifest()
    st = classify(rows)
    upstream = [r["id"] for r in rows if int(r["stage"]) < int(stage) and r["prompt"] != "@runner"]
    payload = {"valid": [i for i in upstream if st[i] == "DONE"],
               "failed_or_missing": [i for i in upstream if st[i] != "DONE"]}
    STATE.mkdir(exist_ok=True)
    (STATE / f"_inputs_stage{stage}.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")


def main(argv: list[str]) -> int:
    """CLI dispatcher."""
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "ready":
        opts = dict(zip(rest[1::2], rest[2::2]))
        only = set(opts["--only"].split(",")) if opts.get("--only") else None
        print(cmd_ready(int(rest[0]), int(opts.get("--min-stage", 0)), int(opts.get("--max-stage", 5)), only))
    elif cmd == "status":
        cmd_status()
    elif cmd == "fail":
        s = load_state(rest[0])
        attempts = int(s.get("attempts", 0)) + 1
        save_state(rest[0], {**s, "attempts": attempts, "last_error": " ".join(rest[1:]),
                             "failed": attempts >= MAX_ATTEMPTS, "running": False})
    elif cmd == "running":
        save_state(rest[0], {**load_state(rest[0]), "running": rest[1] == "on"})
    elif cmd == "mark":
        cmd_mark(rest[0], rest[1])
    elif cmd == "runinfo":
        out = runinfo(rest[1], rest[2] if rest[0] == "set" else None)
        print(out if rest[0] == "get" else "")
    elif cmd == "is-limit":
        return 0 if LIMIT_RE.search(tail_text(Path(rest[0]))) else 1
    elif cmd == "limit-wait":
        secs = limit_wait_secs(tail_text(Path(rest[0])))
        print("" if secs is None else secs)
    elif cmd == "inputs":
        cmd_inputs(rest[0])
    elif cmd == "count-done":
        print(sum(1 for v in classify(validate.load_manifest()).values() if v == "DONE"))
    elif cmd == "apply-flags":
        for flag in ("fence", "blind"):
            if load_state(rest[0]).get(f"{flag}_violation"):
                cmd_mark(rest[0], flag)
    elif cmd == "field":
        row = validate.row_for(rest[0])
        print(row[COLS[rest[1]]] if row else "")
    elif cmd == "render":
        print(cmd_render(rest[0]))
    elif cmd == "plan":
        print(cmd_plan())
    elif cmd == "blind-check":
        print(chr(10).join(blind_hits(Path(rest[0]))))
    elif cmd == "reset-running":
        for r in validate.load_manifest():
            if load_state(r["id"]).get("running"):
                save_state(r["id"], {**load_state(r["id"]), "running": False})
    else:
        print(f"unknown subcommand {cmd}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
