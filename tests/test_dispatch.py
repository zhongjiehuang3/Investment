import datetime as dt
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import dispatch_load as balance
import mysql_store
import storage as st
import strategy
import worker


def sample(score, age=0):
    return dict(time=time.time() - age, score=score, model=False)


class Dispatch(unittest.TestCase):
    def test_empty_batch_never_opens_a_cursor(self):
        db = mysql_store.Database.__new__(mysql_store.Database)
        db.conn, db.total_changes = Mock(), 4
        for rows in ([], iter(()), (item for item in [])):
            result = db.executemany("INSERT INTO t VALUES(?)", rows)
            self.assertEqual(result.rowcount, 0)
            self.assertIsNone(result.lastrowid)
            self.assertEqual(result.fetchall(), [])
            self.assertEqual(db.total_changes, 4)
        db.conn.cursor.assert_not_called()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "INV_DB": str(Path(tmp.name) / "isolated.sqlite"),
                "INV_DYNAMIC_TASKS": "1",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        for key in ("INV_MYSQL_CONFIG", "INV_NODE_ID", "INV_MODEL_KEY"):
            os.environ.pop(key, None)
        st.initialize()

    def loads(self, one, two):
        with st.session(True) as db:
            st.put(db, "dispatch:node:1", sample(one))
            st.put(db, "dispatch:node:2", sample(two))

    def test_load_and_expiry(self):
        now = time.time()
        metrics = dict(
            serverId=1,
            sampledAt=dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(),
            cpu=dict(cores=2, load1=0.1, usedPercent=10),
            memory=dict(usedPercent=50, availableBytes=700 * 1048576),
        )
        self.assertLess(balance.load_score(metrics, 1, now), 35)
        metrics["memory"]["availableBytes"] = 120 * 1048576
        self.assertEqual(balance.load_score(metrics, 1, now), 100)
        with self.assertRaises(ValueError):
            balance.load_score(metrics, 1, now + 30)
        job = dict(kind="discovery", dkey="discovery:a", id="1")
        self.assertEqual(balance.placement(job, {1: sample(10, 40), 2: sample(60)}, set(), now), 2)
        self.assertEqual(balance.placement(job, {1: sample(10), 2: sample(60)}, {1}, now), 2)
        self.assertIsNone(balance.placement(job, {1: sample(100), 2: sample(100)}, set(), now))
        self.assertEqual(
            balance.placement(dict(job, kind="market"), {1: sample(0), 2: sample(60)}, set(), now),
            2,
        )

    def test_load_reversal_does_not_steal_live_lease(self):
        self.loads(5, 70)
        with st.session(True) as db:
            job_id = st.enqueue(db, "test item", auto=True)
        self.assertIsNone(worker.claim())
        with patch.object(st, "node_id", return_value=1):
            original_claim = worker.claim()
        self.assertEqual(original_claim["id"], job_id)
        self.loads(72, 4)
        self.assertIsNone(worker.claim())
        with st.session(True) as db:
            db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (job_id,))
        replacement = worker.claim()
        self.assertEqual(replacement["attempts"], 2)
        with self.assertRaises(worker.LostLease):
            worker.progress(original_claim, 1, "stale")
        with st.session() as db:
            self.assertEqual(st.meta(db, job_id), 2)

    def test_two_workers_one_collection_one_finalisation(self):
        self.loads(8, 66)
        with st.session(True) as db:
            job_id = strategy.enqueue(db, auto=True)
        with (
            patch.object(
                worker.decision_sources, "refresh", return_value={"warnings": []}
            ) as fetch,
            patch.object(strategy, "store", return_value="one-result") as save,
        ):
            with patch.object(st, "node_id", return_value=1):
                collector = worker.claim()
                worker.run(collector)
                save.assert_not_called()
                self.assertIsNone(worker.claim())
            finalizer = worker.claim()
            self.assertEqual(finalizer["id"], job_id)
            self.assertEqual(finalizer["attempts"], 1)
            worker.run(finalizer)
            fetch.assert_called_once()
            save.assert_called_once()
            with self.assertRaises(worker.LostLease):
                worker.progress(collector, 2, "stale")
            self.assertIsNone(worker.claim())
        with st.session() as db:
            self.assertIsNone(st.meta(db, balance.HANDOFF))
            self.assertEqual(
                db.execute("SELECT status FROM strategy_jobs WHERE id=?", (job_id,)).fetchone()[0],
                "done",
            )

    def test_japan_collection_only_london_finalises(self):
        self.loads(68, 66)
        with st.session(True) as db:
            st.put(db, "dispatch:node:4", sample(4))
        with st.session(True) as db:
            job_id = strategy.enqueue(db, auto=True)
        with (
            patch.object(
                worker.decision_sources, "refresh", return_value={"warnings": []}
            ) as fetch,
            patch.object(strategy, "store", return_value="one-result") as save,
        ):
            with patch.object(st, "node_id", return_value=4):
                collector = worker.claim()
                worker.run(collector)
                save.assert_not_called()
                self.assertIsNone(worker.claim())
            finalizer = worker.claim()
            self.assertEqual(finalizer["id"], job_id)
            self.assertEqual(finalizer["attempts"], 1)
            worker.run(finalizer)
            fetch.assert_called_once()
            save.assert_called_once()
            with self.assertRaises(worker.LostLease):
                worker.progress(collector, 2, "stale")
            self.assertIsNone(worker.claim())
        with st.session() as db:
            self.assertIsNone(st.meta(db, balance.HANDOFF))
            self.assertEqual(
                db.execute("SELECT status FROM strategy_jobs WHERE id=?", (job_id,)).fetchone()[0],
                "done",
            )

    def test_japan_and_london_restarts_cannot_steal_each_others_leases(self):
        self.loads(72, 55)
        with st.session(True) as db:
            st.put(db, "dispatch:node:4", sample(3))
            job_id = st.enqueue(db, "isolation", auto=True)
        with patch.object(st, "node_id", return_value=4):
            self.assertEqual(worker.claim()["id"], job_id)
        worker.recover_owned_jobs()
        with st.session() as db:
            self.assertEqual(st.meta(db, job_id), 4)
            self.assertGreater(
                db.execute("SELECT lease_until FROM jobs WHERE id=?", (job_id,)).fetchone()[0], 0
            )
        with patch.object(st, "node_id", return_value=4):
            worker.recover_owned_jobs()
        with st.session() as db:
            self.assertEqual(
                db.execute("SELECT lease_until FROM jobs WHERE id=?", (job_id,)).fetchone()[0], 0
            )

    def test_japan_never_claims_market_or_prepared_work(self):
        job = dict(kind="discovery", dkey="a", id="x")
        nodes = {1: sample(80), 2: sample(70), 4: sample(1)}
        now = time.time()
        self.assertEqual(balance.placement(job, nodes, set(), now), 4)
        self.assertEqual(balance.placement(dict(job, kind="market"), nodes, set(), now), 2)
        self.assertEqual(balance.placement(job, nodes, set(), now, "x"), 2)
        self.assertEqual(balance.placement(job, nodes, {4}, now), 2)
        nodes[4]["time"] -= 100
        self.assertEqual(balance.placement(job, nodes, set(), now), 2)

    def test_web_reuses_committed_connections_only(self):
        def build(*args):
            db = Mock()
            db.conn.open = True
            return db

        with (
            patch.object(mysql_store, "REUSE_WEB_CONNECTION", True),
            patch.object(mysql_store, "Database", side_effect=build),
            patch.object(mysql_store._idle, "slot", None, create=True),
        ):
            with mysql_store.session("config") as first:
                pass
            first.conn.commit.assert_called_once()
            with self.assertRaises(ValueError):
                with mysql_store.session("config") as second:
                    self.assertIs(second, first)
                    raise ValueError("abort request")
            first.conn.rollback.assert_called_once()
            first.conn.close.assert_called_once()
            with mysql_store.session("config") as third:
                self.assertIsNot(third, first)
            third.conn.ping.side_effect = OSError("idle socket closed")
            with mysql_store.session("config") as fourth:
                self.assertIsNot(third, fourth)

    def test_persistent_bridge_request_isolation(self):
        def frame(path):
            fields = ["GET", path, "", "127.0.0.1", "localhost", "", "", "", "", "", ""]
            return b"".join(struct.pack(">I", len(x.encode())) + x.encode() for x in fields)

        p = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(st.ROOT / "ops/tomcat/bridge.py"),
                str(st.ROOT),
            ],
            input=frame("/") + frame("/api/state") + frame("/healthz"),
            capture_output=True,
            timeout=10,
            check=True,
        )
        src = io.BytesIO(p.stdout)

        def number():
            return struct.unpack(">I", src.read(4))[0]

        def read():
            return src.read(number())

        for expected in (200, 401, 200):
            self.assertEqual(number(), expected)
            headers = dict((read(), read()) for i in range(number()))
            self.assertEqual(headers[b"Cache-Control"], b"private, no-store")
            data = read()
        self.assertTrue(json.loads(data)["ok"])
        self.assertEqual(src.read(), b"")
