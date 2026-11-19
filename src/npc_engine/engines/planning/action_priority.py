"""
Module: action_priority
Layer: engines
Purpose: Named integer constants for the 0-100 action priority system (DEC-083).
         Engines compare goal urgency against these thresholds — never raw integers.
Dependencies: None (pure constants module).
Used by: npc_engine.engines.planning.goal_former,
         npc_engine.engines.planning.action_selector
Does NOT: contain logic, import from any other module, or instantiate objects.
Dependencies injected: None.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Priority thresholds
# ---------------------------------------------------------------------------

ROUTINE_PRIORITY: int = 50
"""Goals at or below this urgency defer to the routine engine."""

MAX_URGENCY: int = 100
"""Hard ceiling for urgency values."""
