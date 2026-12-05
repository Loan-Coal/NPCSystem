"""
Package: demo_game.state
Layer: demo_game (external client — zero npc_engine imports)
Purpose: Graph state management — snapshot export/restore, derived-field stripping,
         restore safety guard, and arc selection enum.
Public surface: snapshot.do_snapshot, snapshot.do_restore, restore_guard, derived_fields,
                arc_choice.ArcChoice
"""

from __future__ import annotations
