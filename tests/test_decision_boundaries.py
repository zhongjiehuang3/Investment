"""Three controlled paper-policy regressions. No external services or production database are used."""

import datetime as dt
import math
import sqlite3
import unittest

from test_decision_chain import NOW, fact, synthetic_asset, train

import adaptive_learning as adaptive
import storage
import strategy
import strategy_book as book
import strategy_engine as engine
import strategy_learning as legacy
import strategy_v2 as policy
from market import NY


def completed_session(when):
    day = when.astimezone(NY).date()
    while day.weekday() >= 5 or engine.session_at(day.isoformat(), 16, 20) > when:
        day -= dt.timedelta(days=1)
    return day.isoformat()


def next_weekday(day, step):
    while day.weekday() >= 5:
        day += dt.timedelta(days=step)
    return day


class DecisionBoundaries(unittest.TestCase):
    def exercise_execution(self, after_expiry):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(storage.SCHEMA)
        for sql in strategy.SCHEMA:
            db.execute(sql)
        db.execute("""CREATE TABLE strategy_execution_opens(symbol TEXT,day TEXT,price REAL,
                   observed_at TEXT,PRIMARY KEY(symbol,day))""")
        strategy.method_lab.initialize(db)
        strategy.world_signals.initialize(db)
        legacy.initialize(db)
        adaptive.initialize(db)
        book.initialize_forward(db)
        trained = train(db)
        active = trained["model_version"]
        self.assertIsNotNone(active)
        activated = next(e["at"] for e in trained["audit"] if e["kind"] == "active")
        expires = engine.date_utc(activated) + dt.timedelta(days=adaptive.STALE_DAYS)
        # The delayed updater can see a newer state at the time it reconciles the earlier opening.
        expiration_day = expires.astimezone(NY).date()
        if after_expiry:
            day = next_weekday(expiration_day + dt.timedelta(days=1), 1).isoformat()
            approved = expires - dt.timedelta(minutes=10)
        else:
            day = next_weekday(expiration_day, -1).isoformat()
            approved = engine.session_at(day, 9, 30) - dt.timedelta(minutes=10)
        opening = engine.session_at(day, 9, 30)
        inspected = max(expires + dt.timedelta(hours=1), engine.session_at(day, 17, 0))
        reference = completed_session(approved)
        symbol = "SIM"
        self.assertEqual(adaptive.context(db, approved)["model_version"], active)
        self.assertEqual(
            adaptive.context(db, opening)["model_version"],
            None if after_expiry else active,
        )
        for key, value in {
            "strategy_cash": 100_000,
            "strategy_started": engine.iso(approved - dt.timedelta(hours=3)),
            "strategy_last_close": reference,
            "strategy_latest": "approved-input",
        }.items():
            storage.put(db, key, value)
        both = engine.iso(inspected + dt.timedelta(days=10))
        payload = {
            "id": "approved-input",
            "as_of": reference,
            "action": "buy",
            "policy": policy.POLICY,
            "policy_version": policy.POLICY["version"],
            "model_version": active,
            "calibration_version": adaptive.context(db, approved)["version"],
            "expires_at": engine.iso(approved + dt.timedelta(days=1)),
            "positions": [{"symbol": symbol, "quantity": 5}],
            "risk": {"covariance": {"SIM|SIM": 0.02}},
            "candidates": [
                {
                    "symbol": symbol,
                    "sector": "SIC 35",
                    "liquidity": 10_000_000,
                    "chain": {"state": "neutral", "proof": {"valid_until": both}},
                }
            ],
        }
        db.execute(
            "INSERT INTO strategy_editions VALUES(?,?,?)",
            ("E", engine.iso(approved), b""),
        )
        db.execute(
            "INSERT INTO strategy_decisions VALUES(?,?,?,?,?,?,?)",
            (
                payload["id"],
                "E",
                engine.iso(approved),
                reference,
                "key",
                book.signature(db),
                storage.dump(payload),
            ),
        )
        db.execute(
            "INSERT INTO strategy_bars VALUES(?,?,?,?,?,?)",
            ("SPY", reference, 100, 100, 100_000, 1),
        )
        proposal = strategy.review(
            db, payload["id"], "approve", {}, "boundary-test", approved
        )
        self.assertEqual(proposal["status"], "approved")
        self.assertIsNone(db.execute("SELECT price FROM strategy_orders").fetchone()[0])
        quote = {"bars": [[day, 100, 100, 100_000, 1]], "opens": [[day, 100]]}
        bundle = {
            "assets": {symbol: quote},
            "benchmark": quote,
            "collected_at": engine.iso(inspected),
        }
        strategy.mark_observations(db, bundle, inspected)
        order = db.execute("SELECT status,price FROM strategy_orders").fetchone()
        return dict(order), book.holdings(db), storage.meta(db, "strategy_cash")

    def test_execution_checks_model_at_open_not_approval_or_late_reconciliation(self):
        cancelled, holdings, cash = self.exercise_execution(after_expiry=True)
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertIsNone(cancelled["price"])
        self.assertEqual(holdings, {})
        self.assertEqual(cash, 100_000)
        filled, holdings, cash = self.exercise_execution(after_expiry=False)
        self.assertEqual(filled["status"], "filled")
        self.assertAlmostEqual(filled["price"], 100.05)
        self.assertEqual(holdings, {"SIM": 5})
        self.assertLess(cash, 100_000)

    def test_invalidated_holding_exits_while_other_shares_freeze_and_cash_cannot_fund_new_buys(
        self,
    ):
        candidates = [
            {
                "symbol": s,
                "status": status,
                "sector": sector,
                "price": 100,
                "liquidity": 10_000_000,
                "expected_return": expected,
            }
            for s, status, sector, expected in (
                ("BROKEN", "risk_exit", "SIC 35", None),
                ("OTHER", "abstain", "SIC 49", None),
                ("NEW", "eligible", "SIC 28", 0.25),
            )
        ]
        history = {
            c["symbol"]: {str(i): 0.002 * math.sin(i) for i in range(180)}
            for c in candidates
        }
        ledger = {
            "equity": 100_000,
            "cash": 80_000,
            "orders": [],
            "positions": [
                {"symbol": "BROKEN", "quantity": 100},
                {"symbol": "OTHER", "quantity": 100},
            ],
        }
        allocation, why = policy.allocate(candidates, history, ledger)
        self.assertIsNotNone(allocation, why)
        targets, _ = allocation
        self.assertEqual(targets["BROKEN"], 0)
        self.assertEqual(targets["OTHER"], 100)
        self.assertEqual(targets.get("NEW", 0), 0)

    def test_missing_reported_shares_block_valuation_but_leave_verified_liquid_exit_available(
        self,
    ):
        bundle = synthetic_asset()
        company = bundle["assets"]["FIX"]
        bundle["events"] = [fact(revenue=70, income=5)]
        company["years"][-1]["shares"] = None
        _, rows, history, _ = policy.research(bundle, NOW, {})
        c = rows[0]
        self.assertEqual(
            (c["chain"]["state"], c["chain"]["severity"]), ("applied", "invalidation")
        )
        self.assertIsNone(c.get("raw_return"))
        self.assertIsNone(c["probability_forecast"]["probability"])
        self.assertGreater(c["liquidity"], 2_000_000)
        self.assertEqual(c["status"], "risk_exit")
        ledger = {
            "equity": 100_000,
            "cash": 90_000,
            "orders": [],
            "positions": [{"symbol": "FIX", "quantity": 100}],
        }
        allocation, why = policy.allocate(rows, history, ledger)
        self.assertIsNotNone(allocation, why)
        self.assertEqual(allocation[0]["FIX"], 0)
        company["stale"] = True
        _, stale, _, _ = policy.research(bundle, NOW, {})
        self.assertNotEqual(stale[0]["status"], "risk_exit")


if __name__ == "__main__":
    unittest.main()
