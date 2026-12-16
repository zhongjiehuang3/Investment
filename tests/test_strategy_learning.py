import datetime as dt
import sqlite3
import unittest
from unittest.mock import Mock

import mysql_store
import strategy_learning as learning
from market import NY, UTC


def trading_days(number):
    day = dt.date(2026, 1, 5)
    days = []
    while len(days) < number:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += dt.timedelta(days=1)
    return days


def at(day, hour, minute=0):
    return dt.datetime.combine(
        dt.date.fromisoformat(day), dt.time(hour, minute), NY
    ).astimezone(UTC)


def candidate(symbol="ONE", raw=0.04, beta=0.0, status="below_hurdle"):
    return {
        "symbol": symbol,
        "raw_return": raw,
        "expected_return": raw,
        "alt_return": raw + 0.01,
        "beta": beta,
        "status": status,
        "weight": 0,
        "name": "观察公司",
    }


class ForwardReview(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("""CREATE TABLE strategy_bars(symbol TEXT, day TEXT, price REAL, adjusted REAL,
                        volume INTEGER, split REAL, PRIMARY KEY(symbol,day))""")
        learning.initialize(self.db)

    def tearDown(self):
        self.db.close()

    def bars(self, day, symbol, adjusted, raw=None, split=1.0):
        raw = adjusted if raw is None else raw
        self.db.execute(
            "INSERT INTO strategy_bars VALUES(?,?,?,?,?,?)",
            (symbol, day, raw, adjusted, 200000, split),
        )

    def test_freezes_every_calculable_candidate_once_and_respects_outer_rollback(self):
        when = at("2026-01-05", 8)
        items = [
            candidate(),
            candidate("TWO", status="challenge"),
            candidate("THREE", status="eligible"),
            {"symbol": "MISSING", "raw_return": None},
        ]
        self.assertEqual(learning.freeze(self.db, "first", items, when), 3)
        self.assertEqual(
            learning.freeze(self.db, "first", [candidate("FOUR")], when), 3
        )
        self.assertEqual(learning.freeze(self.db, "empty", [], when), 0)
        self.assertEqual(learning.freeze(self.db, "empty", items, when), 0)
        self.assertEqual(learning.summary(self.db, when)["count"], 3)
        self.db.execute("BEGIN")
        learning.freeze(self.db, "rolled_back", items, when)
        self.db.rollback()
        self.assertEqual(learning.summary(self.db, when)["count"], 3)
        with self.assertRaises(ValueError):
            learning.freeze(self.db, "tz", items, when.replace(tzinfo=None))
        future = dict(candidate("TWO"), dates={"quote_date": "2026-01-05"})
        with self.assertRaises(ValueError):
            learning.freeze(self.db, "bad", [candidate(), future], when)
        self.assertEqual(learning.freeze(self.db, "bad", [], when), 0)
        self.assertEqual(
            learning.summary(self.db, when - dt.timedelta(seconds=1))["count"], 0
        )

    def test_strict_open_market_sessions_close_availability_and_split_consistency(self):
        days = trading_days(66)
        for i, day in enumerate(days):
            self.bars(day, "SPY", 100.0 + i)
            self.bars(
                day,
                "ONE",
                105 if i >= 63 else 100,
                raw=105 if i >= 63 else 200,
                split=2 if i == 32 else 1,
            )
        learning.freeze(self.db, "before", [candidate(beta=1)], at(days[0], 9, 29))
        learning.freeze(self.db, "at_open", [candidate(beta=1)], at(days[0], 9, 30))
        self.assertEqual(learning.observe(self.db, at(days[63], 16, 19)), 0)
        self.assertEqual(learning.observe(self.db, at(days[63], 16, 20)), 1)
        self.assertEqual(learning.observe(self.db, at(days[64], 16, 20)), 1)
        by = {
            r[0]: r[1:]
            for r in self.db.execute(
                "SELECT decision_id,entry_day,exit_day,stock_return,bench_return,common_surprise,residual_error FROM strategy_outcomes"
            )
        }
        self.assertEqual(by["before"][:2], (days[0], days[63]))
        self.assertEqual(by["at_open"][:2], (days[1], days[64]))
        realized, spy, common, residual = by["before"][2:]
        self.assertAlmostEqual(realized, 0.05)
        self.assertAlmostEqual(spy, 0.63)
        self.assertAlmostEqual(common, spy - ((1.06) ** 0.25 - 1))
        self.assertAlmostEqual(residual, realized - ((1.04) ** 0.25 - 1) - common)
        self.assertEqual(learning.summary(self.db, at(days[63], 16, 19))["matured"], 0)
        self.db.execute(
            "UPDATE strategy_bars SET adjusted=500 WHERE day=? AND symbol='ONE'",
            (days[63],),
        )
        self.assertEqual(learning.observe(self.db, at(days[65], 17)), 0)
        self.assertEqual(learning.summary(self.db, at(days[65], 17))["matured"], 2)
        self.assertAlmostEqual(
            self.db.execute(
                "SELECT stock_return FROM strategy_outcomes WHERE decision_id='before'"
            ).fetchone()[0],
            0.05,
        )

    def test_missing_target_never_moves_to_later_session_and_entry_can_follow_halt(
        self,
    ):
        days = trading_days(67)
        for i, day in enumerate(days):
            self.bars(day, "SPY", 100)
            if i != 63:
                self.bars(day, "ONE", 80 if i < 63 else 93)
            if i >= 1:
                self.bars(day, "HALT", 110 if i >= 64 else 100)
        learning.freeze(
            self.db, "batch", [candidate(), candidate("HALT")], at(days[0], 8)
        )
        self.assertEqual(learning.observe(self.db, at(days[65], 17)), 1)
        halt = self.db.execute(
            "SELECT entry_day,exit_day FROM strategy_outcomes WHERE symbol='HALT'"
        ).fetchone()
        self.assertEqual(halt, (days[1], days[64]))
        end = self.db.execute(
            "SELECT exit_day FROM strategy_forecast_targets WHERE symbol='ONE'"
        ).fetchone()[0]
        self.assertEqual(end, days[63])
        self.bars(days[63], "ONE", 88)
        self.assertEqual(learning.observe(self.db, at(days[66], 17)), 1)
        self.assertEqual(learning.summary(self.db, at(days[65], 17))["matured"], 1)
        self.assertEqual(learning.summary(self.db, at(days[66], 17))["matured"], 2)
        self.assertIn(
            "训练 0/8", learning.summary(self.db, at(days[66], 17))["rows"][2]["value"]
        )

    def test_both_endpoints_rebase_after_stock_split(self):
        days = trading_days(64)
        self.bars(days[0], "SPY", 100)
        self.bars(days[0], "ONE", 200)
        learning.freeze(self.db, "split", [candidate()], at(days[0], 9))
        self.assertEqual(learning.observe(self.db, at(days[0], 17)), 0)
        self.db.execute("UPDATE strategy_bars SET adjusted=100 WHERE symbol='ONE'")
        for i, day in enumerate(days[1:], start=1):
            self.bars(day, "SPY", 100)
            self.bars(day, "ONE", 100 + 5 * i / 63)
        self.assertEqual(learning.observe(self.db, at(days[-1], 17)), 1)
        levels = self.db.execute(
            "SELECT stock_entry,stock_exit,stock_return FROM strategy_outcomes"
        ).fetchone()
        self.assertEqual(levels[:2], (100, 105))
        self.assertAlmostEqual(levels[2], 0.05)

    def test_pending_parameter_order_matches_mysql_bindings(self):
        stamp = learning._time(at("2026-01-05", 8))
        for writing in (False, True):
            with self.subTest(for_write=writing):
                db = Mock(wraps=self.db)
                learning._pending(db, stamp, for_write=writing)
                query, args = db.execute.call_args.args
                self.assertEqual(mysql_store.bind_parameters(query).count("%s"), len(args))
                self.assertEqual(args, (stamp, stamp, stamp, stamp, int(writing), stamp, stamp))

    def test_due_symbols_prioritize_earliest_missing_deduplicate_and_retry_fairly(self):
        days = trading_days(65)
        for day in days:
            self.bars(day, "SPY", 100)
            self.bars(day, "READY", 100)
        self.bars(days[0], "HALTED", 100)
        learning.freeze(
            self.db, "older", [candidate("HALTED"), candidate("READY")], at(days[0], 8)
        )
        learning.freeze(
            self.db, "newer", [candidate("HALTED"), candidate("ABSENT")], at(days[0], 9)
        )
        self.assertEqual(learning.due_symbols(self.db, at(days[63], 16, 19)), [])
        when = at(days[63], 16, 20)
        self.assertEqual(learning.due_symbols(self.db, when), ["HALTED", "ABSENT"])
        self.assertEqual(learning.due_symbols(self.db, when, 1), ["HALTED"])
        self.assertEqual(learning.due_symbols(self.db, when, 0), [])
        learning.mark_due_attempts(self.db, ["HALTED"], when)
        learning.mark_due_attempts(self.db, ["HALTED"], when)
        self.assertEqual(learning.due_symbols(self.db, when), ["ABSENT"])
        later = when + dt.timedelta(days=1)
        self.assertEqual(learning.due_symbols(self.db, later), ["ABSENT", "HALTED"])
        learning.mark_due_attempts(self.db, ["HALTED"], later)
        self.assertEqual(
            learning.due_symbols(self.db, later + dt.timedelta(days=1)), ["ABSENT"]
        )
        self.bars(days[63], "HALTED", 99)
        self.assertEqual(learning.observe(self.db, later + dt.timedelta(days=2)), 3)
        self.assertEqual(
            learning.due_symbols(self.db, later + dt.timedelta(days=3)), ["ABSENT"]
        )
        self.assertEqual(learning.observe(self.db, when), 0)

    def test_source_slots_remain_bounded_and_never_price_a_future_end(self):
        days = trading_days(64)
        for day in days:
            self.bars(day, "SPY", 100)
        items = [candidate(f"ST{i:02d}") for i in range(15)]
        learning.freeze(self.db, "many", items, at(days[0], 8))
        self.assertEqual(learning.due_symbols(self.db, at(days[-2], 17), 100), [])
        when = at(days[-1], 17)
        selected = learning.due_symbols(self.db, when, 100)
        self.assertEqual(len(selected), 10)
        learning.mark_due_attempts(self.db, selected, when)
        self.assertEqual(len(learning.due_symbols(self.db, when)), 5)
        self.assertEqual(
            set(selected).intersection(learning.due_symbols(self.db, when)), set()
        )

    def cohorts(self, count, reverse=False, late=False, missing_beta=False):
        days = trading_days(64 * count)
        expected = 1.04**0.25 - 1
        for p in range(count):
            first = 64 * p
            excess = 0.025 if not reverse or p < 8 else -0.025
            for j, day in enumerate(days[first : first + 64]):
                self.bars(day, "SPY", 100)
                self.bars(day, "ONE", 100 * (1 + (expected + excess) * j / 63))
                self.bars(day, "TWO", 80 * (1 + (expected + excess) * j / 63))
            group = [
                candidate(),
                candidate("TWO", beta=None if missing_beta and p == 3 else 0),
            ]
            learning.freeze(self.db, f"P{p:02d}", group, at(days[first], 9))
            # Another valid forecast inside every period must not become an independent validation period.
            learning.freeze(self.db, f"overlap{p:02d}", group, at(days[first + 2], 9))
            if not late:
                learning.observe(self.db, at(days[first + 63], 17))
        when = at(days[-1], 18)
        if late:
            learning.observe(self.db, when)
        return learning.summary(self.db, when)

    def test_locked_out_of_sample_can_pass_on_controlled_synthetic_errors(self):
        report = self.cohorts(16)
        self.assertEqual(report["count"], 64)
        self.assertEqual(report["matured"], 62)
        self.assertIn("样本外 8/8", report["rows"][2]["value"])
        self.assertAlmostEqual(report["correction"], 0.03)

    def test_failed_holdout_retains_zero(self):
        report = self.cohorts(16, reverse=True)
        self.assertEqual(report["correction"], 0)
        self.assertTrue(any("0/8 期为正" in row["detail"] for row in report["rows"]))

    def test_fifteen_independent_periods_are_insufficient_despite_many_observations(
        self,
    ):
        report = self.cohorts(15)
        self.assertEqual(report["correction"], 0)
        self.assertIn("训练 8/8 · 样本外 7/8", report["rows"][2]["value"])

    def test_historical_backfill_after_test_start_cannot_activate_calibration(self):
        report = self.cohorts(16, late=True)
        self.assertEqual(report["correction"], 0)
        self.assertTrue(
            any(row["value"] == "样本外开始后才齐备" for row in report["rows"])
        )

    def test_missing_beta_cannot_be_dropped_to_cherry_pick_training_cohorts(self):
        report = self.cohorts(17, missing_beta=True)
        self.assertEqual(report["correction"], 0)
        self.assertIn("训练 7/8 · 样本外 8/8", report["rows"][2]["value"])


if __name__ == "__main__":
    unittest.main()
