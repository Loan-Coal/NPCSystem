"""
Layer: tests/integration
Purpose: Verifies HEARD_ACCOUNT edge semantics and KNOWS_ABOUT immutability on re-tell.
         Also verifies the read query surfaces two newest other_accounts with teller names
         and returns correct firsthand flag for witness vs listener (DEC-382).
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
from npc_engine.graph.graph_reader import get_events_for_npc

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


_SETUP_NAMED = """
CREATE (witness:Character {id: $witness, name: 'Witness', is_active: true}),
       (teller_a:Character {id: $teller_a, name: 'AliceTeller', is_active: true}),
       (teller_b:Character {id: $teller_b, name: 'BobTeller', is_active: true}),
       (teller_c:Character {id: $teller_c, name: 'CarolTeller', is_active: true}),
       (listener:Character {id: $listener, name: 'Listener', is_active: true}),
       (evt:Event {id: $event_id, summary: 'The truth happened.', severity: 50,
                   occurred_at: datetime('2026-01-01T12:00:00')}),
       (witness)-[:KNOWS_ABOUT {knowledge_state: 'knows', distortion_level: 0,
                                 learned_at_tick: 1}]->(evt)
"""


@pytest.mark.asyncio
async def test_read_query_returns_two_newest_other_accounts_from_three_tellers() -> None:
    """Three tellers produce three HEARD_ACCOUNT edges; the query returns only the two newest.

    Done-when proof: three tellers, two newest returned with teller names (DEC-382).
    """
    graph_db = _make_graph_db()
    ids = {k: f"{k}-rd-{uuid4().hex[:8]}" for k in
           ("witness", "teller_a", "teller_b", "teller_c", "listener", "event_id")}
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_NAMED, **ids)
        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [
                {
                    "receiver_id": ids["listener"],
                    "event_id": ids["event_id"],
                    "knowledge_state": "rumor",
                    "distortion_type": "exaggeration",
                    "distortion_level": 10,
                    "distorted_summary": "Version from A",
                    "tick_id": 1,
                    "source_character_id": ids["teller_a"],
                },
                {
                    "receiver_id": ids["listener"],
                    "event_id": ids["event_id"],
                    "knowledge_state": "rumor",
                    "distortion_type": "omission",
                    "distortion_level": 20,
                    "distorted_summary": "Version from B",
                    "tick_id": 2,
                    "source_character_id": ids["teller_b"],
                },
                {
                    "receiver_id": ids["listener"],
                    "event_id": ids["event_id"],
                    "knowledge_state": "rumor",
                    "distortion_type": "omission",
                    "distortion_level": 30,
                    "distorted_summary": "Version from C",
                    "tick_id": 3,
                    "source_character_id": ids["teller_c"],
                },
            ])
        async with graph_db.get_session() as session:
            rows = await get_events_for_npc(session, ids["listener"], limit=10)

        assert len(rows) == 1, f"expected 1 event row, got {len(rows)}"
        other = rows[0].get("other_accounts", [])
        assert len(other) == 2, f"expected 2 other_accounts (capped at 2), got {len(other)}: {other}"
        told_by_names = {entry["told_by"] for entry in other}
        # Newest two are teller_c (tick 3) and teller_b (tick 2); teller_a (tick 1) is dropped
        assert "CarolTeller" in told_by_names, f"newest teller Carol missing: {told_by_names}"
        assert "BobTeller" in told_by_names, f"second-newest teller Bob missing: {told_by_names}"
        assert "AliceTeller" not in told_by_names, f"oldest teller Alice should be dropped: {told_by_names}"
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()


@pytest.mark.asyncio
async def test_read_query_excludes_account_matching_own_summary() -> None:
    """HEARD_ACCOUNT whose account matches the NPC's own distorted_summary is excluded.

    Done-when proof: account equal to the NPC's own is left out (DEC-382).
    """
    graph_db = _make_graph_db()
    ids = {k: f"{k}-excl-{uuid4().hex[:8]}" for k in
           ("witness", "teller_a", "teller_b", "teller_c", "listener", "event_id")}
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_NAMED, **ids)
        # First propagation sets the listener's KNOWS_ABOUT with distorted_summary = "Own account"
        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 50,
                "distorted_summary": "Own account",
                "tick_id": 1,
                "source_character_id": ids["teller_a"],
            }])
        # Second teller tells the same thing; that HEARD_ACCOUNT should be excluded
        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 50,
                "distorted_summary": "Own account",
                "tick_id": 2,
                "source_character_id": ids["teller_b"],
            }])
        # Third teller tells something different; that one should appear
        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "omission",
                "distortion_level": 20,
                "distorted_summary": "Differing account",
                "tick_id": 3,
                "source_character_id": ids["teller_c"],
            }])
        async with graph_db.get_session() as session:
            rows = await get_events_for_npc(session, ids["listener"], limit=10)

        assert len(rows) == 1
        other = rows[0].get("other_accounts", [])
        accounts = [e["account"] for e in other]
        assert "Own account" not in accounts, f"own-account duplicate must be excluded: {accounts}"
        assert "Differing account" in accounts, f"differing account must appear: {accounts}"
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()


@pytest.mark.asyncio
async def test_read_query_firsthand_true_for_witness_false_for_listener() -> None:
    """firsthand=True for a direct witness; firsthand=False for a listener who learned via gossip.

    Done-when proof: firsthand flag distinguishes witness from listener (DEC-382).
    """
    graph_db = _make_graph_db()
    ids = {k: f"{k}-fh-{uuid4().hex[:8]}" for k in
           ("witness", "teller_a", "teller_b", "teller_c", "listener", "event_id")}
    try:
        await graph_db.connect()
        async with graph_db.get_session() as session:
            await session.run(_SETUP_NAMED, **ids)
        # Propagate so listener has a KNOWS_ABOUT with source_character_id set → not firsthand
        async with graph_db.get_session() as session:
            await write_batch_knowledge_propagation(session, [{
                "receiver_id": ids["listener"],
                "event_id": ids["event_id"],
                "knowledge_state": "rumor",
                "distortion_type": "exaggeration",
                "distortion_level": 40,
                "distorted_summary": "Heard version",
                "tick_id": 2,
                "source_character_id": ids["teller_a"],
            }])
        async with graph_db.get_session() as session:
            witness_rows = await get_events_for_npc(session, ids["witness"], limit=10)
            listener_rows = await get_events_for_npc(session, ids["listener"], limit=10)

        assert len(witness_rows) == 1, f"witness expected 1 row, got {len(witness_rows)}"
        assert len(listener_rows) == 1, f"listener expected 1 row, got {len(listener_rows)}"
        assert witness_rows[0].get("firsthand") is True, (
            f"witness should have firsthand=True, got {witness_rows[0].get('firsthand')!r}"
        )
        assert listener_rows[0].get("firsthand") is False, (
            f"listener should have firsthand=False, got {listener_rows[0].get('firsthand')!r}"
        )
    finally:
        async with graph_db.get_session() as session:
            await session.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=list(ids.values()))
        await graph_db.close()
