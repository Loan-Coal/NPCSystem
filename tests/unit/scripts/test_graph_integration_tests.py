"""
Module: test_graph_integration_tests
Layer: test (unit)
Purpose: Pin which integration test files a changed graph module selects for the loop's fast
    gate, and how that run's pytest output is judged (red, green or not run).
Does NOT: need Docker or Neo4j; the integration tests themselves are never run here.
Dependencies: scripts/graph_integration_tests.py, the real file names under tests/integration
    and src/npc_engine/graph (so the alias table cannot rot unnoticed).
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import graph_integration_tests as gt  # noqa: E402

_GRAPH = "src/npc_engine/graph/"
_REAL_TESTS = sorted(p.name for p in (_REPO_ROOT / "tests" / "integration").glob("test_*.py"))


def _select(*changed: str, tests: list[str] | None = None) -> list[str]:
    return gt.select_tests(changed, _REAL_TESTS if tests is None else tests)


def test_the_t45_1_quest_cypher_change_selects_the_quest_repository_tests() -> None:
    """T45.1 changed quest_queries.py, passed every unit test and broke this file."""
    selected = _select(_GRAPH + "quest/quest_queries.py")
    assert "test_quest_repository_integration.py" in selected
    assert "test_quest_generation_repository_integration.py" in selected


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        ("quest/quest_writer.py", {"test_quest_repository_integration.py", "test_quest_generation_repository_integration.py"}),
        ("repositories/quest_reward_repository.py", {"test_quest_repository_integration.py", "test_quest_generation_repository_integration.py"}),
        ("repositories/quest_generation_repository.py", {"test_quest_repository_integration.py", "test_quest_generation_repository_integration.py"}),
        ("relations/relation_writer.py", {"test_relation_phase_transition_integration.py"}),
        ("repositories/relation_read_repository.py", {"test_relation_phase_transition_integration.py"}),
        ("needs_goals/need_queries.py", {"test_needs_reader_below_limit_integration.py"}),
        ("repositories/need_repository.py", {"test_needs_reader_below_limit_integration.py"}),
        ("intrigue/scheme_reader.py", {"test_scheme_advance_tick_integration.py", "test_scheme_detection_tick_integration.py", "test_intent_interaction_investigation_repository_integration.py"}),
        ("intrigue/secret_service.py", {"test_scheme_advance_tick_integration.py", "test_scheme_detection_tick_integration.py", "test_intent_interaction_investigation_repository_integration.py"}),
        ("repositories/scheming_repository.py", {"test_scheme_advance_tick_integration.py", "test_scheme_detection_tick_integration.py"}),
        ("repositories/investigation_repository.py", {"test_intent_interaction_investigation_repository_integration.py"}),
        ("economy/pricing_queries.py", {"test_price_context_integration.py"}),
        ("economy/item_service.py", {"test_price_context_integration.py"}),
        ("knowledge/belief_queries.py", {"test_belief_deception_flag_integration.py", "test_heard_account_integration.py"}),
        ("knowledge/witnessed_service.py", {"test_belief_deception_flag_integration.py", "test_heard_account_integration.py"}),
        ("political/treaty_service.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("repositories/political_repository.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("narrative/chapter_writer.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("repositories/chapter_repository.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("repositories/story_pacing_repository.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("emotion/mood_queries.py", {"test_chapter_political_emotion_repository_integration.py"}),
        ("event/event_writer.py", {"test_gossip_event_choice_integration.py"}),
        ("gossip/rumor_service.py", {"test_gossip_event_choice_integration.py", "test_faction_gossip_integration.py", "test_heard_account_integration.py"}),
        ("faction/faction_service.py", {"test_faction_integration.py", "test_faction_gossip_integration.py"}),
        ("memory/memory_service.py", {"test_memory_decay_tick_integration.py"}),
        ("reputation/reputation_service.py", {"test_reputation_integration.py"}),
        ("idempotency/idempotency_writer.py", {"test_idempotency_repository_integration.py"}),
        ("world_state/world_state_writer.py", {"test_world_state_clock_persistence.py", "test_world_state_routine_repository_integration.py"}),
        ("scheduling/routine_queries.py", {"test_world_state_routine_repository_integration.py"}),
        ("scheduling/tick_scheduler_queries.py", {"test_tick_advance_integration.py"}),
        ("character/player_model_writer.py", {"test_player_model_tick_integration.py"}),
    ],
)
def test_each_graph_area_selects_its_real_integration_files(changed: str, expected: set[str]) -> None:
    assert expected <= set(_select(_GRAPH + changed)), _select(_GRAPH + changed)


def test_a_word_matches_whole_words_of_the_test_name_only() -> None:
    tests = ["test_prevented_loops_integration.py", "test_event_feed_integration.py", "test_quest_repository_integration.py"]
    assert _select(_GRAPH + "event/event_writer.py", tests=tests) == ["test_event_feed_integration.py"]
    assert _select(_GRAPH + "quest/quest_queries.py", tests=tests) == ["test_quest_repository_integration.py"]


def test_a_changed_module_nothing_matches_selects_nothing() -> None:
    tests = ["test_quest_repository_integration.py"]
    assert _select(_GRAPH + "location/location_writer.py", tests=tests) == []


def test_generic_words_in_a_module_name_do_not_match() -> None:
    tests = ["test_reader_writer_service_integration.py"]
    assert _select(_GRAPH + "emotion/emotion_reader.py", tests=tests) == []


def test_non_graph_and_non_python_changes_select_nothing() -> None:
    changed = ["src/npc_engine/engines/quest_engine.py", "tests/integration/test_quest_repository_integration.py",
               _GRAPH + "README.md", "planning/ROADMAP.md"]
    assert _select(*changed) == []


def test_only_top_level_test_files_are_candidates() -> None:
    tests = ["evals/test_quest_thing.py", "test_quest_repository_integration.py", "conftest.py", "notes_quest.py"]
    assert _select(_GRAPH + "quest/quest_queries.py", tests=tests) == ["test_quest_repository_integration.py"]


@pytest.mark.parametrize(
    "changed",
    ["infra/db.py", "infra/schema_bootstrap.py", "generic/generic_node_service.py", "graph_reader.py",
     "graph_writer.py", "graph_admin_service.py", "graph_rag_queries.py", "repositories/repository_base.py"],
)
def test_shared_graph_code_runs_the_bounded_shared_set(changed: str) -> None:
    selected = set(_select(_GRAPH + changed))
    assert set(gt.SHARED_TESTS) <= selected
    assert len(selected) <= len(gt.SHARED_TESTS) + 3, selected


def test_shared_code_never_selects_the_whole_suite() -> None:
    assert len(_select(_GRAPH + "infra/db.py")) <= 6 < len(_REAL_TESTS)


def test_several_changes_give_one_sorted_union_without_duplicates() -> None:
    selected = _select(_GRAPH + "quest/quest_queries.py", _GRAPH + "quest/quest_writer.py", _GRAPH + "memory/memory_service.py")
    assert selected == sorted(set(selected))
    assert "test_memory_decay_tick_integration.py" in selected


def test_every_shared_test_exists() -> None:
    assert set(gt.SHARED_TESTS) <= set(_REAL_TESTS)


def _graph_words() -> set[str]:
    words: set[str] = set()
    for path in (_REPO_ROOT / "src" / "npc_engine" / "graph").rglob("*.py"):
        words |= gt.area_words(path.relative_to(_REPO_ROOT / "src" / "npc_engine" / "graph").as_posix())
    return words


def test_every_alias_target_matches_a_real_integration_file() -> None:
    real = set().union(*(gt.test_words(name) for name in _REAL_TESTS))
    dead = {(key, target) for key, targets in gt.ALIASES.items() for target in targets if gt.stem(target) not in real}
    assert not dead, f"alias targets that match no tests/integration file: {sorted(dead)}"


def test_every_alias_key_is_a_word_of_a_real_graph_path() -> None:
    dead = {key for key in gt.ALIASES if gt.stem(key) not in _graph_words()}
    assert not dead, f"alias keys that match no src/npc_engine/graph name: {sorted(dead)}"


def test_every_graph_area_with_an_integration_file_is_selected_by_something() -> None:
    """The two T45.1-shaped holes: a folder whose tests exist but that selects nothing."""
    graph = _REPO_ROOT / "src" / "npc_engine" / "graph"
    missed = [d.name for d in sorted(graph.iterdir()) if d.is_dir() and d.name not in {"__pycache__"}
              and not any(_select(_GRAPH + f"{d.name}/{f.name}") for f in d.glob("*.py") if f.name != "__init__.py")]
    assert missed == ["group"], missed


# --- the verdict on a run's pytest output ----------------------------------------------------

_BASELINE = {"tests/integration/test_faction_gossip_integration.py::test_known_bad"}


def _out(passed: int = 0, failed: list[str] | None = None, skipped: int = 0) -> str:
    lines = [f"FAILED {node} - AssertionError" for node in failed or []]
    parts = [f"{passed} passed"] if passed else []
    parts += [f"{len(failed)} failed"] if failed else []
    parts += [f"{skipped} skipped"] if skipped else []
    return "\n".join([*lines, ", ".join(parts) + " in 1.00s"])


def test_a_run_that_passed_is_green() -> None:
    verdict = gt.judge(_out(passed=4), 0, _BASELINE)
    assert verdict.status == "GREEN"


def test_a_new_failure_is_red_and_names_the_test() -> None:
    node = "tests/integration/test_quest_repository_integration.py::test_new_thing"
    verdict = gt.judge(_out(passed=3, failed=[node]), 1, _BASELINE)
    assert verdict.status == "RED"
    assert f"FAILED {node}" in verdict.lines


def test_a_known_baseline_failure_is_not_red() -> None:
    verdict = gt.judge(_out(passed=3, failed=sorted(_BASELINE)), 1, _BASELINE)
    assert verdict.status == "GREEN"


def test_a_baseline_failure_beside_a_new_one_names_only_the_new_one() -> None:
    node = "tests/integration/test_quest_repository_integration.py::test_new_thing"
    verdict = gt.judge(_out(passed=2, failed=[node, *sorted(_BASELINE)]), 1, _BASELINE)
    assert verdict.status == "RED" and verdict.lines == (f"FAILED {node}",)


@pytest.mark.parametrize("output", ["", "3 skipped in 0.1s", "no tests ran in 0.01s"])
def test_a_run_where_every_test_skipped_did_not_run(output: str) -> None:
    assert gt.judge(output, 5 if not output.startswith("3") else 0, _BASELINE).status == "NOT_RUN"


def test_a_run_whose_only_executed_tests_are_known_failures_did_not_run() -> None:
    verdict = gt.judge(_out(failed=sorted(_BASELINE), skipped=2), 1, _BASELINE)
    assert verdict.status == "NOT_RUN"


def test_failures_with_no_passing_test_and_a_neo4j_error_mean_the_database_was_unusable() -> None:
    node = "tests/integration/test_quest_repository_integration.py::test_a"
    output = "neo4j.exceptions.ServiceUnavailable: Unable to retrieve routing\n" + _out(failed=[node])
    assert gt.judge(output, 1, _BASELINE).status == "NOT_RUN"


def test_a_failure_that_is_not_a_connection_problem_stays_red_beside_passes() -> None:
    node = "tests/integration/test_quest_repository_integration.py::test_a"
    output = "neo4j.exceptions.ServiceUnavailable\n" + _out(passed=2, failed=[node])
    assert gt.judge(output, 1, _BASELINE).status == "RED"


def test_a_timeout_is_red_and_says_so() -> None:
    verdict = gt.judge("partial output", 124, _BASELINE)
    assert verdict.status == "RED" and "timed out" in verdict.lines[0]


def test_a_pytest_crash_is_red_even_with_nothing_parsed() -> None:
    verdict = gt.judge("INTERNALERROR> boom", 3, _BASELINE)
    assert verdict.status == "RED" and verdict.lines


# --- the thin CLI ----------------------------------------------------------------------------


def test_the_cli_prints_the_selected_files_under_the_tests_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tests = tmp_path / "tests" / "integration"
    (tests / "evals").mkdir(parents=True)
    for name in ("test_quest_repository_integration.py", "test_faction_integration.py"):
        (tests / name).write_text("", encoding="utf-8")
    (tests / "evals" / "test_quest_x.py").write_text("", encoding="utf-8")
    code = gt.main(["select", "--tests-dir", str(tests), _GRAPH + "quest/quest_queries.py"])
    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["tests/integration/test_quest_repository_integration.py"]


def test_the_cli_prints_nothing_when_nothing_matches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert gt.main(["select", "--tests-dir", str(tmp_path), "README.md"]) == 0
    assert capsys.readouterr().out == ""


def test_the_cli_judges_a_log_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "run.log"
    log.write_text(_out(passed=2), encoding="utf-8")
    assert gt.main(["judge", str(log), "0"]) == 0
    assert capsys.readouterr().out.splitlines() == ["GREEN"]


def test_the_cli_probe_tells_a_reachable_port_from_a_closed_one(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, int]] = []

    class _Open:
        def __enter__(self) -> "_Open":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def fake_connect(address: tuple[str, int], timeout: float) -> _Open:
        seen.append(address)
        if address[1] != 7688:
            raise ConnectionRefusedError
        return _Open()

    monkeypatch.setattr(gt.socket, "create_connection", fake_connect)
    assert gt.main(["probe", "bolt://localhost:7688"]) == 0
    assert gt.main(["probe", "bolt://127.0.0.1:9"]) == 1
    assert gt.main(["probe", "not a uri"]) == 1
    assert seen == [("localhost", 7688), ("127.0.0.1", 9)]


def test_the_alias_table_stays_short() -> None:
    assert len(gt.ALIASES) <= 20
    assert all(re.fullmatch(r"[a-z]+", k) for k in gt.ALIASES)


def test_the_script_is_a_frozen_gate_path() -> None:
    """Editing the mapping could skip the very tests it exists to run, so a repair session may not."""
    from loop_gates import FROZEN_PATH_PREFIXES

    assert "scripts/graph_integration_tests.py" in FROZEN_PATH_PREFIXES
