import datetime as dt
import sqlite3
import unittest
from unittest.mock import patch

import adaptive_learning as model
from market import NY, UTC


def sessions(count):
    day = dt.date(2022, 1, 5)
    result = []
    while len(result) < count:
        if day.weekday() < 5:
            result.append(day.isoformat())
        day += dt.timedelta(days=1)
    return result


def at(day, h, m=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m), NY)


def prior(day):
    return (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()


def asset(days, close=100.0, opening=100.0):
    return {
        "bars": [[d, close, close, 2000, 1] for d in days],
        "opens": [[d, opening] for d in days],
    }


class Adaptive(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.execute("PRAGMA foreign_keys=ON")
        model.initialize(self.db)
        self.days = sessions(63 * 47 + 2)
        self.names = ["DOWN1", "DOWN2", "UP1", "UP2"]

    def tearDown(self):
        self.db.close()

    def freeze(self, day, name="X", score=0.04, as_of=None, at_time=None):
        return model.freeze(
            self.db,
            name,
            [{"symbol": "ONE", "as_of": as_of or prior(day), "forecast63": score}],
            at_time or at(day, 8),
        )

    def window(
        self,
        idx,
        reverse=False,
        accurate_score=False,
        mild=False,
        neutral=False,
        bad_neutral=False,
    ):
        days = self.days[idx * 63 : (idx + 1) * 63]
        when = at(days[0], 8)
        candidates = []
        assets = {}
        for s in self.names + (["MID1", "MID2"] if neutral else []):
            desired = (
                0.08 if s.startswith("UP") else -0.06 if s.startswith("DOWN") else 0.025
            )
            f = (
                desired + model.COST
                if accurate_score
                else (0.04 if s.startswith("UP") else -0.04)
            )
            if s.startswith("MID"):
                f = 0.0
            candidates.append({"symbol": s, "as_of": prior(days[0]), "forecast63": f})
            move = (0.005 if desired > 0 else -0.005) if mild else desired
            if bad_neutral and s.startswith("MID"):
                move = -move
            realized = (-move if reverse else move) + model.COST
            assets[s] = asset(days, round(100 * (1 + realized), 8))
        model.freeze(self.db, f"D{idx}", candidates, when)
        stamp = at(days[-1], 17)
        model.import_prices(
            self.db, {"assets": assets, "benchmark": asset(days)}, stamp
        )
        return model.advance(self.db, stamp)

    def test_initialization_deduplication_and_no_cold_probability(self):
        day = self.days[0]
        self.assertIsNone(model.predict({}, None)["probability"])
        self.assertIsNone(model.predict({}, 0.4)["expected_net63"])
        self.assertEqual(self.freeze(day), 1)
        self.assertEqual(self.freeze(day, "another", 0.8), 0)
        self.assertEqual(
            model.freeze(
                self.db,
                "X",
                [{"symbol": "TWO", "as_of": prior(day), "forecast63": 0.7}],
                at(day, 9),
            ),
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT score FROM adaptive_forecasts").fetchone()[0], 0.04
        )
        with self.assertRaises(ValueError):
            self.freeze(day, "future", as_of=day)
        self.assertEqual(model.context(self.db, at(day, 8))["matured"], 0)
        self.assertEqual(model.context(self.db, at(prior(day), 10))["count"], 0)

    def test_actual_open_strict_joint_count_and_exact_cost_boundary(self):
        days = self.days[:66]
        self.freeze(days[0], at_time=at(days[0], 9, 30))
        joint = [d for d in days if d != days[30]]
        stock = asset(joint, 100.13, 100)
        stock["bars"][0][2] = 999
        spy = asset(days, 200, 200)
        stamp = at(days[64], 16, 19)
        model.import_prices(
            self.db, {"assets": {"ONE": stock}, "benchmark": spy}, stamp
        )
        self.assertEqual(model.advance(self.db, stamp)["matured"], 0)
        stamp = at(days[64], 16, 20)
        model.import_prices(
            self.db, {"assets": {"ONE": stock}, "benchmark": spy}, stamp
        )
        self.assertEqual(model.advance(self.db, stamp)["matured"], 1)
        val = self.db.execute(
            "SELECT entry,exit,stock_open,stock_close,net,label FROM adaptive_outcomes"
        ).fetchone()
        self.assertEqual(val[:4], (days[1], days[64], 100, 100.13))
        self.assertEqual(val[4:], (0.0, 0))
        self.assertEqual(model.context(self.db, at(days[64], 16, 19))["matured"], 0)

    def test_missing_open_is_not_replaced_by_close_or_a_later_open(self):
        days = self.days[:63]
        self.freeze(days[0])
        spy = asset(days)
        stock = asset(days, 110)
        stock["opens"] = stock["opens"][1:]
        when = at(days[-1], 17)
        bundle = {"assets": {"ONE": stock}, "benchmark": spy}
        model.import_prices(self.db, bundle, when)
        self.assertEqual(model.advance(self.db, when)["matured"], 0)
        self.assertEqual(model.due_symbols(self.db, when), ["ONE"])
        model.mark_due_attempts(self.db, ["ONE"], when)
        self.assertEqual(model.due_symbols(self.db, when), [])
        stock["opens"].insert(0, [days[0], 100])
        later = when + dt.timedelta(days=1)
        model.import_prices(self.db, bundle, later)
        self.assertEqual(model.advance(self.db, later)["matured"], 1)
        self.assertEqual(model.context(self.db, when)["matured"], 0)
        self.assertEqual(
            self.db.execute("SELECT entry,label FROM adaptive_outcomes").fetchone(),
            (days[0], 1),
        )
        new = asset(days, 55, 50)
        model.import_prices(
            self.db,
            {"assets": {"ONE": new}, "benchmark": spy},
            later + dt.timedelta(days=1),
        )
        self.assertEqual(
            model.advance(self.db, later + dt.timedelta(days=1))["new_outcomes"], 0
        )
        self.assertEqual(
            self.db.execute(
                "SELECT stock_open,stock_close FROM adaptive_outcomes"
            ).fetchone(),
            (100, 110),
        )

    def test_future_interval_uses_distinct_source_lifetime_and_partial_is_censored(
        self,
    ):
        days = self.days[:73]
        self.freeze(days[0])
        when = at(days[-1], 17)
        model.import_prices(self.db, {"assets": {}, "benchmark": asset(days)}, when)
        state = model.advance(self.db, when)
        self.assertEqual((state["cohorts"].get("censored"), state["matured"]), (1, 0))
        next_day = self.days[73]
        self.freeze(next_day, "next")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM adaptive_cohorts").fetchone()[0], 2
        )

    def test_rolling_prospective_promotion_positive_drift_withdrawal_and_blocklist(
        self,
    ):
        first = None
        for i in range(16):
            ctx = self.window(i)
            if i == 7:
                first = ctx["shadow_version"]
                self.assertIsNotNone(first)
            if i < 15:
                self.assertIsNone(ctx["model_version"])
                self.assertIsNone(model.predict(ctx, 0.04)["probability"])
        self.assertEqual(ctx["model_version"], first)
        p = model.predict(ctx, 0.04)
        self.assertEqual(p["probability"], 1)
        self.assertGreaterEqual(p["upper"], p["probability"])
        self.assertLess(p["lower"], p["probability"])
        self.assertAlmostEqual(p["expected_net63"], 0.08)
        self.assertAlmostEqual(p["expected_excess63"], 0.0813)
        self.assertAlmostEqual(p["q10"], 0.08)
        self.assertIsNone(model.predict(ctx, 0)["probability"])
        self.assertEqual(ctx["activation_metrics"]["brier"], 0)
        self.assertEqual(ctx["activation_metrics"]["base_brier"], 0.25)
        for i in range(16, 20):
            drift = self.window(i, reverse=True)
        self.assertIsNone(drift["model_version"])
        self.assertIsNone(model.predict(drift, 0.04)["probability"])
        self.assertTrue(
            any(
                e["kind"] == "withdrawn" and e["model"] == first for e in drift["audit"]
            )
        )
        for i in range(20, 45):
            ctx = self.window(i)
        reversals = self.db.execute(
            "SELECT COUNT(*) FROM adaptive_events WHERE model=? AND kind='active'",
            (first,),
        ).fetchone()[0]
        self.assertEqual(reversals, 1)
        self.assertNotEqual(ctx["model_version"], first)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM adaptive_models WHERE fingerprint=(SELECT fingerprint FROM adaptive_models WHERE id=?)",
                (first,),
            ).fetchone()[0],
            1,
        )

    def test_unseen_holdout_failure_uses_only_frozen_shadow_forecasts(self):
        for i in range(16):
            ctx = self.window(i, reverse=i >= 8)
        self.assertIsNone(ctx["model_version"])
        failed = [e for e in ctx["audit"] if e["kind"] == "rejected"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["detail"]["brier"], 1)
        self.assertIsNone(model.predict(ctx, -0.04)["probability"])
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM adaptive_guesses WHERE role='shadow'"
            ).fetchone()[0],
            32,
        )

    def test_magnitude_requires_separate_evidence_and_manual_revoke_is_audited(self):
        for i in range(16):
            ctx = self.window(i, accurate_score=True)
        self.assertTrue(model.predict(ctx, 0.0813)["calibrated"])
        self.assertIsNone(model.predict(ctx, 0.0813)["expected_net63"])
        old = ctx["model_version"]
        later = at(self.days[63 * 16], 17)
        before = model.context(self.db, later - dt.timedelta(days=1))
        stopped = model.rollback(self.db, later, "reader", "撤回本版本")
        self.assertIsNone(stopped["model_version"])
        self.assertNotEqual(before["version"], stopped["version"])
        self.assertEqual(stopped["audit"][-1]["actor"], "reader")
        repeat = model.rollback(
            self.db, later + dt.timedelta(seconds=1), "reader", "撤回本版本"
        )
        self.assertEqual(stopped["version"], repeat["version"])
        self.assertEqual(
            model.context(self.db, later - dt.timedelta(days=1))["model_version"], old
        )
        with self.assertRaises(ValueError):
            model.rollback(self.db, later, "", "")

    def test_profitable_direction_can_stay_correct_while_trade_magnitudes_fail(self):
        for i in range(16):
            ctx = self.window(i)
        self.assertTrue(ctx["activation_metrics"]["magnitude_valid"])
        for i in range(16, 20):
            ctx = self.window(i, mild=True)
        withdrawal = [e for e in ctx["audit"] if e["kind"] == "withdrawn"][-1]
        self.assertEqual(withdrawal["detail"]["brier"], 0)
        self.assertEqual(withdrawal["detail"]["interval_coverage"], 0)
        self.assertGreater(
            withdrawal["detail"]["mae"], withdrawal["detail"]["score_mae"]
        )
        self.assertIsNone(model.predict(ctx, 0.04)["expected_net63"])
        self.assertIn("收益幅度", withdrawal["reason"])

    def test_unsupported_validation_cell_abstains_and_no_drift_keeps_active(self):
        for i in range(16):
            ctx = self.window(i, neutral=i < 8)
        self.assertIsNotNone(ctx["model_version"])
        self.assertEqual(model.predict(ctx, 0)["status"], "unvalidated_bin")
        self.assertIsNone(model.predict(ctx, 0)["probability"])
        original = ctx["model_version"]
        for i in range(16, 20):
            ctx = self.window(i)
        self.assertEqual(ctx["model_version"], original)
        self.assertEqual(ctx["monitor"]["brier"], 0)

    def test_wall_clock_expiry_prevents_issuance_before_worker_and_is_audited_once(
        self,
    ):
        for i in range(16):
            ctx = self.window(i)
        original = ctx["model_version"]
        live = at(self.days[63 * 16 - 1], 17)
        deadline = live.astimezone(UTC) + dt.timedelta(days=150)
        self.assertEqual(
            model.context(self.db, deadline - dt.timedelta(microseconds=1))[
                "model_version"
            ],
            original,
        )
        expired = model.context(self.db, deadline)
        self.assertIsNone(expired["model_version"])
        self.assertNotEqual(ctx["version"], expired["version"])
        self.assertIsNone(model.predict(expired, 0.04)["expected_excess63"])
        day = (deadline.date() - dt.timedelta(days=1)).isoformat()
        model.freeze(
            self.db,
            "expired_frozen",
            [{"symbol": "NEW", "as_of": day, "forecast63": 0.04}],
            deadline,
        )
        self.assertIsNone(
            self.db.execute(
                "SELECT p FROM adaptive_guesses WHERE symbol='NEW' AND role='active'"
            ).fetchone()
        )
        withdrawn = model.advance(self.db, deadline)
        self.assertIn("150", withdrawn["audit"][-1]["reason"])
        self.assertEqual(
            withdrawn["version"], model.advance(self.db, deadline)["version"]
        )

    def test_a_losing_bin_is_withheld_even_when_the_global_model_passes(self):
        self.names = ["UP1", "UP2", "UP3", "UP4", "DOWN1", "DOWN2", "DOWN3", "DOWN4"]
        for i in range(16):
            ctx = self.window(i, neutral=True, bad_neutral=i >= 8)
        self.assertTrue(ctx["activation_metrics"]["passed"])
        self.assertAlmostEqual(ctx["activation_metrics"]["brier"], 0.2)
        self.assertIsNotNone(model.predict(ctx, 0.04)["probability"])
        self.assertEqual(model.predict(ctx, 0)["status"], "unvalidated_bin")

    def test_split_between_two_different_chart_vintages_cannot_create_a_loss(self):
        days = self.days[:63]
        self.freeze(days[0])
        first = asset(days[:1], 200, 200)
        model.import_prices(
            self.db,
            {"assets": {"ONE": first}, "benchmark": asset(days[:1])},
            at(days[0], 17),
        )
        later = asset(days[1:], 110, 110)
        # A later chart reports only new days on post-split basis. The original opening stays as then traded.
        later["bars"][0][4] = 2
        end = at(days[-1], 17)
        model.import_prices(
            self.db, {"assets": {"ONE": later}, "benchmark": asset(days[1:])}, end
        )
        self.assertEqual(model.advance(self.db, end)["matured"], 1)
        levels = self.db.execute(
            "SELECT stock_open,stock_close,stock_return,label FROM adaptive_outcomes"
        ).fetchone()
        self.assertEqual(levels, (100.0, 110.0, 0.1, 1))

    def test_v21_open_cohort_and_first_publication_survive_v22_cutover(self):
        days = self.days[:64]
        names = ["ONE", "TWO", "THREE", "FOUR", "FIVE"]
        data = [
            {"symbol": s, "as_of": prior(days[0]), "forecast63": 0.03} for s in names
        ]
        with patch.object(model, "RULE", "adaptive-price63-v2.1"):
            self.assertEqual(model.freeze(self.db, "old-five", data, at(days[0], 8)), 5)
        first_publications = list(
            self.db.execute("SELECT * FROM adaptive_publications ORDER BY symbol")
        )
        self.db.execute(
            "INSERT INTO adaptive_events(at,model,kind,actor,reason,detail) VALUES(?,NULL,'manual_hold','legacy','old','{}')",
            (model._time(at(days[0], 8)),),
        )
        model.initialize(self.db)
        untouched = model.context(self.db, at(days[0], 9))
        self.assertEqual(
            (untouched["count"], untouched["archived_count"], untouched["cohorts"]),
            (0, 5, {}),
        )
        self.assertEqual(untouched["audit"], [])
        self.assertEqual(model.freeze(self.db, "same-clock", data, at(days[0], 9)), 0)
        self.assertEqual(
            first_publications,
            list(
                self.db.execute("SELECT * FROM adaptive_publications ORDER BY symbol")
            ),
        )
        updated = [
            {
                **v,
                "as_of": days[0],
                "forecast63": 0.07,
                "policy_version": "paper-us-v2.2",
            }
            for v in data
        ]
        self.assertEqual(model.freeze(self.db, "current", updated, at(days[1], 8)), 5)
        self.assertEqual(model.context(self.db, at(days[1], 8))["cohorts"], {"open": 1})
        bundle = {
            "benchmark": asset(days),
            "assets": {s: asset(days, 110) for s in names},
        }
        t = at(days[-2], 17)
        model.import_prices(self.db, bundle, t)
        first = model.advance(self.db, t)
        self.assertEqual((first["matured"], first["archived_matured"]), (0, 5))
        self.assertEqual(
            first["archived_by_rule"],
            [{"rule": "adaptive-price63-v2.1", "count": 5, "matured": 5}],
        )
        t = at(days[-1], 17)
        model.import_prices(self.db, bundle, t)
        result = model.advance(self.db, t)
        self.assertEqual(
            (result["count"], result["matured"], result["cohorts"]),
            (5, 5, {"complete": 1}),
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM adaptive_outcomes").fetchone()[0], 10
        )
        with self.assertRaises(ValueError):
            model.freeze(
                self.db,
                "bad-policy",
                [
                    {
                        "symbol": "NEW",
                        "as_of": days[-2],
                        "forecast63": 0.01,
                        "policy_version": "paper-us-v2.1",
                    }
                ],
                t,
            )

    def test_new_rule_must_earn_its_own_rolling_training_and_shadow_validation(self):
        with patch.object(model, "RULE", "adaptive-price63-v2.1"):
            for i in range(16):
                old = self.window(i)
            self.assertTrue(model.predict(old, 0.04)["calibrated"])
        self.assertEqual(model.predict(old, 0.04)["status"], "version_mismatch")
        t = at(self.days[16 * 63 - 1], 18)
        start = model.advance(self.db, t)
        self.assertIsNone(start["model_version"])
        self.assertIsNone(start["shadow_version"])
        self.assertEqual(
            (start["count"], start["archived_count"], start["archived_matured"]),
            (0, 64, 64),
        )
        for i in range(16, 32):
            current = self.window(i)
            if i < 23:
                self.assertIsNone(current["shadow_version"])
            if i < 31:
                self.assertIsNone(current["model_version"])
        self.assertNotEqual(current["model_version"], old["model_version"])
        self.assertEqual(current["model"]["train_ids"], list(range(17, 25)))
        self.assertEqual(current["activation_metrics"]["ids"], list(range(25, 33)))
        self.assertEqual(current["archived_count"], 64)
        self.assertEqual(current["matured"], 64)
        self.assertFalse(
            any(e["model"] == old["model_version"] for e in current["audit"])
        )


if __name__ == "__main__":
    unittest.main()
