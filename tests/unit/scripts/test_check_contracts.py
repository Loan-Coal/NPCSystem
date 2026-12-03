"""
test_check_contracts.py - Unit tests for check_contracts CLI script.

Does NOT: touch the real contracts directory or file system outside mocking.

Dependencies injected: None.
"""

from __future__ import annotations

from unittest.mock import patch

from npc_engine.scripts.check_contracts import main


def test_main_calls_load_engine_contracts_exactly_once() -> None:
    """main() must call load_engine_contracts exactly once even though it also checks test paths."""
    with patch("npc_engine.scripts.check_contracts.load_engine_contracts") as mock_load:
        mock_load.return_value = []
        main()
    mock_load.assert_called_once()
