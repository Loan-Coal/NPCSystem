"""
Layer: engines
Purpose: Frozen dataclass DTOs for trade offer/result payloads.
Does NOT: perform I/O or business logic.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TradeResult:
    """Immutable result of a trade offer evaluation.

    Attributes:
        accepted: True if the offer was accepted and the transfer executed.
        fair_price: The price the engine asks for the item; None when it is not for sale.
        final_price: The agreed price paid; None when the offer was rejected.
        rejection_reason: Human-readable explanation when offer is rejected; None on accept.
    """

    accepted: bool
    fair_price: int | None
    final_price: int | None
    rejection_reason: str | None
