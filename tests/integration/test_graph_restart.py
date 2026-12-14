"""
test_graph_restart.py - GraphDB survives a Neo4j restart while the app stays up.

A restart leaves dead connections in the driver's pool. Unless the driver tests an idle connection before
handing it out, the first request after the restart fails with 503.

Does NOT: start Neo4j; the server is a local TCP socket that speaks just enough Bolt 5.0.
"""

from __future__ import annotations

import asyncio
import struct

import pytest

from npc_engine.config import Settings
from npc_engine.graph.infra import db as db_module
from npc_engine.graph.infra.db import GraphDB

_BOLT_5_0 = b"\x00\x00\x00\x05"
_RUN, _PULL = 0x10, 0x3F
_SUCCESS_EMPTY = b"\xb1\x70\xa0"
_SUCCESS_HELLO = b"\xb1\x70\xa2\x86server\x8bNeo4j/5.0.0\x8dconnection_id\x81a"
_SUCCESS_FIELDS = b"\xb1\x70\xa1\x86fields\x91\x81n"
_RECORD_ONE = b"\xb1\x71\x91\x01"
_HELLO = 0x01


class _FakeNeo4j:
    """Answers every query with one record; `restart()` drops all open connections, as a server restart does."""

    def __init__(self) -> None:
        self._writers: list[asyncio.StreamWriter] = []
        self._server: asyncio.Server | None = None
        self.port = 0

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def restart(self) -> None:
        for writer in self._writers:
            writer.close()
        self._writers.clear()
        await asyncio.sleep(0.05)

    async def stop(self) -> None:
        await self.restart()
        assert self._server is not None
        self._server.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.append(writer)
        try:
            await reader.readexactly(20)  # magic and four proposed versions
            writer.write(_BOLT_5_0)
            while True:
                for reply in self._replies(await self._message(reader)):
                    writer.write(struct.pack(">H", len(reply)) + reply + b"\x00\x00")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            return

    @staticmethod
    async def _message(reader: asyncio.StreamReader) -> bytes:
        body = b""
        while True:
            (size,) = struct.unpack(">H", await reader.readexactly(2))
            if size == 0 and body:
                return body
            body += await reader.readexactly(size)

    @staticmethod
    def _replies(message: bytes) -> list[bytes]:
        tag = message[1]
        if tag == _HELLO:
            return [_SUCCESS_HELLO]
        if tag == _RUN:
            return [_SUCCESS_FIELDS]
        if tag == _PULL:
            return [_RECORD_ONE, _SUCCESS_EMPTY]
        return [] if tag == 0x02 else [_SUCCESS_EMPTY]  # 0x02 is GOODBYE


async def _query(graph_db: GraphDB) -> int:
    async with graph_db.get_session() as session:
        record = await (await session.run("RETURN 1 AS n")).single()
        return int(record["n"])


@pytest.mark.asyncio
async def test_first_query_after_a_restart_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pooled connection died with the server; the query gets a fresh one instead of an outage."""
    monkeypatch.setattr(db_module, "IDLE_CHECK_SECONDS", 0.0, raising=False)  # do not wait for it to go idle
    server = _FakeNeo4j()
    await server.start()
    settings = Settings(API_KEY_SECRET="x" * 40, NEO4J_URI=f"bolt://127.0.0.1:{server.port}")
    graph_db = GraphDB(settings=settings)
    await graph_db.connect()
    try:
        assert await _query(graph_db) == 1
        await server.restart()
        assert await _query(graph_db) == 1
    finally:
        await graph_db.close()
        await server.stop()


def test_idle_check_is_shorter_than_a_neo4j_restart() -> None:
    """A restart takes over 10 s, so every connection it killed has been idle long enough to be tested."""
    assert 0 < db_module.IDLE_CHECK_SECONDS <= 10
