"""Independently restore the replica on the backup host, using only the standard library."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile


def inspect(db):
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    tables = (
        "strategy_decisions",
        "strategy_orders",
        "adaptive_forecasts",
        "snapshots",
        "method_cases",
        "method_views",
        "world_hypotheses",
        "world_checks",
    )
    return {
        "schema": db.execute("PRAGMA user_version").fetchone()[0],
        "policy": json.loads(
            db.execute(
                "SELECT value FROM meta WHERE key='deployed_paper_policy'"
            ).fetchone()[0]
        ),
        "cash": json.loads(
            db.execute("SELECT value FROM meta WHERE key='strategy_cash'").fetchone()[0]
        ),
        "counts": {
            t: db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in tables
        },
    }


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve(strict=True)
    with source.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    with tempfile.TemporaryDirectory(
        prefix=".investment-restore-", dir=source.parent
    ) as scratch:
        target = Path(scratch) / "restored.sqlite"
        with closing(
            sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        ) as original:
            expected = inspect(original)
            with closing(sqlite3.connect(target)) as restored:
                original.backup(restored)
        with closing(
            sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)
        ) as restored:
            result = inspect(restored)
        assert expected == result
    print(
        json.dumps(
            {"source_sha256": digest.hexdigest(), "restore_equal": True, **result},
            indent=2,
        )
    )
