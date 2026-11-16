#!/usr/bin/env python3
"""measure.py -- Stage 1 of audit-2026-11: deterministic measurements, no LLM.

Usage: measure.py [--only name[,name]] [--force] [--skip-slow]

Every measurement writes measurements/<file> carrying the command that produced it
("# command:" header in text files, "_command" key in json). measurements/index.json records
ran / skipped / failed per measurement and flips "complete": true at the end. A measurement
already recorded "ok" is skipped on re-run unless --force, so a crashed Stage 1 resumes.
Run with the repo's .venv python so ruff / mypy / pytest / vulture resolve.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

AUDIT_DIR = Path(__file__).resolve().parent
REPO = AUDIT_DIR.parent.parent
OUT = AUDIT_DIR / "measurements"
PY = sys.executable
LOOSE_DIR_THRESHOLD = 12          # files directly in one folder before it is called a heap
STALE_DAYS = 60
MAX_SCAN_BYTES = 600_000
CODE_EXT = {".py", ".sh", ".js", ".ts", ".tsx", ".html", ".css", ".cpp", ".h", ".cypher", ".ps1", ".bat"}
CONF_EXT = {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".tsv", ".txt", ".env"}
RULE1_TREES = ("src/npc_engine", "scripts", "evals", "demo_game")
INDEX: dict[str, dict] = {}


def sh(cmd: list[str], timeout: int = 600, env: dict | None = None) -> tuple[int, str]:
    """Run a command in the repo; return (rc, combined output). rc 124 = timeout."""
    import os
    try:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", env={**os.environ, **(env or {})})
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as exc:
        return 124, f"TIMEOUT after {timeout}s\n{exc.stdout or ''}"
    except OSError as exc:
        return 127, f"could not run: {exc}"


def tracked() -> list[str]:
    """Every tracked path (posix), excluding the audit's own tree."""
    _, out = sh(["git", "ls-files"])
    return [p for p in out.splitlines() if p and not p.startswith("project-harness/audit-2026-11/")]


def is_test(path: str) -> bool:
    """Test code by location or name."""
    name = path.rsplit("/", 1)[-1]
    return (path.startswith(("tests/", "e2e/")) or "/tests/" in path or name.startswith("test_")
            or name == "conftest.py" or name.endswith("_test.py"))


def read_lines(path: str) -> list[str] | None:
    """File lines, or None when unreadable / binary / too large."""
    p = REPO / path
    try:
        if p.stat().st_size > MAX_SCAN_BYTES * 4:
            return None
        return p.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def save_text(name: str, command: str, body: str, rc: int | None = None) -> None:
    """Write a text measurement with its provenance header."""
    OUT.mkdir(exist_ok=True)
    head = f"# command: {command}\n" + (f"# exit: {rc}\n" if rc is not None else "") + f"# at: {datetime.now():%Y-%m-%d %H:%M:%S}\n\n"
    (OUT / name).write_text(head + body, encoding="utf-8")


def save_json(name: str, command: str, data: dict) -> None:
    """Write a json measurement with a _command key."""
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps({"_command": command, **data}, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- measurements
def m_facts() -> str:
    """Repo facts."""
    _, sha = sh(["git", "rev-parse", "HEAD"])
    _, br = sh(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    _, cd = sh(["git", "log", "-1", "--format=%cI"])
    save_json("repo_facts.json", "git rev-parse / git log -1", {
        "sha": sha.strip(), "branch": br.strip(), "commit_date": cd.strip(),
        "measured_on": date.today().isoformat(), "python": sys.version.split()[0],
        "tracked_files": len(tracked())})
    return "ok"


def m_make_check() -> str:
    """Full `make check`."""
    t = time.time()
    rc, out = sh(["make", "check"], timeout=5400)
    save_text("make_check.txt", "make check", f"# duration_s: {int(time.time() - t)}\n{out}", rc)
    return "ok" if rc != 124 else "failed: timeout"


def m_make_help() -> str:
    """`make help` (CLAUDE.md names it) plus the real target count."""
    rc, out = sh(["make", "help"], timeout=60)
    text = (REPO / "Makefile").read_text(encoding="utf-8", errors="replace")
    targets = sorted(set(re.findall(r"(?m)^([A-Za-z0-9][A-Za-z0-9_.-]*):(?!=)", text)))
    body = (f"`make help` exit {rc}: {out.strip()[:300]}\n\nhelp target exists: {'help' in targets}\n"
            f"Makefile lines: {len(text.splitlines())}\nTARGET_COUNT: {len(targets)}\n\n" + "\n".join(targets))
    save_text("make_help.txt", "make help; scan Makefile for ^target:", body, rc)
    return "ok"


def m_tests_cov() -> str:
    """Unit + demo tests with coverage; summarise per top-level source folder."""
    cov = OUT / "coverage.json"
    cmd = [PY, "-m", "pytest", "tests/unit", "demo_game/tests", "-q", "-n", "4", "-p", "no:cacheprovider",
           "--cov=npc_engine", "--cov=evals", "--cov=demo_game", f"--cov-report=json:{cov}", "--cov-report="]
    t = time.time()
    rc, out = sh(cmd, timeout=3600, env={"COVERAGE_FILE": str(OUT / ".coverage")})
    save_text("tests_unit.txt", " ".join(cmd), f"# duration_s: {int(time.time() - t)}\n{out[-20000:]}", rc)
    if not cov.is_file():
        return "failed: no coverage.json"
    files = json.loads(cov.read_text(encoding="utf-8"))["files"]
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for f, d in files.items():
        parts = f.replace("\\", "/").split("/")
        key = "/".join(parts[:3]) if parts[0] == "src" else "/".join(parts[:2] if len(parts) > 2 else parts[:1])
        agg[key][0] += d["summary"]["covered_lines"]
        agg[key][1] += d["summary"]["num_statements"]
    per = {k: {"covered": c, "statements": s, "percent": round(100 * c / s, 1) if s else None}
           for k, (c, s) in sorted(agg.items())}
    save_json("coverage_by_tree.json", "summarised from coverage.json", {"by_tree": per})
    return "ok"


def m_integration() -> str:
    """Integration tests only when the live Neo4j is safe to touch; else record why not."""
    rc, out = sh(["docker", "ps", "--format", "{{.Names}} {{.Status}}"], timeout=30)
    names = out.lower()
    if rc != 0:
        reason = "docker not reachable"
    elif "npcsystem-eval-" in names:
        reason = "eval stack containers are running: a corpus freeze or generation may be in progress"
    elif "npcsystem-neo4j-1" not in names:
        reason = "the default (live) Neo4j container is not running"
    else:
        reason = ""
    if reason:
        save_json("integration.json", "docker ps", {"ran": False, "reason": reason, "integration_allowed": False})
        return "skipped: " + reason
    cmd = [PY, "-m", "pytest", "tests/integration", "-q", "--tb=no", "-rf", "-p", "no:cacheprovider"]
    rc, out = sh(cmd, timeout=3600)
    save_text("integration.txt", " ".join(cmd), out[-20000:], rc)
    save_json("integration.json", " ".join(cmd), {"ran": True, "exit": rc, "integration_allowed": True})
    return "ok"


def loc_class(path: str) -> str | None:
    """Bucket a tracked file for LOC counting."""
    ext = Path(path).suffix.lower()
    if is_test(path):
        return "test"
    if ext in CODE_EXT:
        return "code"
    if ext in CONF_EXT:
        return "config"
    return "docs" if ext in {".md", ".rst"} else None


def m_loc() -> str:
    """Non-test LOC per top-level folder, per Rule-1 tree, and file counts per directory."""
    top: dict[str, Counter] = defaultdict(Counter)
    trees: Counter = Counter()
    per_dir: Counter = Counter()
    for p in tracked():
        per_dir[p.rsplit("/", 1)[0] if "/" in p else "."] += 1
        cls = loc_class(p)
        lines = read_lines(p) if cls else None
        if lines is None:
            continue
        n = sum(1 for ln in lines if ln.strip())
        folder = p.split("/", 1)[0] if "/" in p else "(root files)"
        top[folder][f"{cls}_loc"] += n
        top[folder]["files"] += 1
        if cls == "code" and Path(p).suffix == ".py":
            for t in RULE1_TREES:
                if p.startswith(t + "/"):
                    trees[t] += n
    save_json("loc.json", "python: git ls-files + non-blank line count", {
        "by_top_level": {k: dict(v) for k, v in sorted(top.items())},
        "rule1_nontest_py_loc": dict(trees), "rule1_total": sum(trees.values())})
    save_json("files_per_dir.json", "git ls-files grouped by parent dir", {"files_per_dir": dict(per_dir.most_common())})
    return "ok"


def m_loose() -> str:
    """Folders that are heaps of loose files, and the root listing."""
    direct: Counter = Counter()
    subdirs: dict[str, set] = defaultdict(set)
    for p in tracked():
        parts = p.split("/")
        d = "/".join(parts[:-1]) or "."
        direct[d] += 1
        for i in range(1, len(parts) - 1):
            subdirs["/".join(parts[:i]) or "."].add(parts[i])
    heaps = {d: {"files_directly_inside": n, "subfolders": len(subdirs.get(d, ()))}
             for d, n in direct.most_common() if n >= LOOSE_DIR_THRESHOLD}
    root = sorted(p for p in tracked() if "/" not in p)
    save_json("loose_files.json", f"git ls-files; heap threshold {LOOSE_DIR_THRESHOLD} direct files", {
        "heap_threshold": LOOSE_DIR_THRESHOLD, "heaps": heaps, "root_tracked_files": root,
        "root_tracked_file_count": len(root)})
    return "ok"


def py_functions(path: str) -> list[dict]:
    """Length, cyclomatic estimate and nesting depth for each function in a .py file."""
    try:
        tree = ast.parse((REPO / path).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cc = 1 + sum(isinstance(n, (ast.If, ast.For, ast.While, ast.AsyncFor, ast.ExceptHandler,
                                        ast.IfExp, ast.comprehension)) for n in ast.walk(node))
            cc += sum(len(n.values) - 1 for n in ast.walk(node) if isinstance(n, ast.BoolOp))
            out.append({"file": path, "name": node.name, "line": node.lineno,
                        "length": (node.end_lineno or node.lineno) - node.lineno + 1,
                        "complexity": cc, "depth": nest_depth(node, 0)})
    return out


def nest_depth(node: ast.AST, d: int) -> int:
    """Maximum control-flow nesting below ``node``."""
    ctl = (ast.If, ast.For, ast.While, ast.AsyncFor, ast.Try, ast.With, ast.AsyncWith)
    best = d
    for child in ast.iter_child_nodes(node):
        best = max(best, nest_depth(child, d + 1 if isinstance(child, ctl) else d))
    return best


def m_largest() -> str:
    """Largest files and the longest / most complex functions."""
    files, funcs = [], []
    for p in tracked():
        lines = read_lines(p)
        if lines is None or not loc_class(p):
            continue
        files.append({"file": p, "lines": len(lines), "test": is_test(p)})
        if p.endswith(".py"):
            funcs += py_functions(p)
    nt = [f for f in files if not f["test"]]
    save_json("largest.json", "python ast over git ls-files *.py", {
        "largest_nontest_files": sorted(nt, key=lambda f: -f["lines"])[:60],
        "files_over_400_nontest": sum(1 for f in nt if f["lines"] > 400),
        "files_over_800_nontest": sum(1 for f in nt if f["lines"] > 800),
        "longest_functions": sorted(funcs, key=lambda f: -f["length"])[:80],
        "functions_over_40_lines": sum(1 for f in funcs if f["length"] > 40),
        "most_complex_functions": sorted(funcs, key=lambda f: -f["complexity"])[:80],
        "deepest_nesting": sorted(funcs, key=lambda f: -f["depth"])[:40],
        "function_count": len(funcs)})
    return "ok"


def m_ruff_mypy() -> str:
    """ruff statistics and the size of every baseline / ignore list."""
    rc, out = sh([PY, "-m", "ruff", "check", ".", "--statistics", "--exit-zero"], timeout=300)
    save_text("ruff_stats.txt", f"{PY} -m ruff check . --statistics --exit-zero", out, rc)
    sizes = {}
    for p in tracked():
        if re.search(r"baseline|allowlist|ignore", p.rsplit("/", 1)[-1], re.I) or p.endswith("mypy.ini"):
            lines = read_lines(p)
            if lines is not None:
                sizes[p] = len(lines)
    mypy_ini = (REPO / "mypy.ini").read_text(encoding="utf-8", errors="replace") if (REPO / "mypy.ini").is_file() else ""
    save_json("baselines.json", "git ls-files matching baseline|allowlist|ignore", {
        "baseline_file_line_counts": sizes, "mypy_ini_ignore_missing_imports": mypy_ini.count("ignore_missing_imports"),
        "mypy_ini_type_ignore_sections": mypy_ini.count("[mypy-")})
    return "ok"


def m_recency() -> str:
    """Last-commit date per tracked file, stale files, root clutter."""
    _, out = sh(["git", "log", "--name-only", "--no-renames", "--format=@@%cs"], timeout=300)
    last: dict[str, str] = {}
    cur = ""
    for ln in out.splitlines():
        if ln.startswith("@@"):
            cur = ln[2:]
        elif ln and ln not in last:
            last[ln] = cur
    today = date.today()
    stale, per_top = {}, defaultdict(lambda: [0, 0])
    for p in tracked():
        d = last.get(p)
        top = p.split("/", 1)[0]
        per_top[top][1] += 1
        if d and (today - date.fromisoformat(d)).days > STALE_DAYS:
            stale[p] = d
            per_top[top][0] += 1
    _, st = sh(["git", "status", "--ignored", "--short", "--untracked-files=normal"])
    clutter = [ln for ln in st.splitlines() if "/" not in ln[3:].strip("/") or ln.startswith("!!")]
    root_ignored = sorted({ln[3:] for ln in st.splitlines() if ln.startswith("!!") and ln[3:].count("/") <= 1})
    save_json("recency.json", "git log --name-only --no-renames (renames reset the date)", {
        "stale_threshold_days": STALE_DAYS, "stale_file_count": len(stale),
        "stale_by_top_level": {k: {"stale": v[0], "total": v[1]} for k, v in sorted(per_top.items())},
        "stale_files": stale, "root_ignored_or_untracked_entries": root_ignored,
        "root_status_lines": clutter[:80], "last_commit_date": last})
    return "ok"


def import_names(path: str, text: str) -> set[str]:
    """Dotted module names a python file imports (including `from a import b` -> a.b)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    pkg = path.removeprefix("src/").removesuffix(".py").replace("/", ".").split(".")[:-1]
    names: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(pkg[:len(pkg) - n.level + 1] + ([n.module] if n.module else [])) if n.level else (n.module or "")
            names.add(base)
            names.update(f"{base}.{a.name}" for a in n.names)
    return {x for x in names if x}


def keys_for(path: str) -> set[str]:
    """Index tokens that, if found in another file, mean ``path`` is referenced."""
    keys = {path, path.removeprefix("src/")}
    parts = path.split("/")
    if len(parts) >= 2:
        keys.add("/".join(parts[-2:]))
    if path.endswith(".py"):
        mod = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
        keys.add(mod.removesuffix(".__init__"))
    else:
        keys.add(parts[-1]) if "/" not in path or len(parts[-1]) > 12 else None
    return keys


def m_refgraph() -> str:
    """For every tracked file: who references it (imports, paths, dotted names in any tracked text)."""
    files = tracked()
    index: dict[str, set[int]] = defaultdict(set)
    tok_re = re.compile(r"[A-Za-z0-9_.\-/\\]+")
    for i, p in enumerate(files):
        p_path = REPO / p
        try:
            if p_path.stat().st_size > MAX_SCAN_BYTES:
                continue
            text = p_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        toks = set()
        for t in tok_re.findall(text):
            t = t.replace("\\", "/").strip(".-/")
            if not t:
                continue
            toks.add(t)
            if "/" in t:
                bits = t.split("/")
                toks.update("/".join(bits[j:]) for j in range(1, len(bits)))
            if "." in t:
                bits = t.split(".")
                toks.update(".".join(bits[:j]) for j in range(2, len(bits)))
        if p.endswith(".py"):
            toks |= import_names(p, text)
        for t in toks:
            index[t].add(i)
    result, orphans = {}, defaultdict(list)
    for i, p in enumerate(files):
        refs = set()
        for k in keys_for(p):
            refs |= index.get(k, set())
        refs.discard(i)
        result[p] = [files[j] for j in sorted(refs)[:3]] + ([f"+{len(refs) - 3} more"] if len(refs) > 3 else [])
        name = p.rsplit("/", 1)[-1]
        convention = (is_test(p) and name.startswith(("test_", "conftest"))) or name in {"__init__.py", "__main__.py"}
        if not refs and not convention:
            orphans[p.split("/", 1)[0] if "/" in p else "(root files)"].append(p)
    save_json("reference_graph.json", "token index over git ls-files + ast imports; self excluded", {
        "referrers": result})
    save_json("reference_orphans.json", "tracked files nothing else references (tests/__init__ excluded)", {
        "orphan_count": sum(len(v) for v in orphans.values()),
        "by_top_level": {k: sorted(v) for k, v in sorted(orphans.items())}})
    return "ok"


def m_deps() -> str:
    """Pinned deps, installed versions, licences, and declared-but-never-imported candidates."""
    import importlib.metadata as md
    import tomllib
    proj = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    declared = list(proj.get("dependencies", [])) + [f"[{g}] {d}" for g, ds in
                                                      proj.get("optional-dependencies", {}).items() for d in ds]
    unpinned = [d for d in declared if "==" not in d]
    rc, out = sh([PY, "-m", "pip", "list", "--format=json"], timeout=120)
    installed = json.loads(out) if rc == 0 and out.strip().startswith("[") else []
    rc2, lic = sh([PY, "-m", "piplicenses", "--format=json"], timeout=180)
    mods = md.packages_distributions()
    imported: set[str] = set()
    for p in tracked():
        if p.endswith(".py") and not is_test(p):
            lines = read_lines(p)
            if lines:
                imported |= {n.split(".")[0] for n in import_names(p, "\n".join(lines))}
    dist_to_mods: dict[str, set[str]] = defaultdict(set)
    for m, ds in mods.items():
        for d in ds:
            dist_to_mods[d.lower().replace("_", "-")].add(m)
    unused = []
    for d in proj.get("dependencies", []):
        name = re.split(r"[=<>!~\[ ;]", d, 1)[0].lower().replace("_", "-")
        if not (dist_to_mods.get(name, {name.replace("-", "_")}) & imported):
            unused.append(d)
    save_json("deps.json", "pyproject.toml + pip list + piplicenses + ast imports", {
        "declared": declared, "declared_not_pinned_with_==": unpinned,
        "declared_runtime_never_imported_by_nontest_code": unused,
        "installed_count": len(installed), "installed": installed,
        "licences": json.loads(lic) if rc2 == 0 and lic.strip().startswith("[") else f"unavailable: {lic[:200]}"})
    return "ok"


def m_deadcode() -> str:
    """vulture dead-code candidates (installed in .venv)."""
    cmd = [PY, "-m", "vulture", "src", "evals", "demo_game", "scripts", "--min-confidence", "80",
           "--exclude", "*/tests/*,*/test_*"]
    rc, out = sh(cmd, timeout=600)
    save_text("vulture.txt", " ".join(cmd), out, rc)
    return "ok"


def m_skipped() -> str:
    """Record tools and measurements that could not run, with reasons."""
    wanted = {"pip-audit": "pip_audit", "deptry": "deptry", "radon": "radon", "xenon": "xenon", "bandit": "bandit"}
    skipped = {}
    for tool, mod in wanted.items():
        rc, _ = sh([PY, "-c", f"import {mod}"], timeout=30)
        if rc != 0:
            skipped[tool] = "not installed in .venv; no ephemeral runner (uvx/pipx) on PATH, and pyproject.toml must not change"
    skipped["tests_never_failed_in_git_history"] = "not cheaply derivable: no CI history is stored in the repo"
    save_json("skipped.json", "import probe", {"skipped": skipped})
    return "ok"


STEPS = [("facts", m_facts, False), ("skipped", m_skipped, False), ("make_help", m_make_help, False),
         ("loc", m_loc, False), ("loose", m_loose, False), ("largest", m_largest, False),
         ("recency", m_recency, False), ("ruff_mypy", m_ruff_mypy, False), ("deadcode", m_deadcode, False),
         ("deps", m_deps, False), ("refgraph", m_refgraph, False),
         ("integration", m_integration, False), ("tests_cov", m_tests_cov, True), ("make_check", m_make_check, True)]


def main(argv: list[str]) -> int:
    """Run the measurements, resuming from index.json."""
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else set()
    force = "--force" in argv
    OUT.mkdir(exist_ok=True)
    idx_path = OUT / "index.json"
    prior_complete = False
    if idx_path.is_file():
        prior = json.loads(idx_path.read_text(encoding="utf-8"))
        prior_complete = bool(prior.get("complete"))
        if not force or only:
            INDEX.update(prior.get("measurements", {}))
    for name, fn, slow in STEPS:
        if (only and name not in only) or (not force and INDEX.get(name, {}).get("status") in ("ok",)) \
                or (slow and "--skip-slow" in argv):
            continue
        t = time.time()
        try:
            status = fn()
        except Exception as exc:  # noqa: BLE001 -- one bad measurement must not stop the rest
            status = f"failed: {type(exc).__name__}: {exc}"
        INDEX[name] = {"status": "ok" if status == "ok" else status.split(":")[0] if status.startswith("skipped") else status,
                       "detail": status, "seconds": int(time.time() - t)}
        print(f"measure {name}: {status} ({INDEX[name]['seconds']}s)", flush=True)
        done = {k: v["status"] for k, v in INDEX.items()}
        idx_path.write_text(json.dumps({"complete": False, "measurements": INDEX, "status": done}, indent=1), encoding="utf-8")
    # A failed measurement is recorded, not fatal: agents read the index and see what is missing.
    everything = all(n in INDEX for n, _, s in STEPS if not (s and "--skip-slow" in argv))
    prev = prior_complete if only else bool(everything)
    idx_path.write_text(json.dumps({"complete": prev, "measurements": INDEX}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
