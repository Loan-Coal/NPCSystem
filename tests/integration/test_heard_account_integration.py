"""
Layer: tests/integration
Purpose: Verifies HEARD_ACCOUNT edge semantics and KNOWS_ABOUT immutability on re-tell.
         A witness keeps its original knowledge; each teller produces one HEARD_ACCOUNT.
Does NOT: test distortion logic, the gossip handler, or the RNG gate.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD env vars.
"""
from __future__ import annotations

import os
from uuid import uuid4

import pytest

from npc_engine.config import Settings
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.gossip.gossip_batch_queries import write_batch_knowledge_propagation

_SETUP_WITNESS = """
CREATE (witness:Character {id: $witness}),
       (teller_a:Character {id: $teller_a}),
       (teller_b:Character {id: $teller_b}),
       (listener:Character {id: $listener}),
       (evt:Event {id: $event_id, summary: 'The truth happened.', severity: 50}),
       (witness)-[:KNOWS_ABOUT {knowledge_state: 'knows', distortion_level: 0, learned_at_tick: 1}]->(evt)
"""


def _make_graph_db() -> GraphDB:
    """Build a GraphDB wired to the eval-stack Neo4j, or skip if env vars are absent."""
    uri, user, password = (os.getenv(k) for k in ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD"))
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    return GraphDB(Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri, NEO4J_USER=user, NEO4J_PASSWORD=password,
    ))


def _ids() -> dict[str, str]:
    suffix = uuid4().hex[:8]
    return {k: f"{k}-ha-{suffix}" for k in ("witness", "teller_a", "teller_b", "listener", "event_id")}


@pytest.mark.asyncio
async def test_witness_keeps_original_knows_about_when_retold() -> None:
    """KNOWS_ABOUT must not be overwritten when a witness is told a distorted version.

    The witness already has knowledge_state='knows', distorted_summary=null.
    After propagation with a distorted account, their KNOWS_ABOUT edge must be unchanged
    — the new query uses ON CREATE SET, not SET on all fields.
    """
    graph_db = _make_graph_db()
    ids = _ids()
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_WITNESS, **ids)

        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["witness"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 70,
                "distorted_summary": "A terrible catastrophe!",
                "tick_id": 5,
                "source_character_id": ids["teller_a"],
            }])

        async with graph_db.get_session() as session:
            result = await session.run(
                "MATCH (w:Character {id: $wid})-[k:KNOWS_ABOUT]->(e:Event {id: $eid}) "
                "RETURN k.distorted_summary AS ds, k.knowledge_state AS ks",
                wid=ids["witness"], eid=ids["event_id"],
            )
            record = await result.single()

        assert record is not None
        assert record["ks"] == "knows", (
            f"witness knowledge_state mutated to {record['ks']!r}; ON CREATE SET must not overwrite existing edge"
        )
        assert record["ds"] is None, (
            f"witness distorted_summary mutated to {record['ds']!r}; original KNOWS_ABOUT must be preserved"
        )
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()


@pytest.mark.asyncio
async def test_two_tellers_produce_two_heard_account_edges() -> None:
    """Two different tellers for the same event produce two separate HEARD_ACCOUNT edges."""
    graph_db = _make_graph_db()
    ids = _ids()
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_WITNESS, **ids)

        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [
                {
                    "receiver_id": ids["listener"],
                    "event_id": ids["event_id"],
                    "knowledge_state": "rumor",
                    "distortion_type": "exaggeration",
                    "distortion_level": 40,
                    "distorted_summary": "Version from A",
                    "tick_id": 2,
                    "source_character_id": ids["teller_a"],
                },
                {
                    "receiver_id": ids["listener"],
                    "event_id": ids["event_id"],
                    "knowledge_state": "rumor",
                    "distortion_type": "omission",
                    "distortion_level": 20,
                    "distorted_summary": "Version from B",
                    "tick_id": 3,
                    "source_character_id": ids["teller_b"],
                },
            ])

        async with graph_db.get_session() as session:
            result = await session.run(
                "MATCH (l:Character {id: $lid})-[h:HEARD_ACCOUNT]->(e:Event {id: $eid}) "
                "RETURN h.source_character_id AS src, h.account AS account ORDER BY src",
                lid=ids["listener"], eid=ids["event_id"],
            )
            rows = [dict(r) async for r in result]

        srcs = {r["src"] for r in rows}
        assert len(rows) == 2, f"expected 2 HEARD_ACCOUNT edges, got {len(rows)}: {rows}"
        assert ids["teller_a"] in srcs and ids["teller_b"] in srcs
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()


@pytest.mark.asyncio
async def test_same_teller_twice_gives_one_updated_heard_account() -> None:
    """The same teller telling the same event twice updates one HEARD_ACCOUNT edge, not two."""
    graph_db = _make_graph_db()
    ids = _ids()
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_WITNESS, **ids)

        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 30,
                "distorted_summary": "First telling",
                "tick_id": 2,
                "source_character_id": ids["teller_a"],
            }])

        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 60,
                "distorted_summary": "Second telling",
                "tick_id": 5,
                "source_character_id": ids["teller_a"],
            }])

        async with graph_db.get_session() as session:
            result = await session.run(
                "MATCH (l:Character {id: $lid})-[h:HEARD_ACCOUNT]->(e:Event {id: $eid}) "
                "RETURN count(h) AS cnt, head(collect(h.account)) AS latest",
                lid=ids["listener"], eid=ids["event_id"],
            )
            record = await result.single()

        assert record["cnt"] == 1, f"expected 1 HEARD_ACCOUNT, got {record['cnt']}"
        assert record["latest"] == "Second telling", f"edge not updated: {record['latest']!r}"
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()


@pytest.mark.asyncio
async def test_first_time_listener_gets_knows_about_and_heard_account() -> None:
    """A listener who never heard the event gets both KNOWS_ABOUT and HEARD_ACCOUNT."""
    graph_db = _make_graph_db()
    ids = _ids()
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_WITNESS, **ids)

        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": None,
                "distortion_level": 0,
                "distorted_summary": None,
                "tick_id": 2,
                "source_character_id": ids["teller_a"],
            }])

        async with graph_db.get_session() as session:
            result_ka = await session.run(
                "MATCH (l:Character {id: $lid})-[k:KNOWS_ABOUT]->(e:Event {id: $eid}) RETURN count(k) AS cnt",
                lid=ids["listener"], eid=ids["event_id"],
            )
            ka_count = (await result_ka.single())["cnt"]

            result_ha = await session.run(
                "MATCH (l:Character {id: $lid})-[h:HEARD_ACCOUNT]->(e:Event {id: $eid}) RETURN count(h) AS cnt",
                lid=ids["listener"], eid=ids["event_id"],
            )
            ha_count = (await result_ha.single())["cnt"]

        assert ka_count == 1, f"expected 1 KNOWS_ABOUT, got {ka_count}"
        assert ha_count == 1, f"expected 1 HEARD_ACCOUNT, got {ha_count}"
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()
