"""
Module: run
Layer: demo_game (external client)
Purpose: Scripted hackathon demo runner. Plays the docs/DEMO_SCRIPT.md scenario
         end-to-end via the engine HTTP API, covering all Phase 6 engine beats.

Usage:
    make demo-run              # live run (calls LLM, warms cache)
    make demo-run ARGS=--dry-run    # print scene sequence, no API calls
    make demo-run ARGS=--cached     # read-only cache; error on miss (recording)

Requires:
    - docker-compose services running (make demo-seed already done)
    - .env.demo with NPC_BASE_URL, NPC_API_KEY, (optionally) OPENAI_API_KEY
    - demo_game/requirements.txt installed in active venv
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, cast

from demo_game.client import EngineClient
from demo_game.config import DemoConfig
from demo_game.net.encoding_utils import ensure_utf8_stdout
from demo_game.runners.transcript import RecordingClientWrapper, TranscriptRecorder
from demo_game.runners.run_scenes import (
    AntiHallucinationBeat,
    BranchBeat,
    BribeScene,
    ClockTick,
    CorrectRumorScene,
    DeceptionRevealScene,
    DialogueBeat,
    EmotionDisplay,
    PlayerModelDisplay,
    EventFire,
    ForcedEventTick,
    GossipBoundaryTick,
    MemoryConsolidate,
    NarratorCue,
    PropagatedReputationAct,
    QuestDisplay,
    ReputationDisplay,
    RumorTraceDisplay,
    Scene,
    SeedCheck,
    SpreadRumorScene,
    StreamingDialogueBeat,
    WorldFeed,
)
from demo_game.beats.determinism_beat import DeterminismBeat
from demo_game.beats.proactive_dialogue_beat import ProactiveDialogueBeat
from demo_game.beats.remembers_you_beat import RemembersYouBeat
from demo_game.constants import DEMO_CACHE_VERSION as _PROMPT_VERSION

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = _REPO_ROOT / ".cache" / "demo"


class LLMCache:
    """Hash-keyed disk cache for LLM dialogue responses.

    Key: sha256(npc_id + player_input + PROMPT_VERSION). Value: raw dialogue response dict.
    Cache miss with readonly=True raises CacheMissError. enabled=False serves no hits and
    writes nothing, so every beat reaches the engine (the live pillar eval, T25.6).
    """

    class CacheMissError(RuntimeError):
        """Raised on a cache miss when --cached is set."""

    def __init__(self, readonly: bool = False, enabled: bool = True) -> None:
        self.readonly = readonly
        self.enabled = enabled
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _key(self, npc_id: str, player_input: str) -> str:
        raw = f"{npc_id}:{player_input}:{_PROMPT_VERSION}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def get(self, npc_id: str, player_input: str) -> dict[str, Any] | None:
        """Return the cached response dict, or None on a miss or when disabled."""
        if not self.enabled:
            return None
        path = CACHE_DIR / f"{self._key(npc_id, player_input)}.json"
        if path.exists():
            return cast(dict[str, Any], json.loads(path.read_text()))
        return None

    def put(self, npc_id: str, player_input: str, response: dict[str, Any]) -> None:
        """Write a response to cache; raises CacheMissError if readonly; no-op when disabled."""
        if not self.enabled:
            return
        if self.readonly:
            truncated = repr(player_input)[:40]
            raise LLMCache.CacheMissError(
                f"Cache miss for npc={npc_id!r} input={truncated} "
                "and --cached flag is set. Run without --cached to warm the cache."
            )
        path = CACHE_DIR / f"{self._key(npc_id, player_input)}.json"
        path.write_text(json.dumps(response, indent=2))


# ---------------------------------------------------------------------------
# Scene list -- full Phase 6 coverage (all S6 engine beats)
# ---------------------------------------------------------------------------
SCENES: list[Scene] = [
    NarratorCue(
        name="intro",
        text="=== NPCSystem Demo -- Hackathon June 6, 2026 ===",
    ),
    SeedCheck(
        name="seed_check",
        delay_before_ms=500,
        npc_id="captain_sorn",
        required_edge_target="northern_war_begins",
    ),

    # -----------------------------------------------------------------------
    # ACT 1 -- Gossip chain (S6.0 + S6.4 streaming)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_event_cue",
        delay_before_ms=1000,
        text="[ACT 1] World at peace. Captain Sorn knows something we don't -- yet.",
    ),
    EventFire(
        name="war_event",
        delay_before_ms=2000,
        epoch="war",
        active_conditions=["northern_war_active"],
    ),
    NarratorCue(
        name="pre_tick_cue",
        delay_before_ms=500,
        text="[NARRATION] Clock advances. Gossip propagates: Sorn -> Mira -> Henryk.",
    ),
    ClockTick(name="tick_1", delay_before_ms=1000, delta_ticks=1),
    ClockTick(name="tick_2", delay_before_ms=500, delta_ticks=1),
    ClockTick(name="tick_3", delay_before_ms=500, delta_ticks=1),
    NarratorCue(
        name="pre_sorn_cue",
        delay_before_ms=1000,
        text="[NARRATION] Ask Captain Sorn -- streaming dialogue, direct knowledge.",
    ),
    StreamingDialogueBeat(
        name="beat_1_sorn",
        delay_before_ms=500,
        npc_id="captain_sorn",
        label="Captain Sorn",
        player_input="Captain, what's happening in the north?",
    ),
    NarratorCue(
        name="pre_mira_cue",
        delay_before_ms=2000,
        text="[NARRATION] Mira -- second-hand. Watch the faction name drift.",
    ),
    StreamingDialogueBeat(
        name="beat_2_mira",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
        label="Mira",
        player_input="Mira, have you heard any news from the north?",
    ),
    NarratorCue(
        name="pre_henryk_cue",
        delay_before_ms=2000,
        text="[NARRATION] Old Henryk -- third hand, fully garbled. Open the KNOWLEDGE sidebar.",
    ),
    StreamingDialogueBeat(
        name="beat_3_henryk",
        delay_before_ms=500,
        npc_id="old_henryk",
        label="Old Henryk",
        player_input="Henryk, I heard there was trouble up north?",
    ),

    # -----------------------------------------------------------------------
    # ACT 2 -- Quest + market fire + emotion change (S6.1)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_quest_cue",
        delay_before_ms=2000,
        text="[ACT 2] Engine-generated quest: Aldric wants the ancient amulet returned.",
    ),
    QuestDisplay(
        name="quest_display",
        delay_before_ms=500,
        quest_id="aldric_deliver_quest",
    ),
    EventFire(
        name="market_fire",
        delay_before_ms=2000,
        epoch="war",
        active_conditions=["northern_war_active", "market_fire_active"],
    ),
    NarratorCue(
        name="pre_aldric_cue",
        delay_before_ms=1000,
        text="[NARRATION] Second event -- fire in Market Square. Aldric's emotion shifts.",
    ),
    StreamingDialogueBeat(
        name="beat_4_aldric",
        delay_before_ms=500,
        npc_id="aldric_merchant",
        label="Aldric",
        player_input="Aldric, are you alright? Was that fire near your stall?",
    ),
    EmotionDisplay(
        name="aldric_emotion",
        delay_before_ms=500,
        npc_id="aldric_merchant",
    ),

    # -----------------------------------------------------------------------
    # ACT 3 -- Bribe + political consequence (S6.2)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_bribe_cue",
        delay_before_ms=2000,
        text="[ACT 3] Bribe Lira -- player pays 20g, standing with Thieves' Guild improves.",
    ),
    BribeScene(
        name="bribe_lira",
        delay_before_ms=500,
        player_id="player_demo",
        npc_id="lira_fence",
        faction_id="thieves_guild",
    ),
    ReputationDisplay(
        name="standing_after_bribe",
        delay_before_ms=500,
        player_id="player_demo",
        faction_id="thieves_guild",
    ),
    NarratorCue(
        name="lira_response_cue",
        delay_before_ms=1000,
        text="[NARRATION] Lira's response after the bribe -- same chaos, different tone.",
    ),
    StreamingDialogueBeat(
        name="beat_5_lira",
        delay_before_ms=500,
        npc_id="lira_fence",
        label="Lira",
        player_input="Lira, did you hear about the fire? Seems like your kind of chaos.",
    ),

    # -----------------------------------------------------------------------
    # ACT 4 -- Memory recall (S6.3)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_memory_cue",
        delay_before_ms=2000,
        text="[ACT 4] Memory consolidation -- Mira's session turns become a permanent Memory node.",
    ),
    MemoryConsolidate(
        name="mira_memory",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
        player_id="player_demo",
    ),

    # -----------------------------------------------------------------------
    # ACT 5 -- Events engine military beat + WORLD feed (S6.5 + S6.0)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_military_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 5] Events engine tick -- the Iron Legion advance template "
            "fires at the barracks."
        ),
    ),
    ForcedEventTick(name="military_tick", delay_before_ms=1000, template_id="evt_21_iron_legion_advance"),
    NarratorCue(
        name="pre_world_feed_cue",
        delay_before_ms=500,
        text="[NARRATION] WORLD feed -- military event surfaced by the events engine.",
    ),
    WorldFeed(
        name="world_feed_battle",
        delay_before_ms=500,
        limit=8,
    ),

    # -----------------------------------------------------------------------
    # ACT 6 -- Networked reputation (S8.3)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_rep_act_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 6] Networked reputation. Player commits a notable act at Market Square. "
            "Gossip carries it to the Tavern. Mira has never met you -- but she heard."
        ),
    ),
    PropagatedReputationAct(
        name="rep_act_market",
        delay_before_ms=500,
        player_id="player_demo",
    ),
    ReputationDisplay(
        name="standing_after_rep_act",
        delay_before_ms=500,
        player_id="player_demo",
        faction_id="merchants_guild",
    ),
    NarratorCue(
        name="pre_rep_propagate_cue",
        delay_before_ms=1000,
        text="[NARRATION] Clock advances. Gossip tick propagates the reputation event to the tavern.",
    ),
    ClockTick(name="rep_tick_1", delay_before_ms=500, delta_ticks=1),
    ClockTick(name="rep_tick_2", delay_before_ms=500, delta_ticks=1),
    ClockTick(name="rep_tick_3", delay_before_ms=500, delta_ticks=1),
    NarratorCue(
        name="pre_mira_rep_cue",
        delay_before_ms=1000,
        text=(
            "[NARRATION] Player travels to the Tavern. Mira has no direct standing edge "
            "with this player. Watch context.propagated_reputation fire Rule 12."
        ),
    ),
    StreamingDialogueBeat(
        name="beat_6_mira_propagated",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
        label="Mira (propagated rep)",
        player_input="Good evening. First time in your establishment.",
    ),

    # -----------------------------------------------------------------------
    # ACT 7 -- Rumor warfare: plant → propagate → correct → verify (S10.4)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_rumor_arc_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 7] Rumor warfare. Plant a lie with Lira. "
            "Watch it drift to Mira. Correct it at the source. "
            "Old Henryk still believes it."
        ),
    ),
    SpreadRumorScene(
        name="plant_rumor",
        delay_before_ms=500,
        target_npc_id="lira_fence",
        rumor_text=(
            "A hooded stranger was seen leaving the castle gates "
            "at midnight carrying stolen gold."
        ),
        severity=70,
    ),
    NarratorCue(
        name="pre_propagate_cue",
        delay_before_ms=1000,
        text="[NARRATION] Clock advances to the next gossip tick. The engine propagates the lie to Mira.",
    ),
    GossipBoundaryTick(name="rumor_gossip_tick", delay_before_ms=500),
    RumorTraceDisplay(
        name="trace_after_propagate",
        delay_before_ms=500,
    ),
    NarratorCue(
        name="pre_mira_rumor_cue",
        delay_before_ms=1000,
        text="[NARRATION] Mira references the lie. Rule 5 knowledge guard: she KNOWS_ABOUT it.",
    ),
    StreamingDialogueBeat(
        name="beat_mira_believes_rumor",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
        label="Mira (believes rumor)",
        player_input="Mira, I heard some strange news about the castle last night...",
    ),
    NarratorCue(
        name="pre_correct_cue",
        delay_before_ms=2000,
        text="[NARRATION] Player corrects the lie at Mira. Her belief is now 'corrected'.",
    ),
    CorrectRumorScene(
        name="correct_at_mira",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
    ),
    NarratorCue(
        name="pre_mira_corrected_cue",
        delay_before_ms=1000,
        text="[NARRATION] Same question — corrected edge excluded from context. Mira no longer knows.",
    ),
    StreamingDialogueBeat(
        name="beat_mira_corrected",
        delay_before_ms=500,
        npc_id="mira_innkeeper",
        label="Mira (corrected)",
        player_input="Mira, what do you make of that business at the castle last night?",
    ),
    NarratorCue(
        name="pre_henryk_still_believes_cue",
        delay_before_ms=2000,
        text=(
            "[NARRATION] Old Henryk is DOWNSTREAM. His edge is not corrected. "
            "He still believes it. Correction is LOCAL — the graph proves it."
        ),
    ),
    StreamingDialogueBeat(
        name="beat_henryk_downstream",
        delay_before_ms=500,
        npc_id="old_henryk",
        label="Old Henryk (downstream — still believes)",
        player_input="Henryk, did you hear anything odd about the castle guards recently?",
    ),

    # -----------------------------------------------------------------------
    # ACT 8 -- Determinism proof (EXP-92)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_determinism_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 8] Determinism proof. Same tick_override=42 called twice. "
            "Both runs must produce identical seeds — proving replayable gossip."
        ),
    ),
    DeterminismBeat(
        name="determinism_check",
        delay_before_ms=500,
    ),

    # -----------------------------------------------------------------------
    # ACT 9 -- Anti-hallucination guard (EXP-85)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="pre_anti_halluc_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 9] Anti-hallucination guard. Aldric is NOT in the gossip chain. "
            "Ask him about the war -- he has no KNOWS_ABOUT edge, so the engine deflects."
        ),
    ),
    AntiHallucinationBeat(
        name="beat_anti_hallucination",
        delay_before_ms=500,
    ),

    # -----------------------------------------------------------------------
    # ACT 10 -- Cross-session memory recall (EXP-81)
    # -----------------------------------------------------------------------
    NarratorCue(name="act10_narrator", delay_before_ms=800,
        text="ACT 10 — Memory: The innkeeper recalls your history."),
    RemembersYouBeat(name="act10_remembers_you"),

    # -----------------------------------------------------------------------
    # ACT 11 -- Proactive NPC dialogue (EXP-205)
    # -----------------------------------------------------------------------
    NarratorCue(
        name="act11_narrator",
        delay_before_ms=2000,
        text=(
            "[ACT 11] Proactive NPC dialogue. An NPC hails the player "
            "without being prompted — the engine initiates."
        ),
    ),
    ProactiveDialogueBeat(name="act11_proactive"),

    # -----------------------------------------------------------------------
    # ACT 12 -- Intrigue (G3.1): deception "tell" + the NPC's model of you
    # -----------------------------------------------------------------------
    NarratorCue(
        name="act12_intrigue_cue",
        delay_before_ms=2000,
        text=(
            "[ACT 12] Intrigue. Lira spreads a planted lie; the engine flags it as a "
            "deliberate deception, and each NPC quietly forms a model of you."
        ),
    ),
    DeceptionRevealScene(name="act12_deception", npc_id="lira_fence"),
    ClockTick(name="act12_tick", delay_before_ms=500, delta_ticks=1),
    PlayerModelDisplay(name="act12_player_model", npc_id="mira_innkeeper"),
    NarratorCue(
        name="act12_branch_cue",
        delay_before_ms=500,
        text="[ACT 12] A player choice forks the world — spare Garrick, or turn him in.",
    ),
    BranchBeat(name="act12_branch", option_index=0),

    NarratorCue(
        name="outro",
        delay_before_ms=1000,
        text=(
            "=== Demo complete. 12 acts. "
            "Phase 6 + Phase 8 networked reputation + Phase 10 rumor warfare "
            "+ EXP-85 anti-hallucination guard + EXP-92 determinism proof "
            "+ EXP-81 cross-session memory + EXP-205 proactive NPC dialogue "
            "+ intrigue (deception tell + player-model) covered. ==="
        ),
    ),
]


# ---------------------------------------------------------------------------
# Cinematic formatting constants
# ---------------------------------------------------------------------------
_CUE_RULE_DEFAULT_CHAR: str = "-"
_CUE_RULE_DEFAULT_WIDTH: int = 60
_CUE_RULE_CINEMATIC_CHAR: str = "="
_CUE_RULE_CINEMATIC_WIDTH: int = 78
_STEP_PREFIX_DEFAULT: str = "  >  "
_STEP_PREFIX_CINEMATIC: str = "  >>  "
_OK_PREFIX_DEFAULT: str = "  ok "
_OK_PREFIX_CINEMATIC: str = "  [ok] "
_DONE_PREFIX_CINEMATIC: str = "  DONE  "


def _format_cue(msg: str, *, cinematic: bool) -> str:
    """Return a formatted narration cue string.

    Args:
        msg: The cue text to display.
        cinematic: When True use wide '=' rules; when False use 60-char '-' rules.
    Returns:
        A multi-line string with rule, message, rule.
    """
    if cinematic:
        rule = _CUE_RULE_CINEMATIC_CHAR * _CUE_RULE_CINEMATIC_WIDTH
        return f"\n{rule}\n  {msg}\n{rule}"
    rule = _CUE_RULE_DEFAULT_CHAR * _CUE_RULE_DEFAULT_WIDTH
    return f"\n{rule}\n  {msg}\n{rule}"


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
class DemoRunner:
    """Executes the scripted demo scene list against the engine HTTP API."""

    def __init__(
        self,
        dry_run: bool = False,
        cached: bool = False,
        cinematic: bool = False,
        cache: LLMCache | None = None,
        recorder: TranscriptRecorder | None = None,
    ) -> None:
        self.dry_run = dry_run
        self.cinematic = cinematic
        self.cache = cache if cache is not None else LLMCache(readonly=cached)
        self.recorder = recorder
        cfg = DemoConfig()
        self.client: EngineClient = EngineClient(cfg.NPC_BASE_URL, cfg.NPC_API_KEY, admin_url=cfg.NPC_ADMIN_URL)
        if recorder is not None:  # wrap both: admin calls ride _admin_client (T32.1c)
            self.client._client = RecordingClientWrapper(self.client._client, recorder)
            self.client._admin_client = RecordingClientWrapper(self.client._admin_client, recorder)

    def run(self, on_scene: Callable[[Scene], None] | None = None) -> None:
        """Execute all scenes in order.

        Args:
            on_scene: Optional observer called with each scene just before it executes
                (used by scripts/demo_run_live.py to know which act a failure landed in).
        """
        start = time.monotonic()
        skip_delays = self.dry_run or self.cache.readonly
        for scene in SCENES:
            if scene.delay_before_ms and not skip_delays:
                time.sleep(scene.delay_before_ms / 1000)
            if on_scene is not None:
                on_scene(scene)
            scene.execute(self)
        elapsed = time.monotonic() - start
        self.print_done(elapsed_s=elapsed)

    def print_step(self, msg: str) -> None:
        """Print a step line (cinematic: wider arrow prefix)."""
        prefix = _STEP_PREFIX_CINEMATIC if self.cinematic else _STEP_PREFIX_DEFAULT
        print(f"{prefix}{msg}")

    def print_ok(self, msg: str) -> None:
        """Print a result line (cinematic: bracketed ok prefix)."""
        prefix = _OK_PREFIX_CINEMATIC if self.cinematic else _OK_PREFIX_DEFAULT
        print(f"{prefix}{msg}")

    def print_cue(self, msg: str) -> None:
        """Print a narration bar (cinematic: wide '=' rules)."""
        print(_format_cue(msg, cinematic=self.cinematic))

    def print_done(self, elapsed_s: float) -> None:
        """Print the run-complete line (cinematic: rule + DONE block)."""
        if self.cinematic:
            rule = _CUE_RULE_CINEMATIC_CHAR * _CUE_RULE_CINEMATIC_WIDTH
            print(f"\n{rule}\n{_DONE_PREFIX_CINEMATIC}{elapsed_s:.1f}s elapsed\n{rule}")
        else:
            print(f"\n[done] {elapsed_s:.1f}s elapsed")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def _parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the demo runner."""
    parser = argparse.ArgumentParser(description="NPCSystem scripted demo runner")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print scene sequence without API calls.")
    parser.add_argument("--cached", action="store_true",
                        help="Read-only cache; error on miss. Use for final recording.")
    parser.add_argument("--cinematic", action="store_true",
                        help="Formatted, recording-friendly output (wide rules, clean spacing).")
    return parser.parse_args()


def main() -> None:
    """Entry point."""
    ensure_utf8_stdout()  # ISSUE-100: cue glyphs (→, ×, em-dash) crash cp1252 stdout
    args = _parse_args()

    if args.dry_run and args.cached:
        print("Error: --dry-run and --cached are mutually exclusive.", file=sys.stderr)
        sys.exit(1)

    mode = "DRY-RUN" if args.dry_run else ("CACHED" if args.cached else "LIVE")
    cinematic_tag = " CINEMATIC" if args.cinematic else ""
    print(f"[demo_run] mode={mode}{cinematic_tag}")

    runner = DemoRunner(dry_run=args.dry_run, cached=args.cached, cinematic=args.cinematic)
    try:
        runner.run()
    except LLMCache.CacheMissError as exc:
        print(f"\n[cache miss] {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n[interrupted]")
        sys.exit(0)


if __name__ == "__main__":
    main()
