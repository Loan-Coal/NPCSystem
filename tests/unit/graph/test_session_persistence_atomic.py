"""
Unit test for the atomicity of write_session_turns (T37.5 / D10-graph-001).

Verifies that DELETE and CREATE run in one transaction: if CREATE raises,
the DELETE is not committed and the dialogue history is preserved.
"""

from __future__ import annotations

import pytest

from npc_engine.graph.infra.session_persistence import write_session_turns


class _FakeResult:
    """Minimal result stub with consume()."""

    async def consume(self) -> None:
        pass


class _TrackingTx:
    """Transaction fake that records queries and raises on CREATE.

    Marks ``committed`` only when ``commit()`` is explicitly called, so the
    test can distinguish "committed" from "rolled back due to exception".
    """

    def __init__(self, session: "_TrackingSession") -> None:
        self._session = session
        self.queries: list[str] = []

    async def run(self, query: str, **params: object) -> _FakeResult:
        """Record the query; raise on CREATE to simulate a mid-transaction failure."""
        self.queries.append(query)
        if "CREATE" in query:
            raise RuntimeError("simulated CREATE failure")
        return _FakeResult()

    async def commit(self) -> None:
        """Flag the session's DELETE as committed (only reached on success)."""
        if any("DETACH DELETE" in q for q in self.queries):
            self._session.delete_was_committed = True

    async def __aenter__(self) -> "_TrackingTx":
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False


class _TrackingSession:
    """Session fake with two code paths.

    - ``run()``  — old auto-commit path; marks DELETE committed immediately.
    - ``begin_transaction()`` — new transactional path; DELETE committed only
      on explicit ``tx.commit()``.
    """

    def __init__(self) -> None:
        self.delete_was_committed: bool = False

    async def run(self, query: str, **params: object) -> _FakeResult:
        """Old auto-commit path: DELETE is committed as soon as run() returns."""
        if "DETACH DELETE" in query:
            self.delete_was_committed = True
        elif "CREATE" in query:
            raise RuntimeError("simulated CREATE failure")
        return _FakeResult()

    async def begin_transaction(self) -> _TrackingTx:
        """New transactional path."""
        return _TrackingTx(self)


@pytest.mark.asyncio
async def test_write_session_turns_atomic_rollback() -> None:
    """When CREATE raises inside write_session_turns, the DELETE must not be committed.

    Before T37.5 the two Cypher statements are auto-commit: the DELETE succeeds
    and is immediately durable, then the CREATE raises — leaving the pair with no
    dialogue history. After T37.5 both run in one transaction; on exception the
    transaction is rolled back and the DELETE is never committed.
    """
    session = _TrackingSession()

    with pytest.raises(RuntimeError, match="simulated CREATE failure"):
        await write_session_turns(
            session,  # type: ignore[arg-type]
            npc_id="npc1",
            player_id="player1",
            turns=["hello"],
        )

    assert not session.delete_was_committed, (
        "DELETE was committed before CREATE raised — write_session_turns is not atomic"
    )
