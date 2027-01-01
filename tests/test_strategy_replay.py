import collections
import copy
import importlib.util
import json
import sqlite3
from types import SimpleNamespace
import unittest

import strategy_replay as replay


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = replay.History()

    def test_frozen_scope_and_original_issuer(self):
        h = self.history
        self.assertEqual(set(h.members), {"CRM", "AMGN", "HON", "XOM", "PFE", "RTX"})
        self.assertEqual(h.members["XOM"]["cik"], 34088)
        self.assertEqual(
            collections.Counter(v["action"] for v in h.members.values()),
            {"addition": 3, "deletion": 3},
        )
        self.assertLess(h.protocol["universe_announced"], h.protocol["phases"][0]["start"])
        for ph in h.protocol["phases"]:
            days = replay.exchange_sessions(
                ph, json.loads((replay.ARCHIVE / "sessions.json").read_text())
            )
            self.assertFalse(replay.unknown_prices(h, days, ["SPY", *h.members]))

    def test_no_future_prices_filings_or_unseen_adjustments(self):
        history = self.history
        day = "2022-02-01"
        bundle = history.bundle(day)
        cutoff_utc = replay.iso(replay.time_at(day))
        self.assertTrue(all(r[0] <= day for r in bundle["benchmark"]["bars"]))
        for asset in bundle["assets"].values():
            self.assertTrue(
                all(r["available_at"] <= cutoff_utc and r["end"] <= day for r in asset["years"])
            )
            self.assertEqual(len(asset["years"]), len({r["end"] for r in asset["years"]}))
        for observation in bundle["measurements"]:
            self.assertLessEqual(observation["available_at"], cutoff_utc)
            self.assertLessEqual(observation["observed_at"], cutoff_utc)
        split_bars = [["2021-01-04", 10, 11, 100, 1], ["2021-01-05", 5, 6, 200, 2]]
        self.assertEqual(replay.market_slice(split_bars, "2021-01-04")[0][0][2], 11)
        self.assertEqual(replay.market_slice(split_bars, "2021-01-05")[0][0][2], 5.5)

    def test_next_open_to_sixty_third_close(self):
        history = self.history
        decision_day = "2024-03-28"
        label = replay.security_label(history, "AMGN", decision_day)
        self.assertEqual(label["entry"], "2024-04-01")
        self.assertEqual(label["target"], "2024-06-28")
        entry_bar = history.prices["AMGN"][label["entry"]]
        target_bar = history.prices["AMGN"][label["target"]]
        self.assertAlmostEqual(target_bar[2] / entry_bar[1] - 1, label["stock_return"])
        self.assertNotEqual(target_bar[2] / entry_bar[2] - 1, label["stock_return"])
        self.assertTrue(replay.usable_label(label, history.protocol["phases"][-1]))
        self.assertFalse(
            replay.usable_label(
                replay.security_label(history, "AMGN", "2023-11-30"), history.protocol["phases"][1]
            )
        )

    def test_published_precision_only_changes_numeric_rendering(self):
        value = 0.123456789123
        far = 0.123456789125
        self.assertEqual(
            replay.canonical(replay.published([value])),
            replay.canonical(replay.published([value + 1e-16])),
        )
        self.assertNotEqual(
            replay.canonical(replay.published([value])), replay.canonical(replay.published([far]))
        )
        endpoints = replay.published(
            [{"v": 0.0013 - 1e-16, "success": False}, {"v": 0.0013 + 1e-16, "success": True}]
        )
        self.assertEqual(endpoints[0]["v"], endpoints[1]["v"])
        self.assertIs(endpoints[0]["success"], False)
        self.assertIs(endpoints[1]["success"], True)
        date = "2024-01-02"
        prices = {"SPY": {date: [date, 100, 100, 1, 1]}, "A": {}}
        h = SimpleNamespace(prices=prices, days=[date], protocol={"target_excess": 0.0013})
        for close, beats in (
            (100.12999999999998, False),
            (100.13, False),
            (100.13000000000002, True),
        ):
            prices["A"][date] = [date, 100, close, 1, 1]
            label = replay.security_label(h, "A", "2023-12-29", horizon=1)
            self.assertEqual(replay.published(label["gross_excess"]), 0.0013)
            self.assertIs(label["success"], beats)
        self.assertEqual(
            replay.canonical(replay.published([-1e-17, False, None])), b"[0.0,false,null]"
        )
        with self.assertRaises(ValueError):
            replay.published(float("nan"))

    def test_results_notice_blocks_between_real_earnings_and_normalized_filing(self):
        h = self.history
        before = h.bundle("2022-02-01")["assets"]["AMGN"]
        bundle = h.bundle("2022-02-08")
        during = bundle["assets"]["AMGN"]
        after = h.bundle("2022-02-23")["assets"]["AMGN"]
        self.assertIsNone(before["recent_results_notice"])
        notice = during["recent_results_notice"]
        self.assertEqual(notice["accession"], "0000318154-22-000005")
        self.assertEqual(notice["available_at"], "2022-02-07T21:16:56Z")
        self.assertEqual(notice["observed_at"], replay.iso(replay.time_at("2022-02-08")))
        self.assertIsNone(notice["period_end"])
        self.assertEqual(during["results_notices_checked_at"], notice["observed_at"])
        self.assertEqual(during["normalized_results_filing"]["period_end"], "2021-09-30")
        self.assertEqual(after["normalized_results_filing"]["period_end"], "2021-12-31")
        self.assertIsNone(after["recent_results_notice"])
        table = copy.deepcopy(h.notices["AMGN"])
        table["items"][table["accessionNumber"].index(notice["accession"])] = ""
        measured = [r for r in bundle["measurements"] if r["symbol"] == "AMGN"]
        incomplete = replay.notice_fields(
            h.members["AMGN"], table, measured, notice["observed_at"], h.notice_manifest
        )
        self.assertEqual(incomplete["results_notices_coverage"], "partial")
        self.assertIsNone(incomplete["results_notices_checked_at"])

    def test_missing_member_retained_and_unidentified(self):
        h = copy.copy(self.history)
        h.prices = {**h.prices, "AMGN": h.prices["AMGN"].copy()}
        h.prices["AMGN"].pop("2024-04-02")
        self.assertEqual(replay.security_label(h, "AMGN", "2024-03-28")["status"], "unidentified")
        self.assertIn("AMGN", h.members)
        self.assertEqual(
            replay.unknown_prices(h, ["2024-04-02"], h.members),
            [{"symbol": "AMGN", "date": "2024-04-02"}],
        )
        self.assertFalse(replay.unknown_prices(h, ["2024-04-02"], ["SPY"]))
        import adaptive_learning as adaptive
        import evidence_policy as evidence

        test_phase = {"id": "test", "start": "2024-04-01", "end": "2024-04-03"}
        states = {name: sqlite3.connect(":memory:") for name in replay.VARIANT_OPTIONS}
        try:
            for db in states.values():
                db.row_factory = sqlite3.Row
                db.execute("CREATE TABLE strategy_decisions(id TEXT PRIMARY KEY)")
                adaptive.initialize(db)
                evidence.initialize(db)
            details = []
            out = replay.phase_run(
                h,
                test_phase,
                [("2024-03-28", "2024-04-01")],
                states,
                json.loads((replay.ARCHIVE / "sessions.json").read_text()),
                details,
            )
            by = {v["id"]: v for v in out["variants"]}
            self.assertIsNone(by["full"]["return_pct"])
            self.assertEqual(by["full"]["status"], "unidentified")
            self.assertIsNone(by["full"]["sharpe"])
            self.assertIsNotNone(by["spy_100"]["return_pct"])
            self.assertEqual(by["cash"]["return_pct"], 0)
            self.assertEqual(len(details[0]["decisions"][0]["rows"]), 6)
        finally:
            for db in states.values():
                db.close()

    def test_costs_cash_and_missing_not_zero(self):
        import strategy_v2 as v2

        policy = v2.POLICY
        target = replay.benchmark_target(100000, {}, 1, 100, 101, policy)
        cash_usd, held, fee_usd, slippage_usd, fills = replay.execution(
            100000, {}, target, {"SPY": 101}, policy
        )
        self.assertLessEqual(cash_usd + held["SPY"] * 101, 100000)
        self.assertAlmostEqual(100000 - cash_usd - held["SPY"] * 101, fee_usd + slippage_usd)
        self.assertGreater(fee_usd, 0)
        self.assertGreater(slippage_usd, 0)
        self.assertEqual(len(fills), 1)
        self.assertIsNone(replay.execution(1, {}, {"SPY": 5}, {"SPY": 101}, policy))

        # Empty prices, zero returns and missing probabilities have different meanings.
        self.assertIsNone(replay.metrics([], 100)["return_pct"])
        self.assertIsNone(replay.metrics([100, 100], 100)["sharpe"])
        self.assertEqual(replay.metrics([100, 100], 100)["return_pct"], 0)
        self.assertLess(replay.metrics([101, 90], 100)["max_drawdown"], 0)
        self.assertIsNone(replay.scoring([(0.02, None, 0.0, False)])["brier"])

    def test_frozen_results_match_independent_opposing_examples(self):
        spec = importlib.util.spec_from_file_location(
            "replay_example_audit", replay.ARCHIVE / "check_examples.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(
            module.verify(), json.loads((replay.ARCHIVE / "examples.json").read_text())
        )
        r = replay.report()
        test = r["phases"][-1]
        self.assertEqual(test["id"], "test")
        self.assertEqual(test["session_count"], 252)
        self.assertEqual(test["calibration"]["probability_count"], 0)
        self.assertIsNone(test["calibration"]["brier"])
        self.assertEqual(test["ablation"]["status"], "not_identifiable")
        variants = {v["id"]: v for v in test["variants"]}
        self.assertAlmostEqual(variants["full"]["return_pct"], 0)
        self.assertGreater(variants["spy_100"]["return_pct"], 0)
        self.assertGreater(variants["spy_70"]["fees"], 0)


if __name__ == "__main__":
    unittest.main()
