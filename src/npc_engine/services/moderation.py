"""
Layer: services
Purpose: Input and output content-moderation checks against the game's content rating ceiling.
Does NOT: call the LLM, query Neo4j, or raise exceptions from OutputModerationService.
"""

from __future__ import annotations

import re

from npc_engine.config import ContentRating
from npc_engine.utils.errors import ContentRatingViolationError

# Conservative blocklists per content ceiling.
# "mature" is empty — no restrictions (preserves all existing behaviour).
# Terms are lower-cased; the compiled pattern uses IGNORECASE for hot-path efficiency.
_EVERYONE_BLOCKED_TERMS: frozenset[str] = frozenset(
    {"murder", "gore", "pornography", "rape", "torture", "mutilate", "beheading", "snuff"}
)
_TEEN_BLOCKED_TERMS: frozenset[str] = frozenset(
    {"pornography", "rape", "snuff", "mutilate", "beheading"}
)

BLOCKLISTS: dict[str, frozenset[str]] = {
    "everyone": _EVERYONE_BLOCKED_TERMS,
    "teen": _TEEN_BLOCKED_TERMS,
    "mature": frozenset(),
}


def _compile_blocklist(blocklist: frozenset[str]) -> re.Pattern[str] | None:
    """Return a compiled word-boundary pattern for blocklist, or None when empty."""
    if not blocklist:
        return None
    escaped = sorted(re.escape(term) for term in blocklist)
    return re.compile(r"\b(" + "|".join(escaped) + r")\b", re.IGNORECASE)


class InputModerationService:
    """Checks player input against the effective content rating ceiling.

    Raises ContentRatingViolationError on rejection; returns None on pass.
    The blocklist and rating are injected at construction time for testability.
    The regex is compiled once in __init__ for an O(n) hot path.

    Args:
        blocklist: Lower-cased terms forbidden under the effective rating.
        rating: Human-readable name of the ceiling (stored in raised errors).
    """

    def __init__(self, blocklist: frozenset[str], rating: str) -> None:
        """Compile the blocklist into a single regex for fast repeated matching.

        Args:
            blocklist: Forbidden terms (case-insensitive word-boundary scan).
            rating: Content rating label stored in ContentRatingViolationError.
        """
        self._rating = rating
        self._pattern = _compile_blocklist(blocklist)

    def check(self, player_message: str, player_id: str) -> None:
        """Raise ContentRatingViolationError if message contains a blocked term.

        Args:
            player_message: The raw player input string.
            player_id: Used to populate the error for structured logging.

        Raises:
            ContentRatingViolationError: When any blocked term is found.
        """
        if self._pattern is None:
            return
        if self._pattern.search(player_message):
            raise ContentRatingViolationError(player_id=player_id, rating=self._rating)


class OutputModerationService:
    """Post-generation check: flags NPC output that violates the content ceiling.

    Uses the same blocklist mechanism as InputModerationService. Returns a bool
    rather than raising so the handler can substitute a canned response.
    The regex is compiled once in __init__ for O(n) repeated checks.

    Args:
        blocklist: Lower-cased terms forbidden in NPC output under the effective rating.
    """

    def __init__(self, blocklist: frozenset[str]) -> None:
        """Compile the blocklist into a single regex for fast repeated matching.

        Args:
            blocklist: Forbidden terms (case-insensitive word-boundary scan).
        """
        self._pattern = _compile_blocklist(blocklist)

    def is_over_ceiling(self, npc_response: str) -> bool:
        """Return True if npc_response contains any blocked term.

        Args:
            npc_response: The raw NPC response string from the LLM.

        Returns:
            True when the response violates the ceiling; False otherwise.
        """
        if self._pattern is None:
            return False
        return bool(self._pattern.search(npc_response))


def build_input_check(rating: ContentRating) -> InputModerationService:
    """Construct InputModerationService for the given content rating ceiling.

    Args:
        rating: Effective content ceiling from Settings.CONTENT_RATING.

    Returns:
        InputModerationService wired with the appropriate blocklist.
    """
    return InputModerationService(blocklist=BLOCKLISTS[rating], rating=rating)


def build_output_check(rating: ContentRating) -> OutputModerationService:
    """Construct OutputModerationService for the given content rating ceiling.

    Args:
        rating: Effective content ceiling from Settings.CONTENT_RATING.

    Returns:
        OutputModerationService wired with the appropriate blocklist.
    """
    return OutputModerationService(blocklist=BLOCKLISTS[rating])
