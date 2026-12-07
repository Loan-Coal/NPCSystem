"""
Layer: engines
Purpose: Named integer constants for the 0-100 action priority system (DEC-083).
         Engines compare goal urgency against these thresholds — never raw integers.
Does NOT: contain logic, import from any other module, or instantiate objects.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Priority thresholds
# ---------------------------------------------------------------------------

ROUTINE_PRIORITY: int = 50
"""Goals at or below this urgency defer to the routine engine."""

MAX_URGENCY: int = 100
"""Hard ceiling for urgency values."""
