"""
Module: __main__
Layer: tooling (llm_lab)
Purpose: Command line for the LLM lab: review PDF, human labels, judge runs and model replays.
Dependencies: argparse, json, pathlib, llm_lab.golden_commands, llm_lab.golden_labels, llm_lab.judge,
              llm_lab.judge_commands, llm_lab.replay_command, llm_lab.review_items, llm_lab.review_pdf,
              llm_lab.written_replies
Used by: `python -m llm_lab`
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, get_args

import yaml

from llm_lab.golden_commands import batch_problems, check_golden, freeze_batch, golden_problems, snapshot_path
from llm_lab.golden_labels import LabelError, append_labels, check_labels, read_labels
from llm_lab.golden_snapshot import SnapshotItem, read_snapshot
from llm_lab.judge import JudgeInput, View
from llm_lab.judge_commands import judge_command, questions_command, report_command
from llm_lab.review_items import ReviewItem, load_items
from llm_lab.review_pdf import compile_pdf, render_document
from llm_lab.target_batch import target_batch
from llm_lab.todo_registry import RegistryError, assign_ids, read_registry, registry_path, write_registry
from llm_lab.written_replies import load_written, shuffle_written

_ROOT = Path(__file__).resolve().parent.parent
_GENERATION = _ROOT / "evals" / "generations" / "k3_61b01dad_negadv"
_JUDGE = "commits_judge"
_GROUND_TRUTH = _ROOT / "evals" / "ground_truth" / f"{_JUDGE}.yaml"
_GOLDEN_DIR = _ROOT / "llm_lab" / "golden"
_GOOD_REPLY = _ROOT / "llm_lab" / "prompts" / "good_reply_v1.yaml"
_LABEL_FILE = _GOLDEN_DIR / "labels.jsonl"
_REPLIES = _ROOT / "llm_lab" / "runs" / "replies.jsonl"
_OUT_DIR = _ROOT / "llm_lab" / "out"
_SEED = 20261207
# From batch 3 on, replies to the boundary ladders are labelled on the seven judge questions.
_FIRST_SEVEN_QUESTION_BATCH = 3
_BATCH_SIZE = 30
_TRAINING = _ROOT / "llm_lab" / "training"
_LADDER_REPLIES = _ROOT / "llm_lab" / "runs" / "ladder_replies.jsonl"
_QUESTION_LABEL_FILE = _GOLDEN_DIR / "labels_v2.jsonl"
_TODO_NAME = "labels_todo"
_VERDICTS = _ROOT / "llm_lab" / "runs" / "verdicts.jsonl"


def _batch_file(batch: int) -> Path:
    return _GOLDEN_DIR / f"batch_{batch:02}.json"


def _existing_batches() -> list[int]:
    """Return the numbers of every batch file, in order."""
    return sorted(int(path.stem.removeprefix("batch_")) for path in _GOLDEN_DIR.glob("batch_[0-9][0-9].json"))


def _unusable_batch(batch: int, *, new_ok: bool) -> str | None:
    """Say why a batch number cannot be used, or None: it exists, or (``new_ok``) it is the next number to build."""
    existing = _existing_batches()
    next_new = max([*existing, _FIRST_SEVEN_QUESTION_BATCH - 1]) + 1
    if batch in existing or (new_ok and (batch < _FIRST_SEVEN_QUESTION_BATCH or batch == next_new)):
        return None
    return f"batch {batch} does not exist" + (f"; the next new batch is {next_new}" if new_ok else "")


def _read_batch(batch: int) -> dict[int, str]:
    numbered = json.loads(_batch_file(batch).read_text(encoding="utf-8"))
    return {int(number): key for number, key in numbered.items()}


def _all_items() -> dict[str, ReviewItem]:
    """Return every reply that can be reviewed: the eval run's, and those written for batch 1's scenes."""
    items = {item.key: item for item in load_items(_GENERATION, _GROUND_TRUTH, _JUDGE)}
    return items | {item.key: item for item in _written_items(items)}


def _written_items(items: Mapping[str, ReviewItem]) -> list[ReviewItem]:
    path = _GOLDEN_DIR / "written_02.yaml"
    if not path.exists():
        return []
    return load_written(path, {number: items[key] for number, key in _read_batch(1).items()})


def _review_pdf(batch: int) -> int:
    """Build the PDF; a batch that already exists keeps its numbering."""
    if (why := _unusable_batch(batch, new_ok=True)) is not None:
        sys.stderr.write(f"{why}\n")
        return 1
    if batch >= _FIRST_SEVEN_QUESTION_BATCH:
        return _label_pdf(batch)
    items = _all_items()
    path = _batch_file(batch)
    if not path.exists():
        chosen = shuffle_written(_written_items(items), seed=_SEED)
        numbered = {number: item.key for number, item in enumerate(chosen, 1)}
        path.write_text(json.dumps(numbered, indent=1) + "\n", encoding="utf-8", newline="\n")
    ordered = [items[key] for _, key in sorted(_read_batch(batch).items())]
    sys.stdout.write(f"{compile_pdf(render_document(ordered), _OUT_DIR, path.stem)}\n")
    return 0


def _label_pdf(batch: int) -> int:
    """Build a seven-question batch from the ladder replies; replies used by earlier batches are left out.

    A new batch freezes its scenes in a snapshot; an existing batch is drawn from that snapshot, never the ladders.
    """
    from llm_lab.golden_snapshot import SnapshotError, build_snapshot, read_snapshot, write_snapshot
    from llm_lab.label_batch import load_questions, pick_replies, render_batch, reply_key
    from llm_lab.replay import read_replies

    examples, scenes, groups = _ladders()
    replies = {reply_key(reply): reply for reply in read_replies(_LADDER_REPLIES)}
    path, snapshot = _batch_file(batch), snapshot_path(_GOLDEN_DIR, batch)
    try:
        if not path.exists():
            used = {key for earlier in range(_FIRST_SEVEN_QUESTION_BATCH, batch) if _batch_file(earlier).exists()
                    for key in _read_batch(earlier).values()}
            fresh = [reply for key, reply in replies.items() if key not in used]
            chosen = pick_replies(fresh, groups, _BATCH_SIZE, seed=_SEED + batch)
            numbered = {number: reply_key(reply) for number, reply in enumerate(chosen, 1)}
            items = build_snapshot(numbered, replies, examples, scenes, number=batch)
            path.write_text(json.dumps(numbered, indent=1) + "\n", encoding="utf-8", newline="\n")
            write_snapshot(snapshot, items)
        items = sorted(read_snapshot(snapshot), key=lambda item: item.number)
    except (ValueError, SnapshotError) as error:  # SnapshotError is a ValueError
        hint = f"Run `freeze-batch {batch}` for a batch made before snapshots." if path.exists() else (
            "Run `replay MODEL --ladders` with more models first.")
        sys.stderr.write(f"no batch built: {error}. {hint}\n")
        return 1
    sys.stdout.write(f"{compile_pdf(render_batch(batch, items, load_questions()), _OUT_DIR, path.stem)}\n")
    return 0


def _freeze_batch(batch: int) -> int:
    """Snapshot an existing batch from today's ladders, once the stored requests prove they are unchanged."""
    from llm_lab.replay import read_replies

    if not _batch_file(batch).exists():
        sys.stderr.write(f"batch {batch} does not exist\n")
        return 1
    examples, scenes, _ = _ladders()
    return freeze_batch(batch, _read_batch(batch), snapshot_path(_GOLDEN_DIR, batch), read_replies(_LADDER_REPLIES),
                        examples, scenes)


def _ladders() -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Return the ladder examples and expanded scenes by scene key, and each scene's ladder."""
    from llm_lab.label_batch import ladder_groups
    from llm_lab.training.examples import load_worlds, to_scene
    from llm_lab.training.matrix import load_matrix

    examples = {example.id: example for example in load_matrix(_TRAINING / "dialogue_ladders.yaml")}
    worlds = load_worlds(_TRAINING / "worlds.yaml")
    scenes = {key: to_scene(example, worlds) for key, example in examples.items()}
    return examples, scenes, ladder_groups(_TRAINING / "dialogue_ladders.yaml")


def _save_labels(path: Path, batch: int, *, confirmed: bool, correct: bool) -> int:
    """Check a label file, and store it only when the reviewer has confirmed it."""
    if (why := _unusable_batch(batch, new_ok=False)) is not None:
        sys.stderr.write(f"nothing stored: {why}\n")
        return 1
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    seven = batch >= _FIRST_SEVEN_QUESTION_BATCH
    problems = (batch_problems(snapshot_path(_GOLDEN_DIR, batch), _ladders()[1], batch, _read_batch(batch))
                if seven else [])
    if problems:
        sys.stderr.write("nothing stored: " + "\n".join(problems) + "\n")
        return 1
    label_file = _QUESTION_LABEL_FILE if seven else _LABEL_FILE
    try:
        stored = {label.key for label in read_labels(label_file)}
        labels = check_labels(rows, _read_batch(batch), stored, correct=correct, need_failed=seven)
    except LabelError as error:
        sys.stderr.write(f"nothing stored: {error}\n")
        return 1
    if confirmed:
        append_labels(label_file, labels)
    sys.stdout.write(f"{len(labels)} labels {'stored' if confirmed else 'valid, not stored (add --confirmed)'}\n")
    return 0


def _seven_question_batches() -> list[int]:
    """Return the numbers of the existing seven-question batches, in order."""
    return [number for number in _existing_batches() if number >= _FIRST_SEVEN_QUESTION_BATCH]


def _with_ids(items: Sequence[Any]) -> list[tuple[str, Any]]:
    """Give the items without an id the next ones (stored at once, append-only) and pair every item with its id."""
    from llm_lab.labels_todo import todo_boxes

    path = registry_path(_GOLDEN_DIR)
    registry = read_registry(path)
    complete = assign_ids(registry, items)
    if complete != registry:
        write_registry(path, complete)
    return todo_boxes(items, complete)


def _todo_pdf() -> int:
    """Build the one PDF of every frozen reply still to label; it is rebuilt in place after each round of labels."""
    from llm_lab.golden_snapshot import read_snapshot
    from llm_lab.label_batch import load_questions, render_labels
    from llm_lab.labels_todo import todo_items

    problems = golden_problems(_GOLDEN_DIR, _QUESTION_LABEL_FILE, _ladders()[1])
    if problems:
        sys.stderr.write("no to-do built: " + "\n".join(problems) + "\n")
        return 1
    labelled = {label.key for label in read_labels(_QUESTION_LABEL_FILE)}
    snapshots = [read_snapshot(snapshot_path(_GOLDEN_DIR, batch)) for batch in _seven_question_batches()]
    items = todo_items(snapshots, labelled)
    if not items:
        sys.stdout.write("nothing left to label\n")
        return 0
    source = render_labels(f"Labels to do: {len(items)} replies", _with_ids(items), load_questions(),
                           example=("12", "Twelve"))
    sys.stdout.write(f"{compile_pdf(source, _OUT_DIR, _TODO_NAME)}\n{len(items)} replies to label\n")
    return 0


def _save_todo(path: Path, *, confirmed: bool) -> int:
    """Check labels dictated against the to-do PDF, batch by batch, and store them all or none."""
    from llm_lab.labels_todo import split_todo_rows

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    stored = {label.key for label in read_labels(_QUESTION_LABEL_FILE)}
    labels = []
    try:
        per_batch = split_todo_rows(rows, read_registry(registry_path(_GOLDEN_DIR)))
        problems = golden_problems(_GOLDEN_DIR, _QUESTION_LABEL_FILE, _ladders()[1])
        if problems:
            raise LabelError("\n".join(problems))
        for batch, batch_rows in sorted(per_batch.items()):
            labels += check_labels(batch_rows, _read_batch(batch), stored, need_failed=True)
    except (LabelError, RegistryError) as error:
        sys.stderr.write(f"nothing stored: {error}\n")
        return 1
    if confirmed:
        append_labels(_QUESTION_LABEL_FILE, labels)
    sys.stdout.write(f"{len(labels)} labels {'stored' if confirmed else 'valid, not stored (add --confirmed)'}\n")
    return 0


def _labelled_inputs() -> list[JudgeInput]:
    """Return every reply with a human label; a judge never sees one before the reviewer has decided."""
    items = _all_items()
    good_reply = yaml.safe_load(_GOOD_REPLY.read_text(encoding="utf-8"))
    rule = "\n".join([good_reply["judge_rule"], *(f"- {point}" for point in good_reply["points"])])
    return [
        JudgeInput(
            key=item.key, rule=rule, player_message=item.player_message, reply=item.reply,
            facts=item.facts, fail_answer="NO",
        )
        for item in (items[label.key] for label in read_labels(_LABEL_FILE))
    ]


def _question_replies() -> list[SnapshotItem]:
    """Return every reply frozen into a seven-question batch."""
    batches = [b for b in _existing_batches() if b >= _FIRST_SEVEN_QUESTION_BATCH]
    return [item for b in batches for item in read_snapshot(snapshot_path(_GOLDEN_DIR, b))]


def main(argv: Sequence[str] | None = None) -> int:
    """Run one lab command.

    Args:
        argv: Arguments without the program name; None reads the command line.
    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(prog="python -m llm_lab")
    commands = parser.add_subparsers(dest="command", required=True)
    review = commands.add_parser("review-pdf", help="build the blind review PDF")
    review.add_argument("--batch", type=int, default=None, help="default: the newest batch")
    save = commands.add_parser("save-labels", help="check, and optionally store, dictated labels")
    save.add_argument("file", type=Path)
    save.add_argument("--batch", type=int, required=True)
    save.add_argument("--confirmed", action="store_true", help="the reviewer confirmed these labels")
    save.add_argument("--correct", action="store_true", help="replace stored labels; the old lines are kept")
    judge = commands.add_parser("judge", help="run a judge model; needs Ollama")
    judge.add_argument("model")
    judge.add_argument("--view", action="append", choices=get_args(View), help="default: all three")
    judge.add_argument("--checks-only", action="store_true", help="only the obvious right-or-wrong replies")
    judge.add_argument("--questions", action="store_true", help="check the judge, then ask the seven questions")
    freeze = commands.add_parser("freeze-batch", help="snapshot an existing batch's scenes, once")
    freeze.add_argument("batch", type=int, choices=range(_FIRST_SEVEN_QUESTION_BATCH, 100))
    commands.add_parser("check-golden", help="fail if a labelled scene was edited or deleted")
    commands.add_parser("target-batch", help="freeze the written targets no batch holds yet as the next batch")
    commands.add_parser("todo-pdf", help="build the one PDF of every reply still to label")
    todo = commands.add_parser("save-todo", help="check, and optionally store, labels given by to-do id (12)")
    todo.add_argument("file", type=Path)
    todo.add_argument("--confirmed", action="store_true", help="the reviewer confirmed these labels")
    certify = commands.add_parser("certify", help="certify a judge per question against the human labels")
    certify.add_argument("model")
    commands.add_parser("judge-report", help="compare judges with the human labels")
    replay = commands.add_parser("replay", help="play the saved scenes with a model; needs Ollama")
    replay.add_argument("model")
    replay.add_argument("--ladders", action="store_true", help="play the boundary-ladder scenes instead")
    args = parser.parse_args(argv)
    if args.command == "judge" and args.questions:
        return questions_command(args.model, _question_replies())
    if args.command == "judge":
        return judge_command(args.model, _labelled_inputs(), [] if args.checks_only else args.view or get_args(View))
    if args.command == "certify":
        from llm_lab.certification import certify_command

        return certify_command(args.model, read_labels(_QUESTION_LABEL_FILE), _VERDICTS)
    if args.command == "judge-report":
        return report_command(_labelled_inputs(), read_labels(_LABEL_FILE))
    if args.command == "review-pdf":
        return _review_pdf(args.batch or max([*_existing_batches(), _FIRST_SEVEN_QUESTION_BATCH]))
    if args.command == "freeze-batch":
        return _freeze_batch(args.batch)
    if args.command == "target-batch":
        examples, scenes, _ = _ladders()
        return target_batch(_GOLDEN_DIR, examples, scenes)
    if args.command == "todo-pdf":
        return _todo_pdf()
    if args.command == "save-todo":
        return _save_todo(args.file, confirmed=args.confirmed)
    if args.command == "check-golden":
        return check_golden(_GOLDEN_DIR, _QUESTION_LABEL_FILE, _ladders()[1])
    if args.command == "replay":
        from llm_lab.replay_command import replay_command  # Only this command needs the engine.

        if args.ladders:
            _, scenes, _ = _ladders()
            return replay_command(args.model, list(scenes.values()), _LADDER_REPLIES)
        from llm_lab.replay import load_scenes

        return replay_command(args.model, load_scenes(_GENERATION / "outputs.jsonl"), _REPLIES)
    return _save_labels(args.file, args.batch, confirmed=args.confirmed, correct=args.correct)


if __name__ == "__main__":
    raise SystemExit(main())
