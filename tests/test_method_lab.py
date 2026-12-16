"""Independent prices and controlled future periods for the research-only method contest."""

import datetime as dt
import sqlite3
import unittest
from contextlib import closing
from decimal import Decimal

import decision_sources
import method_lab as lab
from market import NY
from strategy_engine import iso


def at(day, hour, minute=0):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour, minute), NY)


def days(count):
    current = dt.date(2021, 1, 5)
    result = []
    while len(result) < count:
        if current.weekday() < 5:
            result.append(current.isoformat())
        current += dt.timedelta(days=1)
    return result


def bars(ds, ending=100, opening=100):
    return {
        "bars": [
            [
                d,
                ending if i == len(ds) - 1 else 100,
                ending if i == len(ds) - 1 else 100,
                1000,
                1,
            ]
            for i, d in enumerate(ds)
        ],
        "opens": [[d, opening] for d in ds],
    }


def bundle(ds, when, move=0, names=("ONE", "TWO"), market=0):
    return {
        "collected_at": iso(when),
        "assets": {s: bars(ds, round(100 * (1 + move), 6)) for s in names},
        "benchmark": bars(ds, round(100 * (1 + market), 6)),
    }


def row(s, day, forecast=0.16, plain=0.24):
    return {
        "symbol": s,
        "as_of": day,
        "forecast63": forecast,
        "baseline_score63": plain,
        "status": "abstain",
    }


class MethodLab(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys=ON")
        lab.initialize(self.db)
        self.calendar = days(63 * 42 + 5)

    def window(self, idx, actual=0.09, overlap=False):
        ds = self.calendar[1 + idx * 63 : 1 + (idx + 1) * 63]
        ref = self.calendar[idx * 63]
        issued = at(ds[0], 8)
        s = ("ONE", "TWO")
        b = bundle([ref], issued, names=s)
        lab.freeze(self.db, "D" + str(idx), [row(x, ref) for x in s], b, issued)
        if overlap:
            later = at(ds[1], 8)
            lab.freeze(
                self.db,
                "O" + str(idx),
                [row(x, ds[0]) for x in s],
                bundle([ds[0]], later, names=s),
                later,
            )
        end = at(ds[-1], 17)
        obs = lab.observe(self.db, bundle(ds, end, actual, names=s), end)
        return lab.report(self.db, end), obs

    def test_frozen_bias_formula_is_portable_and_does_not_fill_missing_values(self):
        self.assertEqual(lab._expression("bias/321"), ("offset", "evidence", 321))
        self.assertAlmostEqual(lab._score("bias/-137", {"evidence": 0.05}), 0.0363)
        self.assertIsNone(lab._score("bias/321", {}))
        self.assertIn("+3.21", lab._describe("bias/321")[1])
        for key in ("bias/501", "bias/0", "bias/004", "bias/-", "bias/--4", "bias/abc"):
            with self.assertRaises(KeyError):
                lab._expression(key)

    def test_reference_time_dedup_and_ineligible_inputs_are_explicit(self):
        ref, day = self.calendar[:2]
        t = at(day, 8)
        a = row("ONE", ref)
        b = bundle([ref], t, names=("ONE", "TWO"))
        no = row("TWO", ref)
        no.update(chain={"state": "awaiting_filing"})
        first = lab.freeze(self.db, "A", [a, no, row("MISS", None)], b, t)
        self.assertEqual(first, {"cases": 3, "predictions": 4, "missing": 8})
        self.assertEqual(
            lab.freeze(self.db, "repeat", [dict(a, forecast63=99)], b, t)["cases"], 0
        )
        self.assertEqual(
            lab.freeze(self.db, "A", [row("OTHER", ref)], b, t)["cases"], 0
        )
        rep = lab.report(self.db, t)
        self.assertEqual(rep["counts"]["cases"], 3)
        self.assertEqual(rep["counts"]["matured"], 0)
        self.assertEqual(rep["counts"]["opinions_missing"], 8)
        self.assertEqual(rep["attributions"], [])
        self.assertTrue(
            all(
                x["actual_net"] is None and x["direction_correct"] is None
                for x in rep["pending_forecasts"]
            )
        )
        self.assertEqual(len(rep["pending_forecasts"]), 12)
        self.assertIsNone(rep["competition"]["champion"])
        self.assertEqual(
            lab.report(self.db, t - dt.timedelta(seconds=1))["counts"]["cases"], 0
        )
        b["collected_at"] = iso(t + dt.timedelta(days=1))
        lab.freeze(self.db, "future", [row("X", day)], b, t)
        self.assertEqual(
            self.db.execute("SELECT ref FROM method_cases WHERE symbol='X'").fetchone()[
                0
            ],
            None,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE method_views SET gross=0")
        existing = {
            r[0]
            for r in self.db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertTrue(all(x.startswith("method_") for x in existing))

    def test_true_open_63_common_days_fees_benchmark_and_independent_operating_facts(
        self,
    ):
        ds = self.calendar[:66]
        t = at(ds[1], 9, 30)
        c = row("ONE", ds[0], 0.03)
        c["chain"] = {
            "rule": "op-v1",
            "state": "applied",
            "proof": {"accession": "ABC", "frequency": "quarter"},
            "target": {"growth": 0.1},
        }
        lab.freeze(self.db, "case", [c], bundle([ds[0]], t), t)
        joint = [d for d in ds[1:] if d != ds[20]]
        end = at(ds[-1], 17)
        b = bundle([], end, names=())
        b["assets"]["ONE"] = bars(joint, 120, 100)
        b["benchmark"] = bars(ds[1:], 108, 100)
        lab.observe(self.db, b, end)
        obs = next(
            x
            for x in lab.report(self.db, end)["attributions"]
            if x["method_id"] == lab.BASE
        )
        self.assertEqual((obs["entry"], obs["exit"]), (ds[2], ds[65]))
        self.assertAlmostEqual(obs["actual_excess"], 0.12)
        self.assertAlmostEqual(obs["actual_net"], 0.1187)
        self.assertAlmostEqual(obs["magnitude_error"], 0.09)
        self.assertTrue(obs["direction_correct"])
        self.assertAlmostEqual(obs["benchmark_surprise"], 0.08 - (1.06**0.25 - 1))
        self.assertAlmostEqual(
            obs["stock_error"], obs["benchmark_surprise"] + obs["relative_error"]
        )
        self.assertEqual(obs["operating_status"], "pending")
        key = self.db.execute("SELECT operating FROM method_cases").fetchone()[0]
        self.db.execute(
            "CREATE TABLE operating_checks(hypothesis_id TEXT,observed_at TEXT,payload TEXT)"
        )
        later = end + dt.timedelta(days=3)
        self.db.execute(
            "INSERT INTO operating_checks VALUES(?,?,?)",
            (
                key,
                iso(later),
                lab._dump(
                    {
                        "result": "contradicted",
                        "proof": {
                            "available_at": iso(end),
                            "source_url": "https://example.org/fixture",
                        },
                    }
                ),
            ),
        )
        self.assertEqual(
            lab.report(self.db, end)["attributions"][0]["operating_status"], "pending"
        )
        r = lab.report(self.db, later)["attributions"][0]
        self.assertEqual(r["operating_status"], "contradicted")
        self.assertAlmostEqual(r["actual_net"], 0.1187)

    def test_missing_open_backfills_without_replacing_entry_or_double_booking(self):
        ds = self.calendar[:64]
        t = at(ds[1], 8)
        lab.freeze(self.db, "missing", [row("ONE", ds[0])], bundle([ds[0]], t), t)
        end = at(ds[-1], 17)
        b = bundle(ds[1:], end, 0.0013, names=("ONE",))
        b["assets"]["ONE"]["opens"] = b["assets"]["ONE"]["opens"][1:]
        self.assertEqual(lab.observe(self.db, b, end)["new_outcomes"], 0)
        self.assertEqual(lab.observations_due(self.db, end), ["ONE"])
        lab.mark_attempts(self.db, ["ONE"], end)
        self.assertEqual(lab.observations_due(self.db, end), [])
        later = end + dt.timedelta(days=1)
        b["collected_at"] = iso(later)
        b["assets"]["ONE"]["opens"].insert(0, [ds[1], 100])
        self.assertEqual(lab.observe(self.db, b, later)["new_outcomes"], 1)
        self.assertEqual(
            self.db.execute("SELECT entry,net,label FROM method_actual").fetchone(),
            (ds[1], 0.0, 0),
        )
        self.assertEqual(lab.observe(self.db, b, later)["new_outcomes"], 0)
        self.assertEqual(lab.report(self.db, end)["counts"]["matured"], 0)

    def test_predeclared_rules_must_beat_both_baselines_on_new_frozen_cases(self):
        for i in range(16):
            rep, _ = self.window(i, overlap=True)
            if i < 7:
                self.assertIsNone(rep["competition"]["challenger"])
            if i < 15:
                self.assertIsNone(rep["competition"]["champion"])
        comp = rep["competition"]
        self.assertIsNotNone(comp["champion"])
        self.assertEqual(comp["validation"]["period_ids"], list(range(9, 17)))
        self.assertEqual(
            (comp["validation"]["wins"], comp["validation"]["parity_wins"]), (8, 8)
        )
        self.assertEqual(rep["counts"]["independent_periods"], 16)
        self.assertGreater(rep["counts"]["matured"], 16 * 2)
        self.assertFalse(comp["applies_to_orders"])
        self.assertNotIn(
            "strategy_orders",
            {r[0] for r in self.db.execute("SELECT name FROM sqlite_master")},
        )
        issued = self.db.execute(
            """SELECT MIN(c.issued) FROM method_views v JOIN method_cases c ON v.case_id=c.id
                                WHERE v.method=?""",
            (comp["champion"],),
        ).fetchone()[0]
        proposal = next(e for e in rep["audit"] if e["kind"] == "proposed")
        self.assertGreater(issued, proposal["at"])
        for i in range(16, 20):
            rep, _ = self.window(i, actual=0.16)
        self.assertIsNone(rep["competition"]["champion"])
        self.assertTrue(any(e["kind"] == "withdrawn" for e in rep["audit"]))

    def test_future_loss_rejects_candidate_against_frozen_parity_baseline(self):
        for i in range(16):
            rep, _ = self.window(i, actual=0.09 if i < 8 else 0)
        self.assertIsNone(rep["competition"]["champion"])
        rejected = next(e for e in rep["audit"] if e["kind"] == "rejected")
        self.assertEqual(rejected["detail"]["parity_wins"], 0)

    def test_new_method_can_replace_old_shadow_champion_on_fresh_windows(self):
        for i in range(16):
            rep, _ = self.window(i)
        first = rep["competition"]["champion"]
        self.assertIsNotNone(first)
        # A generated correction first loses to its locked comparator. Its replacement
        # qualifies only after a fresh eight-period contest, which ends in period 37.
        for i in range(16, 37):
            rep, _ = self.window(i, actual=0.12)
        self.assertIsNotNone(rep["competition"]["champion"])
        self.assertNotEqual(first, rep["competition"]["champion"])
        self.assertTrue(any(e["kind"] == "rejected" for e in rep["audit"]))
        self.assertTrue(any(e["kind"] == "retired" for e in rep["audit"]))

    def test_matured_errors_synthesize_a_new_frozen_formula_and_future_labels_validate_it(
        self,
    ):
        for i in range(8):
            rep, _ = self.window(i, actual=0.1837)
            if i < 7:
                self.assertIsNone(rep["competition"]["challenger"])
        comp = rep["competition"]
        derived = comp["challenger"]
        self.assertNotIn(derived, lab.EXPRESSIONS)
        # Compute the coefficient independently from the two constructed price paths and original forecast.
        realized = (Decimal("118.37") - Decimal("100")) / Decimal("100")
        original = Decimal("0.16")
        expected = int((realized - original) * 10000)
        self.assertEqual(derived, "bias/" + str(expected))
        fit = comp["training"]["synthesis"]
        self.assertEqual((fit["offset_bp"], fit["same_direction_periods"]), (237, 8))
        self.assertTrue(all(row["covered"] == 2 for row in fit["periods"]))
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM method_views WHERE method=?", (derived,)
            ).fetchone()[0],
            0,
        )
        for i in range(8, 16):
            rep, _ = self.window(i, actual=0.1812)
        self.assertEqual(rep["competition"]["champion"], derived)
        held = rep["competition"]["validation"]
        self.assertEqual((held["wins"], held["parity_wins"]), (8, 8))
        self.assertEqual(held["fixed_control"]["wins"], 8)
        self.assertAlmostEqual(held["mae"], 0.0025, places=10)
        self.assertFalse(rep["competition"]["applies_to_orders"])
        frozen = [
            r[0]
            for r in self.db.execute(
                "SELECT gross FROM method_views WHERE method=?", (derived,)
            )
        ]
        self.assertEqual(len(frozen), 16)
        self.assertTrue(all(abs(float(realized) - score) < 1e-12 for score in frozen))

    def test_generated_correction_loses_to_future_data_and_stays_out_of_orders(self):
        for i in range(16):
            rep, _ = self.window(i, actual=0.1837 if i < 8 else 0.16)
        self.assertIsNone(rep["competition"]["champion"])
        rejected = next(ev for ev in rep["audit"] if ev["kind"] == "rejected")
        self.assertEqual(rejected["detail"]["wins"], 0)
        self.assertFalse(rep["competition"]["applies_to_orders"])

    def test_generated_method_loses_when_locked_fixed_comparator_is_more_accurate(self):
        for i in range(16):
            rep, _ = self.window(i, actual=0.1837 if i < 8 else 0.199)
        check = rep["competition"]["validation"]
        self.assertEqual(
            (check["wins"], check["parity_wins"], check["fixed_control"]["wins"]),
            (8, 8, 0),
        )
        self.assertIsNone(rep["competition"]["champion"])
        self.assertTrue(any(e["kind"] == "rejected" for e in rep["audit"]))

    def test_alternating_errors_do_not_create_a_bias_formula(self):
        for i in range(8):
            self.window(i, actual=0.21 if i % 2 else 0.14)
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM method_trials WHERE method LIKE 'bias/%'"
            ).fetchone()[0],
            0,
        )
        groups = lab._rows(self.db, "SELECT * FROM method_cohorts ORDER BY id", ())
        groups = list(groups)
        self.assertIsNone(lab._bias_proposal(self.db, groups, groups[0]["issued"]))

    def test_historical_real_nvda_split_matches_direct_provider_adjusted_price_ratio(
        self,
    ):
        # A historical software cross-check of real prices. These are not forward lab observations.
        data = decision_sources.load_seed()
        nv, spy = data["assets"]["NVDA"], data["benchmark"]
        nb, sb = {b[0]: b for b in nv["bars"]}, {b[0]: b for b in spy["bars"]}
        so, no = dict(spy["opens"]), dict(nv["opens"])
        joint = sorted(d for d in nb.keys() & sb.keys() if d >= "2024-05-02")
        first, last = joint[0], joint[62]
        self.assertTrue(any(nb[d][4] == 10 for d in joint[:63]))
        t, end = at(first, 8), at(last, 17)
        snap = {"collected_at": iso(t), "assets": {"NVDA": nv}, "benchmark": spy}
        lab.freeze(self.db, "historical-check", [row("NVDA", "2024-05-01")], snap, t)
        lab.observe(self.db, {**snap, "collected_at": iso(end)}, end)
        goal = Decimal(str(nb[last][2])) / Decimal(str(no[first])) - Decimal(
            str(sb[last][2])
        ) / Decimal(str(so[first]))
        stored = self.db.execute(
            "SELECT entry,exit,excess,net,label FROM method_actual"
        ).fetchone()
        self.assertEqual(stored[:2], (first, last))
        self.assertAlmostEqual(stored[2], float(goal), places=6)
        self.assertAlmostEqual(stored[3], float(goal) - 0.0013, places=6)
        self.assertEqual(stored[4], int(goal > Decimal(".0013")))

    def test_snapshot_backup_restores_locked_grammar_contest_and_idempotence(self):
        for i in range(9):
            before, _ = self.window(i)
        t = at(self.calendar[63 * 9], 17)
        with closing(sqlite3.connect(":memory:")) as restored:
            self.db.backup(restored)
            lab.initialize(restored)
            after = lab.report(restored, t)
            self.assertEqual(before, after)
            count = restored.execute("SELECT COUNT(*) FROM method_views").fetchone()[0]
            b = bundle([self.calendar[63 * 9]], t)
            self.assertEqual(
                lab.freeze(restored, "D8", [], b, t),
                {"cases": 0, "predictions": 0, "missing": 0},
            )
            self.assertFalse(lab.observe(restored, b, t)["changed"])
            self.assertEqual(
                restored.execute("SELECT COUNT(*) FROM method_views").fetchone()[0],
                count,
            )

    def test_trend_uses_only_126_to_21_prior_sessions_and_cannot_use_later_prices(self):
        ds = self.calendar[:140]
        ref = ds[128]
        when = at(ds[129], 8)
        b = bundle(ds, when, names=("ONE",))
        b["assets"]["ONE"]["bars"][2][2] = 80
        b["assets"]["ONE"]["bars"][107][2] = 105
        for i in range(129, 140):
            b["assets"]["ONE"]["bars"][i][2] = 1_000_000
        lab.freeze(self.db, "trend", [row("ONE", ref)], b, when)
        r = next(
            x
            for x in lab.report(self.db, when)["pending_forecasts"]
            if x["method_id"] == "trend"
        )
        self.assertAlmostEqual(r["predicted_excess"], (105 / 80) ** (63 / 105) - 1)
        self.assertEqual(
            (r["source"]["trend"]["start"], r["source"]["trend"]["end"]),
            (ds[2], ds[107]),
        )


if __name__ == "__main__":
    unittest.main()
