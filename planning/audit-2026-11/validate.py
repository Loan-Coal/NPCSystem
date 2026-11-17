#!/usr/bin/env python3
"""validate.py -- decide whether one audit agent's outputs are complete and well-formed.

Usage:
    validate.py <agent-id> [--quiet]      exit 0 = valid ("done"), 1 = invalid (reasons printed)
    validate.py --list-findings           print every finding id from valid Stage 3 outputs

Stdlib only (jsonschema is not installed in .venv); the rules mirror finding.schema.json.
An agent is *done* exactly when this returns 0, which is what makes the runner resumable.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

AUDIT_DIR = Path(__file__).resolve().parent
REPO = AUDIT_DIR.parent.parent
MD_WORD_CAP = 650          # spec says 600; 8% slack so a miscount does not cost a 60-min retry
EVIDENCE_MISS_CAP = 0.25   # more than this fraction of unresolvable evidence paths = invalid
COVERAGE_MIN = 0.90

SEVERITY = {"P0", "P1", "P2", "P3"}
EFFORT = {"S", "M", "L"}
CONFIDENCE = {"high", "medium", "low"}
ACTIONS = {"delete", "merge", "move", "rename", "rewrite", "split", "simplify",
           "add-gate", "add-test", "document", "decide"}
VERDICTS = {"confirmed", "refuted", "needs-care"}
CHALLENGED_ACTIONS = {"delete", "merge", "move", "rename"}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_+-]*-[0-9]{3}$")
EVID_LINE_RE = re.compile(r"^(?P<path>[^\s:#][^:#]*?):(?P<line>\d+)(?:-\d+)?$")
EVID_MEAS_RE = re.compile(r"^measurements/(?P<file>[^#\s]+)#\S+$")
FINDING_KEYS = {"id", "dimension", "title", "severity", "effort", "confidence", "evidence",
                "action", "proposal", "loc_delta_estimate", "challenges_rule", "needs_decision"}


def load_manifest() -> list[dict[str, str]]:
    """Parse manifest.tsv into a list of row dicts, in run order."""
    lines = (AUDIT_DIR / "manifest.tsv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split("\t")
    return [dict(zip(header, ln.split("\t"))) for ln in lines[1:] if ln.strip()]


def row_for(agent: str) -> dict[str, str] | None:
    """Return the manifest row for ``agent`` or None."""
    return next((r for r in load_manifest() if r["id"] == agent), None)


def words(path: Path) -> int:
    """Whitespace-token count of a text file."""
    return len(re.findall(r"\S+", path.read_text(encoding="utf-8", errors="replace")))


def read_json(path: Path, errs: list[str]) -> object | None:
    """Load JSON, appending a reason to ``errs`` on any failure."""
    if not path.is_file():
        errs.append(f"missing {path.relative_to(AUDIT_DIR).as_posix()}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errs.append(f"{path.name} is not valid JSON: {exc}")
        return None


def evidence_resolves(item: str) -> bool:
    """True when an evidence string points at something that exists in the frozen tree."""
    m = EVID_MEAS_RE.match(item)
    if m:
        return (AUDIT_DIR / "measurements" / m.group("file")).is_file()
    m = EVID_LINE_RE.match(item)
    target = m.group("path") if m else item
    return (REPO / target.strip().rstrip("/")).exists()


def evidence_shape_ok(item: object) -> bool:
    """True when ``item`` is a plausible file:line, measurements ref, or repo path."""
    if not isinstance(item, str) or not item.strip() or len(item) > 300:
        return False
    return not re.search(r"[\r\n]", item)


def check_enums(f: dict, fid: object, errs: list[str]) -> None:
    """Check the four closed-vocabulary fields of one finding."""
    for key, allowed in (("severity", SEVERITY), ("effort", EFFORT),
                         ("confidence", CONFIDENCE), ("action", ACTIONS)):
        if f[key] not in allowed:
            errs.append(f"{fid}: {key} must be one of {sorted(allowed)}")


def check_finding(f: object, agent: str, dim: str, errs: list[str]) -> None:
    """Append rule violations of one finding to ``errs``."""
    if not isinstance(f, dict):
        errs.append("a finding is not an object")
        return
    fid = f.get("id", "<no id>")
    if set(f) - FINDING_KEYS:
        errs.append(f"{fid}: unknown keys {sorted(set(f) - FINDING_KEYS)}")
    if FINDING_KEYS - set(f):
        errs.append(f"{fid}: missing keys {sorted(FINDING_KEYS - set(f))}")
        return
    if not (isinstance(fid, str) and ID_RE.match(fid) and fid.startswith(agent + "-")):
        errs.append(f"{fid}: id must be {agent}-NNN")
    if f["dimension"] != dim:
        errs.append(f"{fid}: dimension must be {dim}")
    if not (isinstance(f["title"], str) and 8 <= len(f["title"]) <= 160):
        errs.append(f"{fid}: title must be 8-160 chars")
    check_enums(f, fid, errs)
    ev = f["evidence"]
    if not (isinstance(ev, list) and ev and all(evidence_shape_ok(e) for e in ev)):
        errs.append(f"{fid}: evidence must be a non-empty list of file:line / path / measurements ref")
    if not (isinstance(f["proposal"], str) and len(f["proposal"]) >= 12):
        errs.append(f"{fid}: proposal must be a concrete sentence")
    if not (isinstance(f["loc_delta_estimate"], int) and not isinstance(f["loc_delta_estimate"], bool)):
        errs.append(f"{fid}: loc_delta_estimate must be an integer")
    for key in ("challenges_rule", "needs_decision"):
        if f[key] is not None and not (isinstance(f[key], str) and f[key].strip()):
            errs.append(f"{fid}: {key} must be null or a non-empty string")
    if f["action"] == "decide" and not f["needs_decision"]:
        errs.append(f"{fid}: action 'decide' requires needs_decision")


def check_md(path: Path, lo: int, hi: int, errs: list[str]) -> None:
    """Require a markdown summary between ``lo`` and ``hi`` words."""
    if not path.is_file():
        errs.append(f"missing {path.relative_to(AUDIT_DIR).as_posix()}")
        return
    n = words(path)
    if n > hi:
        errs.append(f"{path.name} has {n} words (cap 600)")
    if n < lo:
        errs.append(f"{path.name} has {n} words; say what you found and could not check")


def check_envelope(data: object, agent: str, dim: str, errs: list[str]) -> bool:
    """Validate the findings-json envelope; return True when findings can be walked."""
    if not isinstance(data, dict):
        errs.append("findings json must be an object")
        return False
    for key in ("agent", "dimension", "shard", "findings", "could_not_check"):
        if key not in data:
            errs.append(f"envelope missing '{key}'")
    if errs:
        return False
    if data["agent"] != agent or data["dimension"] != dim:
        errs.append(f"envelope agent/dimension must be {agent}/{dim}")
    if not isinstance(data["findings"], list):
        errs.append("findings must be a list")
        return False
    if not (isinstance(data["could_not_check"], list)
            and all(isinstance(x, str) for x in data["could_not_check"])):
        errs.append("could_not_check must be a list of strings")
    return True


def validate_findings(agent: str, errs: list[str]) -> None:
    """Stage 3: findings/<agent>.json + findings/<agent>.md."""
    dim = agent[:3]
    data = read_json(AUDIT_DIR / "findings" / f"{agent}.json", errs)
    check_md(AUDIT_DIR / "findings" / f"{agent}.md", 60, MD_WORD_CAP, errs)
    if data is None or not check_envelope(data, agent, dim, errs):
        return
    seen: set[object] = set()
    for f in data["findings"]:
        check_finding(f, agent, dim, errs)
        fid = f.get("id") if isinstance(f, dict) else None
        if fid in seen:
            errs.append(f"duplicate id {fid}")
        seen.add(fid)
    items = [e for f in data["findings"] if isinstance(f, dict)
             for e in f.get("evidence", []) if isinstance(e, str)]
    missing = [e for e in items if not evidence_resolves(e)]
    if items and len(missing) / len(items) > EVIDENCE_MISS_CAP:
        errs.append(f"{len(missing)}/{len(items)} evidence items do not resolve, e.g. {missing[:3]}")
    note = AUDIT_DIR / "findings" / f"{agent}.validation.txt"
    note.write_text(("unresolved evidence:\n" + "\n".join(missing) + "\n") if missing else "ok\n",
                    encoding="utf-8")


def tracked_top_level() -> set[str]:
    """Top-level names of every tracked path in the tree."""
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True)
    return {ln.split("/", 1)[0] for ln in out.stdout.splitlines() if ln}


def validate_inventory(errs: list[str]) -> None:
    """Stage 2: inventory/MAP.md + inventory/MAP.json."""
    md = AUDIT_DIR / "inventory" / "MAP.md"
    if not md.is_file() or words(md) < 150:
        errs.append("inventory/MAP.md missing or under 150 words")
    data = read_json(AUDIT_DIR / "inventory" / "MAP.json", errs)
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list) or not data["entries"]:
        errs.append("MAP.json needs a non-empty 'entries' list")
        return
    need = {"path", "kind", "purpose", "readers", "last_touched", "guessable_from_name"}
    for e in data["entries"]:
        if not isinstance(e, dict) or need - set(e):
            errs.append("MAP.json entry is not an object with " + ", ".join(sorted(need)))
            return
        if e["kind"] not in {"folder", "root-file", "loose-cluster"}:
            errs.append(f"{e['path']}: kind must be folder | root-file | loose-cluster")
            return
        if not isinstance(e["guessable_from_name"], bool):
            errs.append(f"{e['path']}: guessable_from_name must be boolean")
            return
    have = {str(e["path"]).strip("/").split("/", 1)[0] for e in data["entries"]}
    top = tracked_top_level()
    if len(top & have) / max(len(top), 1) < COVERAGE_MIN:
        errs.append(f"MAP.json covers {len(top & have)}/{len(top)} top-level names; "
                    f"missing {sorted(top - have)[:8]}")


def all_findings() -> dict[str, dict]:
    """Map finding id -> finding for every Stage 3 agent whose outputs validate."""
    found: dict[str, dict] = {}
    for row in load_manifest():
        if row["stage"] != "3" or run_checks(row["id"]):
            continue
        data = json.loads((AUDIT_DIR / "findings" / f"{row['id']}.json").read_text(encoding="utf-8"))
        for f in data["findings"]:
            found[f["id"]] = f
    return found


def check_challenge_entry(short: str, e: object, findings: dict[str, dict], errs: list[str]) -> str | None:
    """Validate one C1 verdict or C2 tag entry; return its finding id, or None on error."""
    if not isinstance(e, dict) or e.get("finding_id") not in findings:
        errs.append(f"{short}.json entry names an unknown finding: "
                    f"{e.get('finding_id') if isinstance(e, dict) else e}")
        return None
    fid = e["finding_id"]
    if short == "C1":
        if e.get("verdict") not in VERDICTS or not (isinstance(e.get("evidence"), list) and e["evidence"]):
            errs.append(f"{fid}: verdict must be one of {sorted(VERDICTS)} with evidence")
            return None
    elif not (isinstance(e.get("tags"), list) and "weakens_open_task" in e):
        errs.append(f"{fid}: needs a 'tags' list and 'weakens_open_task'")
        return None
    return fid


def validate_challenge(agent: str, errs: list[str]) -> None:
    """Stage 4: challenge/C1.json (verdicts) or challenge/C2.json (tags) plus the .md."""
    short = agent[:2]
    check_md(AUDIT_DIR / "challenge" / f"{short}.md", 60, MD_WORD_CAP, errs)
    data = read_json(AUDIT_DIR / "challenge" / f"{short}.json", errs)
    key = "verdicts" if short == "C1" else "tags"
    if data is None:
        return
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        errs.append(f"{short}.json needs a '{key}' list")
        return
    findings = all_findings()
    required = {f for f in findings if short == "C2" or findings[f]["action"] in CHALLENGED_ACTIONS}
    covered: set[str] = set()
    for e in data[key]:
        fid = check_challenge_entry(short, e, findings, errs)
        if fid is None:
            return
        covered.add(fid)
    if required and len(covered & required) / len(required) < COVERAGE_MIN:
        errs.append(f"{short}.json covers {len(covered & required)}/{len(required)} required findings")


def validate_report(errs: list[str]) -> None:
    """Stage 5: REPORT.md and OWNER_DECISIONS_2026-11.md."""
    rep = AUDIT_DIR / "REPORT.md"
    if not rep.is_file() or words(rep) < 400:
        errs.append("REPORT.md missing or under 400 words")
    else:
        low = rep.read_text(encoding="utf-8").lower()
        for need in ("executive summary", "target repo layout", "challenged rules", "could not check"):
            if need not in low:
                errs.append(f"REPORT.md lacks a '{need}' section")
    od = AUDIT_DIR / "OWNER_DECISIONS_2026-11.md"
    if not od.is_file():
        errs.append("missing OWNER_DECISIONS_2026-11.md")
        return
    text = od.read_text(encoding="utf-8")
    if "blank answer means undecided" not in text.lower():
        errs.append("OWNER_DECISIONS must state 'a blank answer means undecided'")
    entries = re.split(r"(?m)^## ", text)[1:]
    if not entries:
        errs.append("OWNER_DECISIONS has no '## ' entries")
    for ent in entries:
        title = ent.splitlines()[0][:60]
        for field in ("**Context:**", "**Options:**", "**Recommended default:**",
                      "**Unblocks:**", "**Answer:**"):
            if field not in ent:
                errs.append(f"decision '{title}' lacks {field}")


def validate_runner_stage(stage: str, errs: list[str]) -> None:
    """Stages 0, 1 and 6 leave marker files rather than agent output."""
    if stage == "0":
        data = read_json(AUDIT_DIR / "state" / "frozen.json", errs)
        if isinstance(data, dict) and not re.fullmatch(r"[0-9a-f]{40}", str(data.get("sha", ""))):
            errs.append("frozen.json has no valid sha")
    elif stage == "1":
        data = read_json(AUDIT_DIR / "measurements" / "index.json", errs)
        if isinstance(data, dict) and data.get("complete") is not True:
            errs.append("measurements/index.json is not marked complete")
    else:
        marker = AUDIT_DIR / "roadmap" / "STAGE6.md"
        if not marker.is_file():
            errs.append("missing roadmap/STAGE6.md")
            return
        low = marker.read_text(encoding="utf-8").lower()
        for need in ("tasks added", "waiting on owner", "decisions recorded"):
            if need not in low:
                errs.append(f"STAGE6.md lacks '{need}'")


def run_checks(agent: str) -> list[str]:
    """Return the list of reasons ``agent`` is not done (empty = done)."""
    row = row_for(agent)
    if row is None:
        return [f"unknown agent {agent}"]
    errs: list[str] = []
    stage = row["stage"]
    if stage in {"0", "1", "6"}:
        validate_runner_stage(stage, errs)
    elif stage == "2":
        validate_inventory(errs)
    elif stage == "3":
        validate_findings(agent, errs)
    elif stage == "4":
        validate_challenge(agent, errs)
    else:
        validate_report(errs)
    return errs


def main(argv: list[str]) -> int:
    """CLI entry."""
    if argv and argv[0] == "--list-findings":
        print("\n".join(sorted(all_findings())))
        return 0
    if not argv:
        print(__doc__)
        return 2
    errs = run_checks(argv[0])
    if "--quiet" not in argv:
        for e in errs:
            print(f"INVALID {argv[0]}: {e}")
        if not errs:
            print(f"VALID {argv[0]}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
