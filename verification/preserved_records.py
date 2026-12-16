"""Capture only content fingerprints of investment evidence, for a before/after deployment check."""

import hashlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

TABLES = (
    "datasets",
    "notes",
    "hypotheses",
    "snapshots",
    "reviews",
    "trades",
    "changes",
    "strategy_editions",
    "strategy_decisions",
    "strategy_reviews",
    "strategy_orders",
    "strategy_marks",
    "strategy_forecasts",
    "strategy_outcomes",
    "adaptive_forecasts",
    "adaptive_publications",
    "adaptive_outcomes",
    "adaptive_events",
    "adaptive_models",
    "operating_hypotheses",
    "operating_checks",
    "v2_forward_marks",
)


def blob(value):
    if isinstance(value, bytes):
        return {"blob_sha256": hashlib.sha256(value).hexdigest()}
    raise TypeError(type(value))


def manifest(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        groups = {}
        for table in TABLES:
            records = Counter()
            for row in db.execute("SELECT * FROM " + table):
                digest = hashlib.sha256(
                    json.dumps(
                        row, default=blob, ensure_ascii=False, separators=(",", ":")
                    ).encode()
                ).hexdigest()
                records[digest] += 1
            groups[table] = dict(records)
        return groups
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(manifest(Path(sys.argv[1])), sort_keys=True))
