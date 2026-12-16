"""Run on the primary as an operator. All mutation is confined to a private temporary restored file."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

release = Path("/opt/investment/current").resolve()
sys.path.insert(0, str(release))
import manage
import storage as st

original = Path("/var/backups/investment/latest.sqlite")
previous = Path("/opt/investment/previous").resolve()
with tempfile.TemporaryDirectory(prefix="inv-v2-restore-", dir="/var/lib/investment") as directory:
    dbfile = Path(directory) / "restored.sqlite"
    manage.restore(original, dbfile)
    counts = manage.verify(dbfile)
    assert counts == manage.verify(original)
    env = {**os.environ, "INV_DB": str(dbfile), "PYTHONDONTWRITEBYTECODE": "1"}
    os.environ["INV_DB"] = str(dbfile)

    def command(path, *args):
        subprocess.run(
            [sys.executable, str(path / "manage.py"), *args], env=env, check=True, stdout=subprocess.DEVNULL
        )

    def fingerprint():
        with st.session() as db:
            return [
                st.meta(db, "strategy_cash"),
                st.meta(db, "strategy_latest"),
                db.execute("SELECT count(*) FROM strategy_decisions").fetchone()[0],
                db.execute("SELECT count(*) FROM adaptive_forecasts").fetchone()[0],
                db.execute("SELECT count(*) FROM strategy_orders").fetchone()[0],
            ]

    original_signature = fingerprint()
    command(release, "init")
    assert fingerprint() == original_signature
    command(release, "hold-legacy-approvals")
    command(previous, "init")
    try:
        with st.session(True) as db:
            db.execute(
                "INSERT INTO strategy_reviews VALUES(?,'approved','2026-12-02T00:00:00Z','isolated-drill','rollback guard check')",
                (st.meta(db, "strategy_latest"),),
            )
        raise AssertionError("old release accepted a paper approval")
    except sqlite3.IntegrityError as exc:
        assert "held during release rollback" in str(exc)
    command(release, "init")
    again = fingerprint()
    command(release, "init")
    assert again == fingerprint()
    assert original_signature[0] == again[0] and original_signature[3:] == again[3:]
    with st.session() as db:
        assert not db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name='rollback_release_paper_hold'"
        ).fetchone()
    print(
        json.dumps(
            dict(
                release=release.name,
                rollback_release=previous.name,
                restore_equal=True,
                old_approval_blocked=True,
                restart_idempotent=True,
                cash=again[0],
                forecast_snapshots=again[3],
                orders=again[4],
                counts=counts,
            )
        )
    )
