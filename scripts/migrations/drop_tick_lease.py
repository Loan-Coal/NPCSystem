"""
drop_tick_lease.py - Remove TickLease constraint and nodes from Neo4j.

Drops the tick_lease_key uniqueness constraint and deletes all :TickLease nodes
in batches of 1000. IdempotencyService covers tick dedup after T41.3 (DEC-362).

Safe to run multiple times (DROP CONSTRAINT IF EXISTS is idempotent; DELETE stops
when no nodes remain).

Usage:
    python scripts/migrations/drop_tick_lease.py
    python scripts/migrations/drop_tick_lease.py --dry-run

Options:
    --dry-run   Print planned changes without writing to the graph.

Exit codes:
    0  Migration complete (or dry-run complete).
    1  Connection or migration error.

Dependencies injected: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD env vars.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

_SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = _SCRIPTS_ROOT.parent
_SRC_ROOT = _REPO_ROOT / "src"
for _p in [str(_SCRIPTS_ROOT), str(_SRC_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

_CYPHER_DROP_CONSTRAINT = "DROP CONSTRAINT tick_lease_key IF EXISTS"
_CYPHER_COUNT_NODES = "MATCH (l:TickLease) RETURN count(l) AS n"
_CYPHER_DELETE_BATCH = "MATCH (l:TickLease) WITH l LIMIT 1000 DELETE l RETURN count(l) AS deleted"

MIGRATION_ID = "drop_tick_lease"
MIGRATES = []
REVERSIBLE = "none"
IRREVERSIBLE_REASON = (
    "up() deletes every :TickLease node, and nothing else stores their claim history. "
    "No code reads them after T41.3, so down() restores nothing and raises."
)


class IrreversibleMigrationError(RuntimeError):
    """Raised by down(): the deleted :TickLease nodes cannot be restored."""


async def run_migration(dry_run: bool = False) -> None:
    """Drop the TickLease constraint and delete all TickLease nodes.

    Args:
        dry_run: When True, print planned changes without writing to the graph.
    """
    try:
        from migrations._support import resolve_credentials, record_run
        from neo4j import AsyncGraphDatabase
    except ImportError as exc:
        print(f"ERROR: Missing dependency — {exc}")
        sys.exit(1)

    try:
        uri, user, password = resolve_credentials()
    except Exception as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)

    mode = "DRY-RUN" if dry_run else "LIVE"
    print(f"[{mode}] Connecting to Neo4j at {uri} ...")
    driver = AsyncGraphDatabase.driver(uri, auth=(user, password))

    try:
        async with driver.session() as session:
            await _apply(session, dry_run=dry_run, mode=mode)
        if not dry_run:
            async with driver.session() as session:
                await record_run(
                    session,
                    migration_id=MIGRATION_ID,
                    direction="up",
                    reversible=REVERSIBLE,
                    notes="constraint dropped; TickLease nodes deleted; IdempotencyService covers dedup",
                )
        print(f"[{mode}] drop_tick_lease migration completed.")
    except Exception as exc:
        print(f"ERROR: Migration failed — {exc}")
        sys.exit(1)
    finally:
        await driver.close()


async def _apply(session, *, dry_run: bool, mode: str) -> None:
    """Drop the constraint and delete nodes in batches.

    Args:
        session: Active Neo4j async session.
        dry_run: When True, only print; do not execute.
        mode: Label string for log lines ("DRY-RUN" or "LIVE").
    """
    print(f"  [{mode}] DROP CONSTRAINT tick_lease_key IF EXISTS")
    if not dry_run:
        await session.run(_CYPHER_DROP_CONSTRAINT)

    result = await session.run(_CYPHER_COUNT_NODES)
    row = await result.single()
    total = int(row["n"]) if row else 0
    print(f"  [{mode}] Found {total} :TickLease node(s) to delete")

    if dry_run:
        return

    deleted = 0
    while True:
        result = await session.run(_CYPHER_DELETE_BATCH)
        row = await result.single()
        batch = int(row["deleted"]) if row else 0
        deleted += batch
        if batch == 0:
            break
        print(f"  [LIVE] deleted {deleted}/{total} :TickLease nodes ...")

    print(f"  [LIVE] deleted {deleted} :TickLease node(s) total")


async def down(session, *, dry_run: bool = False) -> None:
    """Refuse to run: this migration cannot be undone.

    Args:
        session: Unused; kept for the migration contract's signature.
        dry_run: Unused; kept for the migration contract's signature.

    Raises:
        IrreversibleMigrationError: Always.
    """
    raise IrreversibleMigrationError(IRREVERSIBLE_REASON)


if __name__ == "__main__":
    _dry_run = "--dry-run" in sys.argv
    asyncio.run(run_migration(_dry_run))
