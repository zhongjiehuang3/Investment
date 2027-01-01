import concurrent.futures
import datetime as dt
import math
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import decision_sources
import finance
import storage as st
import strategy
import strategy_book as ledger
import strategy_engine as eng
import worker

AT = dt.datetime(2026, 12, 2, 14, 0, tzinfo=dt.timezone.utc)
AFTER = AT.replace(hour=22)
DAY = "2026-12-02"
REF = "2026-12-01"


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"INV_DB": str(Path(self.temp.name) / "test.sqlite")})
        self.env.start()
        from tests.test_decision_chain import train

        with st.session(True) as db:
            strategy.adaptive.initialize(db)
            train(db)
        with patch("strategy.now", return_value=AT):
            st.initialize()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.env.stop)

    def fake_research(self, annual=0.35):
        rows = []
        series = {}
        for s in ["TEST", "ANOTHER"]:
            rows.append(
                dict(
                    symbol=s,
                    name=s,
                    sector="same",
                    price=100.0,
                    liquidity=10_000_000.0,
                    status="eligible" if annual > 0.06 else "below_hurdle",
                    models=[{"name": "test", "price": 130}],
                    expected_return=annual,
                    raw_return=annual,
                    alt_return=annual,
                    beta=0.8,
                    reason="测试输入",
                    weight=0,
                )
            )
            series[s] = {str(i): 0.003 * math.sin(i) for i in range(200)}
        return REF, rows, series, {}

    def proposal(self, db, annual=0.35):
        data = strategy.unpack(db)
        data["collected_at"] = eng.iso(AT - dt.timedelta(seconds=round(annual * 100)))
        result = self.fake_research(annual)
        for c in result[1]:
            c["chain"] = {"state": "neutral", "proof": {"valid_until": "2027-01-01T00:00:00Z"}}
        # This suite isolates the post-policy accounting and approval boundary.
        # The v2 evidence/learning integration has separate unmocked experiments.
        with patch("strategy_v2.research", return_value=result):
            return strategy.store(db, data, AT)

    def quotes(self, db, day=DAY, prices=(99.0, 99.0), split=1):
        for symbol, x in zip(("ANOTHER", "TEST", "SPY"), (*prices, 600)):
            db.execute(
                "INSERT OR REPLACE INTO strategy_bars VALUES(?,?,?,?,?,?)",
                (symbol, day, x, x, 100_000_000.0, split if symbol == "TEST" else 1),
            )
            db.execute(
                "INSERT OR IGNORE INTO strategy_execution_opens VALUES(?,?,?,?)",
                (symbol, day, x, eng.iso(AFTER)),
            )

    def test_real_source_point_in_time_and_financial_exclusions(self):
        bundle = decision_sources.load_seed()
        day, rows, _, _ = eng.research(bundle, AT)
        self.assertEqual(day, REF)
        apple = next(r for r in rows if r["symbol"] == "AAPL")
        self.assertEqual(apple["status"], "below_hurdle")
        self.assertEqual(apple["price"], 351.19)
        self.assertEqual(apple["dates"]["published_at"], "2026-11-03T13:05:15Z")
        self.assertEqual(len(apple["models"]), 2)
        asset = bundle["assets"]["AAPL"]
        asset["years"][-1]["available_at"] = "2026-12-01T15:01:00Z"
        asset["sic"] = "6020"
        apple = next(r for r in eng.research(bundle, AT)[1] if r["symbol"] == "AAPL")
        self.assertNotEqual(apple["dates"]["period_end"], "2026-09-26")
        self.assertIsNone(apple["expected_return"])
        self.assertIn("金融", apple["reason"])
        bundle["benchmark"]["stale"] = True
        with st.session(True) as db:
            p = strategy.view(db, strategy.store(db, bundle, AT), AT)
            self.assertEqual(p["action"], "defer")
            self.assertFalse(p["can_approve"])

    def test_concurrent_approval_is_one_atomic_order_group(self):
        with st.session(True) as db:
            ident = self.proposal(db)
            proposal = strategy.view(db, ident, AT)
            self.assertEqual(proposal["action"], "buy")
            self.assertLessEqual(
                sum(position["target_weight"] for position in proposal["positions"]), 0.35
            )
            self.assertEqual(ledger.holdings(db), {})
            self.assertEqual(db.execute("SELECT COUNT(*) FROM strategy_orders").fetchone()[0], 0)

        def approve(_):
            with st.session(True) as db:
                return strategy.review(db, ident, "approve", {}, "example", AT)["status"]

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(approve, [1, 2])), ["approved", "approved"])
        with st.session(True) as db:
            orders = db.execute("SELECT * FROM strategy_orders").fetchall()
            self.assertEqual(len(orders), 2)
            self.assertTrue(all(o["status"] == "pending" for o in orders))
            with self.assertRaises(strategy.Conflict):
                strategy.review(db, ident, "reject", {"reason": "改变主意"}, "example", AT)
            self.quotes(db)
            ledger.settle(db, AT)
            self.assertEqual(ledger.holdings(db), {})
            ledger.settle(db, AFTER)
            # Repeating settlement at the same instant must leave a single set of fills.
            ledger.settle(db, AFTER)
            fills = [dict(r) for r in db.execute("SELECT * FROM strategy_orders")]
            self.assertTrue(
                all(fill["status"] == "filled" and fill["execution_day"] == DAY for fill in fills)
            )
            for fill in fills:
                self.assertAlmostEqual(fill["price"], 99 * 1.0005)
                self.assertAlmostEqual(
                    fill["fee"], 0.50 + fill["quantity"] * fill["price"] * 0.0001
                )
            self.assertAlmostEqual(
                st.meta(db, "strategy_cash"),
                100000 - sum(fill["price"] * fill["quantity"] + fill["fee"] for fill in fills),
            )
            self.assertEqual(db.execute("SELECT count(*) FROM strategy_marks").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM trades").fetchone()[0], 0)
            account = ledger.ledger(db, DAY)
            self.assertGreater(account["cash"], 0)
            self.assertLess(account["equity"], 100000)
            self.assertEqual(strategy.view(db, ident, AFTER)["positions"], proposal["positions"])

    def test_no_same_session_and_no_partial_or_unfunded_execution(self):
        with st.session(True) as db:
            ident = self.proposal(db)
            strategy.review(db, ident, "approve", {}, "example", AT.replace(hour=15))
            self.quotes(db)
            ledger.settle(db, AFTER)
            self.assertEqual(
                {r[0] for r in db.execute("SELECT status FROM strategy_orders")}, {"pending"}
            )
            self.quotes(db, "2026-12-03", (9999, 99))
            ledger.settle(db, AFTER + dt.timedelta(days=1))
            self.assertEqual(
                {r[0] for r in db.execute("SELECT status FROM strategy_orders")}, {"cancelled"}
            )
            self.assertEqual(ledger.holdings(db), {})
            self.assertEqual(st.meta(db, "strategy_cash"), 100000)

    def test_stale_rejected_and_frozen_proposals(self):
        with st.session(True) as db:
            original_id = st.meta(db, "strategy_latest")
            self.assertEqual(strategy.generate(db, AT), original_id)
            self.assertEqual(
                strategy.view(db, original_id, AT + dt.timedelta(hours=24))["status"], "expired"
            )
            with self.assertRaises(strategy.Conflict):
                strategy.review(
                    db, original_id, "approve", {}, "example", AT + dt.timedelta(hours=24)
                )
            replacement_id = self.proposal(db)
            self.assertEqual(strategy.view(db, original_id, AT)["status"], "superseded")
            self.assertEqual(
                strategy.review(
                    db, replacement_id, "reject", {"reason": "需要新资料"}, "example", AT
                )["status"],
                "rejected",
            )
            with self.assertRaises(strategy.Conflict):
                strategy.review(db, replacement_id, "approve", {}, "example", AT)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE strategy_decisions SET payload=?", (st.dump({}),))
            self.assertEqual(ledger.holdings(db), {})

    def test_review_grid_hold_reduce_exit_and_sector_risk(self):
        _, candidates, series, _ = self.fake_research()
        target, _ = eng.allocation(
            candidates, series, dict(cash=100000, equity=100000, orders=[], positions=[])
        )
        target_shares = target[0]
        cost_usd = sum(target_shares.values()) * 100.0
        current = dict(
            cash=100000 - cost_usd,
            equity=100000,
            orders=[],
            positions=[dict(symbol=k, quantity=v) for k, v in target_shares.items()],
        )
        held, _ = eng.allocation(candidates, series, current)
        self.assertEqual(held[0], target_shares)
        for c in candidates:
            c.update(status="below_hurdle", expected_return=-0.03)
        exited, _ = eng.allocation(candidates, series, current)
        for name, q in target_shares.items():
            self.assertEqual(eng.classify(q, exited[0][name]), "exit")
        for c in candidates:
            c.update(status="eligible", expected_return=0.07)
        series = {s: {i: x * 20.0 for i, x in rs.items()} for s, rs in series.items()}
        lower, _ = eng.allocation(candidates, series, current)
        self.assertLess(sum(lower[0].values()), sum(target_shares.values()))
        self.assertLessEqual(lower[1]["volatility"], 0.18)
        self.assertIn("reduce", [eng.classify(q, lower[0][s]) for s, q in target_shares.items()])

    def test_recovery_budget_and_rollback_isolate_queue(self):
        with st.session(True) as db:
            ident = strategy.enqueue(db, when=AT)
            self.assertEqual(strategy.enqueue(db, when=AT), ident)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
        claim = worker.claim()
        with st.session(True) as db:
            db.execute("UPDATE strategy_jobs SET lease_until=0")
        renewed = worker.claim()
        self.assertEqual(renewed["attempts"], 2)
        with st.session(True) as db:
            with self.assertRaises(worker.LostLease):
                worker.check(db, claim)
            worker.finish(db, renewed, "done", 5, "测试")
            for i in range(2):
                strategy.enqueue(db, when=AT)
                db.execute("UPDATE strategy_jobs SET status='cancelled' WHERE status='queued'")
            with self.assertRaises(finance.Invalid):
                strategy.enqueue(db, when=AT)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_split_settlement_retry_and_forward_benchmark(self):
        with st.session(True) as db:
            db.executemany(
                "INSERT INTO strategy_holdings VALUES(?,?)", [("ANOTHER", 2), ("TEST", 5)]
            )
            st.put(db, "strategy_cash", 99000)
            self.quotes(db)
            ledger.settle(db, AFTER)
            self.quotes(db, "2026-12-03", (99, 49.5), split=2)
            db.execute(
                "UPDATE strategy_bars SET split=2,price=300 WHERE symbol='SPY' AND day='2026-12-03'"
            )
            db.execute("DELETE FROM strategy_bars WHERE symbol='ANOTHER' AND day='2026-12-03'")
            ledger.settle(db, AFTER + dt.timedelta(days=1))
            self.assertEqual(ledger.holdings(db)["TEST"], 5)
            db.execute("INSERT INTO strategy_bars VALUES('ANOTHER','2026-12-03',99,99,10000000,1)")
            ledger.settle(db, AFTER + dt.timedelta(days=1))
            ledger.settle(db, AFTER + dt.timedelta(days=1))
            self.assertEqual(ledger.holdings(db)["TEST"], 10)
            perf = ledger.performance(db)
            self.assertEqual(perf["rows"][-1]["benchmark_return"], 0)
            self.assertIsNone(perf["annualized_excess"])


if __name__ == "__main__":
    unittest.main()
