#!/usr/bin/env python
"""
Module: graph_integration_tests
Layer: harness (loop gate helper)
Purpose: For the loop's fast gate (T1): given the paths a landed commit changed, name the
    tests/integration files that cover them, and judge the pytest output of running those.
Dependencies: stdlib; scripts/gates/check_integration_baseline.py (failure parsing, baseline).
Used by: scripts/loop_pool.sh (gate_t1_graph_integration), tests/unit/scripts.

Why it exists: T1 runs with Neo4j out of reach, so integration tests skip. T45.1 changed quest
Cypher, passed every unit test and broke two integration tests; the slow gate (T2) found out
only several landings later (DEC-412). A graph change now also runs its own integration files.

The mapping is by AREA WORDS. A changed `src/npc_engine/graph/<folder>/<module>.py` yields the
words of the folder and of the module name (`quest/quest_queries.py` -> quest), a changed
`repositories/<name>_repository.py` the words of `<name>`. A test file is selected when one of
those words is a WHOLE word of its name (`quest` matches `test_quest_generation_repository_
integration.py`; `event` does not match `prevented`). Words are stemmed (plural s), and generic
words that name a role, not an area (query, reader, writer, service, repository, ...) never
match. ALIASES covers the names that differ between a graph area and its test file.

Shared code (graph/infra, graph/generic, the top-level graph/*.py, repository_base.py) is used
by every area, so no area word applies. Running the whole suite would cost minutes on every such
landing, so it runs SHARED_TESTS instead: three files that cover the repository base class,
the session/transaction path, idempotency writes and a read-modify-write on world state. That
is a bounded smoke test of the shared plumbing, not proof: T2 still runs everything.
"""

from __future__ import annotations

import argparse
import re
import socket
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent / "gates"))

from check_integration_baseline import executed_count, failing_node_ids, load_baseline  # noqa: E402

GRAPH_PREFIX = "src/npc_engine/graph/"
TESTS_PREFIX = "tests/integration/"
PROBE_TIMEOUT_SECS = 3.0

# Words that name a role in the code, not an area of the game: never match on their own.
GENERIC_WORDS = frozenset({
    "query", "reader", "writer", "service", "repository", "read", "write", "base", "util",
    "manager", "validator", "helper", "model", "graph", "init", "py", "test", "integration",
})

# Graph-area word -> extra words that name the same area in a test file. Every key must be a
# word of a real graph path and every target a word of a real test file (a unit test checks
# both), so an entry cannot rot after a rename.
ALIASES: dict[str, tuple[str, ...]] = {
    "intrigue": ("scheme", "investigation"),
    "scheming": ("scheme",),
    "economy": ("price",),
    "pricing": ("price",),
    "knowledge": ("belief", "heard"),
    "witnessed": ("heard",),
    "gossip": ("heard",),
    "narrative": ("chapter",),
    "story": ("chapter",),
    "scheduling": ("routine",),
}

# Graph code every area relies on, and the files that run when it changes.
SHARED_FOLDERS = frozenset({"infra", "generic"})
SHARED_MODULES = frozenset({"repositories/repository_base.py"})
SHARED_TESTS = (
    "test_quest_repository_integration.py",
    "test_idempotency_repository_integration.py",
    "test_world_state_routine_repository_integration.py",
)

_WORD_RE = re.compile(r"[a-z]+")
_INFRA_RE = re.compile(r"ServiceUnavailable|AuthError|Unauthorized|Connection refused|Cannot resolve address")
_PASSED_RE = re.compile(r"(\d+) passed")
_OK_PYTEST_CODES = (0, 1, 5)
_RC_TIMEOUT = 124


def stem(word: str) -> str:
    """Fold a plural to its singular: needs -> need, relations -> relation, queries -> query."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _words(text: str) -> set[str]:
    return {stem(token) for token in _WORD_RE.findall(text.lower())} - GENERIC_WORDS


_ALIASES = {stem(key): tuple(stem(t) for t in targets) for key, targets in ALIASES.items()}


def test_words(name: str) -> set[str]:
    """Return the whole words of a test file name, stemmed, without generic role words."""
    return _words(name)


def area_words(rel_path: str) -> set[str]:
    """Return the area words of a path under graph/ (`quest/quest_queries.py` -> {quest}), aliases added."""
    words = _words(rel_path)
    for word in tuple(words):
        words.update(_ALIASES.get(word, ()))
    return words


def is_shared(rel_path: str) -> bool:
    """True for graph code every area uses: infra/, generic/, top-level graph/*.py, repository_base."""
    folder, _, rest = rel_path.partition("/")
    return not rest or folder in SHARED_FOLDERS or rel_path in SHARED_MODULES


def _graph_rel(path: str) -> str | None:
    """Return the path under graph/ for a changed graph Python file, else None."""
    normal = path.replace("\\", "/")
    if normal.startswith(GRAPH_PREFIX) and normal.endswith(".py"):
        return normal[len(GRAPH_PREFIX):]
    return None


def select_tests(changed: Iterable[str], tests: Iterable[str]) -> list[str]:
    """Return the sorted integration test files (base names) that cover the changed paths.

    Args:
        changed: Paths changed by the landed commit, relative to the repository root.
        tests: Top-level test file names that exist; entries with a directory part are ignored.
    Returns:
        Sorted, unique names. Empty when no graph module changed or none matches.
    """
    candidates = {t: test_words(t) for t in tests if "/" not in t and t.startswith("test_") and t.endswith(".py")}
    chosen: set[str] = set()
    for rel in filter(None, map(_graph_rel, changed)):
        if is_shared(rel):
            chosen.update(t for t in SHARED_TESTS if t in candidates)
        words = area_words(rel)
        chosen.update(name for name, tw in candidates.items() if words & tw)
    return sorted(chosen)


@dataclass(frozen=True)
class Verdict:
    """Outcome of a graph integration run: GREEN, RED or NOT_RUN, plus the lines naming a red."""

    status: str
    lines: tuple[str, ...] = ()


def judge(output: str, rc: int, baseline: set[str]) -> Verdict:
    """Decide what a pytest run means for the gate.

    RED: a timeout, a pytest crash, or a failing test that is not in the known-failure baseline.
    NOT_RUN: nothing that counts really ran (all skipped, or only known failures executed), or
    the failures are all connection errors with no passing test (the database was unusable).
    GREEN: at least one test passed or failed as expected and nothing new failed.
    """
    if rc == _RC_TIMEOUT:
        return Verdict("RED", ("ERROR graph integration tests timed out",))
    failed = failing_node_ids(output)
    new = tuple(f"FAILED {node}" for node in sorted(failed - baseline))
    if rc not in _OK_PYTEST_CODES:
        return Verdict("RED", (f"ERROR pytest exited with code {rc}", *new))
    passed = sum(int(n) for n in _PASSED_RE.findall(output))
    unusable = _INFRA_RE.search(output)
    if new and passed == 0 and unusable:
        return Verdict("NOT_RUN", (f"Neo4j unusable: {unusable.group(0)}",))
    if new:
        return Verdict("RED", new)
    if executed_count(output) - len(failed & baseline) <= 0:
        return Verdict("NOT_RUN", ("every selected test skipped or is a known failure",))
    return Verdict("GREEN")


def probe(uri: str) -> bool:
    """True when a TCP connection to the host and port of a bolt URI succeeds (no login)."""
    parsed = urlparse(uri)
    if not parsed.hostname or not parsed.port:
        return False
    try:
        with socket.create_connection((parsed.hostname, parsed.port), timeout=PROBE_TIMEOUT_SECS):
            return True
    except OSError:
        return False


def _cmd_select(args: argparse.Namespace) -> int:
    names = [p.name for p in Path(args.tests_dir).glob("test_*.py")]
    for name in select_tests(args.paths, names):
        print(f"{TESTS_PREFIX}{name}")
    return 0


def _cmd_judge(args: argparse.Namespace) -> int:
    text = Path(args.log).read_text(encoding="utf-8", errors="replace")
    verdict = judge(text, int(args.rc), load_baseline())
    print("\n".join((verdict.status, *verdict.lines)))
    return 0


def _cmd_probe(args: argparse.Namespace) -> int:
    return 0 if probe(args.uri) else 1


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: `select --tests-dir D PATH...`, `judge LOG RC`, `probe URI`."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    pick = sub.add_parser("select", help="print the test files that cover the changed paths")
    pick.add_argument("--tests-dir", required=True)
    pick.add_argument("paths", nargs="*")
    pick.set_defaults(run=_cmd_select)
    verdict = sub.add_parser("judge", help="print GREEN/RED/NOT_RUN for a pytest log")
    verdict.add_argument("log")
    verdict.add_argument("rc")
    verdict.set_defaults(run=_cmd_judge)
    check = sub.add_parser("probe", help="exit 0 when the bolt host:port accepts a connection")
    check.add_argument("uri")
    check.set_defaults(run=_cmd_probe)
    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main())
