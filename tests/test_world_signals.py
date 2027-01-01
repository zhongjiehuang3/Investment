import copy
import datetime as dt
import sqlite3
from unittest import TestCase

import decision_sources as ds
import world_signals as w


class WorldSignalsTest(TestCase):
    def setUp(self):
        self.end = "2025-12-31"
        self.acc = "0000123456-26-000001"
        self.day = "2026-02-02"
        self.stamp = "2026-02-02T22:00:00Z"
        self.company = ["SAMP", 123456, "Issuer", "Nasdaq"]
        self.meta = {
            "cik": 123456,
            "tickers": ["SAMP"],
            "exchanges": ["Nasdaq"],
            "filings": {
                "recent": {
                    "form": ["10-K"],
                    "reportDate": [self.end],
                    "filingDate": [self.day],
                    "accessionNumber": [self.acc],
                    "primaryDocument": ["samp-20251231.htm"],
                    "acceptanceDateTime": [self.stamp],
                }
            },
        }

        def row(val, end=self.end, start=None):
            f = {"filed": self.day, "end": end, "accn": self.acc, "form": "10-K", "val": val * 1e6}
            if start:
                f["start"] = start
            return f

        self.payload = {
            "cik": 123456,
            "facts": {
                "us-gaap": {
                    k: {"units": {"USD": v}}
                    for k, v in {
                        "Revenues": [row(1000, start="2025-01-01")],
                        "CostOfRevenue": [row(600, start="2025-01-01")],
                        "GrossProfit": [row(400, start="2025-01-01")],
                        "ResearchAndDevelopmentExpense": [row(68, start="2025-01-01")],
                        "InventoryNet": [row(120, end="2024-12-31"), row(180)],
                    }.items()
                }
            },
        }

    def test_matched_sources_units_period_and_conflict(self):
        f = w.extract_facts(self.company, self.meta, self.payload, self.stamp)
        p = f["periods"][0]
        meas = w.measures(p)
        self.assertEqual(meas["inventory_days"], 91.25)
        self.assertEqual(meas["gross_margin"], 0.4)
        self.assertEqual(meas["research_intensity"], 0.068)
        self.assertEqual(p["raw"]["inventory_open"]["end"], "2024-12-31")
        self.assertEqual(p["available_at"], self.stamp)
        self.assertFalse(
            w.extract_facts(self.company, self.meta, self.payload, "2026-02-02T21:59:59Z")[
                "periods"
            ]
        )
        tag = self.payload["facts"]["us-gaap"]["InventoryNet"]["units"]["USD"]
        tag.append(dict(tag[-1], form="10-Q", val=400))
        tag.append(dict(tag[-2], accn="not-this-filing", val=100))
        self.assertEqual(
            w.measures(
                w.extract_facts(self.company, self.meta, self.payload, self.stamp)["periods"][0]
            )["inventory_days"],
            91.25,
        )
        tag.append(dict(tag[1], val=150e6))
        r = w.extract_facts(self.company, self.meta, self.payload, self.stamp)["periods"][0]
        self.assertEqual(r["gaps"]["inventory_close"], "conflict")
        self.assertIsNone(w.measures(r)["inventory_days"])
        self.payload["cik"] = 7
        self.assertEqual(
            w.extract_facts(self.company, self.meta, self.payload, self.stamp)["status"],
            "insufficient",
        )

    def test_no_zero_manufactured_and_amendment_known_date(self):
        del self.payload["facts"]["us-gaap"]["GrossProfit"]
        self.meta["filings"]["recent"]["form"].append("10-K/A")
        r = self.meta["filings"]["recent"]
        for k, v in [
            ("reportDate", self.end),
            ("filingDate", "2026-03-10"),
            ("accessionNumber", "0000123456-26-000009"),
            ("primaryDocument", "amended.htm"),
            ("acceptanceDateTime", "2026-03-10T13:00:00Z"),
        ]:
            r[k].append(v)
        f = w.extract_facts(self.company, self.meta, self.payload, "2026-03-11T20:00:00Z")
        p = f["periods"][0]
        self.assertEqual(w.measures(p)["gross_margin"], 0.4)
        self.assertIsNone(w.measures(dict(p, raw={}))["inventory_days"])
        self.assertEqual(w.annual_rows(f, w._time("2026-03-11T20:00:00Z"))[0]["status"], "conflict")
        self.assertFalse(
            w.extract_facts(self.company, dict(self.meta, cik=6), self.payload, self.stamp)[
                "periods"
            ]
        )

    def test_real_inventory_metadata_and_incremental_counterexample(self):
        s = w.load_seed()
        summary = w.retrospective(s)
        self.assertEqual(summary, s["retrospective"])
        g = {x["kind"]: x for x in summary["groups"]}
        nv = next(p for p in s["members"]["NVDA"]["periods"] if p["end"] == "2023-01-29")
        a = nv["raw"]
        self.assertEqual(
            [a[k]["value"] for k in ("inventory_open", "inventory_close", "cost")],
            [2605, 5159, 11618],
        )
        self.assertAlmostEqual((2605 + 5159) / 2 * 364 / 11618, w.measures(nv)["inventory_days"])
        self.assertEqual(nv["accession"], "0001045810-23-000017")
        for k in g:
            self.assertEqual(g[k]["confirmed"] + g[k]["refuted"], g[k]["matured"])
            self.assertTrue(
                g[k]["examples"]["refuted"]["check"]["source_url"].startswith("https://")
            )
        c = g["inventory_days"]["examples"]["refuted"]
        self.assertEqual(c["symbol"], "NVDA")
        self.assertLess(c["hypothesis"]["target"], c["hypothesis"]["baseline"])
        self.assertGreater(c["check"]["actual"], c["hypothesis"]["baseline"])
        self.assertLess(c["check"]["error_reduction"], 0)
        self.assertGreater(g["relative_price"]["signal_mae"], g["relative_price"]["baseline_mae"])
        recent = s["members"]["GTLB"]["periods"][-1]
        self.assertEqual(recent["gaps"]["inventory_close"], "missing")
        self.assertIsNone(w.measures(recent)["inventory_days"])

    def test_market_uses_strict_joint_dates_and_next_complete_session(self):
        seed = w.load_seed()
        sym = "NVDA"
        market = seed["market"]
        payload = w._market_inputs(market[sym], market["SPY"], sym)
        prices, benchmark, stock_ref, benchmark_ref = payload
        days = sorted(benchmark)
        i = 63
        end = days[i]
        formed_at = dt.datetime.combine(w._day(end), dt.time(16, 40), w.NY).astimezone(w.UTC)
        row = w.price_row(sym, payload, end, formed_at)
        relative_return = (prices[end] / prices[days[0]]) / (
            benchmark[end] / benchmark[days[0]]
        ) - 1
        self.assertAlmostEqual(relative_return, row["current"])
        self.assertIsNone(row["previous"])
        hypothesis = w.hypothesis(row, formed_at, "historical_reconstruction")
        self.assertIsNotNone(hypothesis)
        self.assertIsNone(w.price_check(hypothesis, payload, formed_at))
        checked = w.price_check(hypothesis, payload, w._time(seed["observed_at"]))
        self.assertEqual(checked["entry_day"], days[64])
        self.assertEqual(checked["period_end"], days[85])
        self.assertAlmostEqual(
            checked["actual"],
            (prices[days[85]] / prices[days[64]]) / (benchmark[days[85]] / benchmark[days[64]]) - 1,
        )
        incomplete_prices = dict(prices)
        del incomplete_prices[days[18]]
        self.assertEqual(
            w.price_row(
                sym, (incomplete_prices, benchmark, stock_ref, benchmark_ref), end, formed_at
            )["status"],
            "insufficient",
        )
        del incomplete_prices[days[74]]
        self.assertIsNone(
            w.price_check(
                hypothesis,
                (incomplete_prices, benchmark, stock_ref, benchmark_ref),
                w._time(seed["observed_at"]),
            )
        )

    def test_idempotency_frozen_graph_prior_and_scheduler(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("PRAGMA foreign_keys=ON")
        w.initialize(db)
        s = w.load_seed()
        b = ds.load_seed()
        when = w._time(s["observed_at"]) + dt.timedelta(seconds=2)
        w.prime(db, b, when)
        w.prime(db, b, when + dt.timedelta(seconds=2))
        v = w.dashboard(db, when=when)
        self.assertEqual(v["counters"]["covered_symbols"], 9)
        self.assertEqual(v["counters"]["observations"], 27)
        self.assertGreater(v["counters"]["pending"], 0)
        self.assertEqual(v["checks"], [])
        idea = v["hypotheses"][0]
        f = w.detail(db, idea["id"])
        self.assertEqual(f["hypothesis"]["formed_at"], w._iso(when))
        self.assertEqual(f["observation"]["symbol"], idea["symbol"])
        self.assertTrue(v["graph"]["edges"])
        self.assertEqual(f["hypothesis"]["decision_effect"], "shadow")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE world_hypotheses SET payload=? WHERE id=?", ("{}", idea["id"]))
        later = when + dt.timedelta(days=31)
        due = w.due_symbols(db, later, 1)
        self.assertEqual(len(due), 1)
        w.mark_attempts(db, due, later)
        self.assertNotIn(due[0], w.due_symbols(db, later, 3))
        self.assertEqual(
            w.record(db, dict(b, observation_mode="historical_reconstruction"), when)["state"],
            "insufficient",
        )
        self.assertIsNone(w.detail(db, "bad/id"))

    def test_true_forward_annual_check_requires_next_published_filing(self):
        seed = w.load_seed()
        f = seed["members"]["NVDA"]
        rows = w.annual_rows(f, w._time("2023-03-09T20:00:00Z"))
        row = next(
            x for x in rows if x["kind"] == "inventory_days" and x["period_end"] == "2023-01-29"
        )
        self.assertIsNone(w.hypothesis(row, w._time("2023-03-09T20:00:00Z")))
        row = dict(row, observed_at="2023-03-09T20:00:00Z")
        h = w.hypothesis(row, w._time("2023-03-09T20:00:00Z"))
        self.assertEqual(h["direction"], "down")
        self.assertIsNone(w.annual_check(h, f["periods"], w._time("2024-01-30T21:01:00Z")))
        actual = w.annual_check(h, f["periods"], w._time(seed["observed_at"]))
        self.assertEqual(actual["state"], "refuted")
        self.assertAlmostEqual(actual["actual"], 44301 / 60922, places=2)

    def test_recent_filing_notice_and_missing_new_annual_are_not_overwritten(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        w.initialize(db)
        seed = w.load_seed()
        b = ds.load_seed()
        seen = w._time(seed["observed_at"]) + dt.timedelta(seconds=1)
        w.record(db, b, seen)
        w.prime(db, b, seen)
        view = w.dashboard(db, "NVDA", seen)
        inv = next(r for r in view["rows"] if r["kind"] == "inventory_days")
        self.assertEqual(inv["period_end"], "2026-01-25")
        self.assertEqual(
            [(r["role"], r["period_end"]) for r in inv["newer_sources"]],
            [("newer_periodic_filing", "2026-07-26"), ("newer_results_notice", "2026-10-25")],
        )
        self.assertIn("2026-11-17", inv["freshness_note"])
        ag = next(r for r in w.dashboard(db, "A", seen)["rows"] if r["kind"] == "inventory_days")
        self.assertIsNone(ag["newer_sources"][-1]["period_end"])
        self.assertIn("财务期末尚未", ag["freshness_note"])
        self.assertEqual(view["counters"]["observations"], 3)
        facts = copy.deepcopy(seed["members"]["NVDA"])
        p = facts["periods"][-1]
        del p["raw"]["inventory_close"]
        p["gaps"]["inventory_close"] = "missing"
        local = dict(symbol="NVDA", cik=1045810, world_facts=facts)
        newer = {"assets": {"NVDA": local}, "collected_at": w._iso(seen), "benchmark": {}}
        refreshed = seen + dt.timedelta(minutes=1)
        w.record(db, newer, refreshed)
        latest = next(
            r for r in w.dashboard(db, "NVDA", refreshed)["rows"] if r["kind"] == "inventory_days"
        )
        self.assertEqual(latest["status"], "insufficient")
        self.assertIsNone(latest["current"])
        self.assertEqual(latest["newer_sources"], inv["newer_sources"])
        self.assertEqual(w.dashboard(db, "NVDA", refreshed)["counters"]["current_observations"], 3)
        foreign = dict(
            b["assets"]["NVDA"]["recent_results_notice"],
            source_url="https://untrusted.invalid/issuer.htm",
        )
        self.assertIsNone(
            w._filing_context(
                dict(local, recent_results_notice=foreign), "recent_results_notice", seen
            )
        )

    def test_graph_identifies_sources_and_does_not_treat_its_prediction_as_an_observation(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        w.initialize(db)
        seed = w.load_seed()
        now = w._time(seed["observed_at"]) + dt.timedelta(seconds=2)
        w.prime(db, ds.load_seed(), now)
        result = w.dashboard(db, "NVDA", now)
        graph = result["graph"]
        nodes = {x["id"]: x for x in graph["nodes"]}
        self.assertEqual({p["kind"] for p in graph["paths"]}, set(w.RULES))
        for path in graph["paths"]:
            edges = [x for x in graph["edges"] if x["path_id"] == path["id"]]
            self.assertEqual(len(edges), 3)
            self.assertEqual(edges[-1]["evidence"], [])
            self.assertIsNone(nodes[edges[-1]["to"]]["source_url"])
            inputs = edges[0]["evidence"]
            self.assertEqual(len(inputs), 2)
            self.assertEqual({e["role"] for e in inputs}, {"observed_input"})
            self.assertEqual(len({e["source_group"] for e in inputs}), 1)
            self.assertTrue(all(e["period_end"] in e["text"] for e in inputs))
            for idea in result["hypotheses"]:
                self.assertFalse(any(idea["claim"] in e["text"] for e in inputs))
        docs = nodes["issuer-NVDA"]["evidence"]
        self.assertEqual(len(set(e["source_url"] for e in docs)), len(docs))
        self.assertEqual({e["source_group"] for e in docs}, {"issuer:1045810", "vendor:yahoo"})

    def test_future_receipt_and_seed_do_not_create_retrospective_forward_claim(self):
        _seed = w.load_seed()
        bundle = ds.load_seed()
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        w.initialize(db)
        self.assertEqual(
            w.prime(db, bundle, w._time(bundle["collected_at"]) - dt.timedelta(seconds=1))["state"],
            "insufficient",
        )
        self.assertEqual(w.dashboard(db)["counters"]["hypotheses"], 0)

    def test_annual_claim_remains_frozen_when_next_period_arrives_and_conflicts_are_exposed(self):
        seed = w.load_seed()
        original = seed["members"]["NVDA"]
        first = "2023-03-09T20:00:00Z"
        second = "2024-03-20T20:00:00Z"

        def edition(at):
            facts = copy.deepcopy(original)
            facts["observed_at"] = at
            facts["periods"] = [p for p in facts["periods"] if p["available_at"] <= at]
            for period in facts["periods"]:
                period["observed_at"] = at
            return {
                "collected_at": at,
                "assets": {"NVDA": {"symbol": "NVDA", "cik": 1045810, "world_facts": facts}},
                "benchmark": {},
            }

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        w.initialize(db)
        w.record(db, edition(first), w._time(first))
        before = w.dashboard(db, "NVDA", w._time(first))
        h = next(i for i in before["hypotheses"] if i["kind"] == "inventory_days")
        self.assertEqual(h["state"], "pending")
        frozen = w.detail(db, h["id"])["hypothesis"]
        w.record(db, edition(second), w._time(second))
        after = w.detail(db, h["id"])
        self.assertEqual(after["hypothesis"], frozen)
        self.assertEqual(after["check"]["state"], "refuted")
        graph = w.dashboard(db, "NVDA", w._time(second))["graph"]
        edges = [e for e in graph["edges"] if e["hypothesis_id"] == h["id"]]
        self.assertEqual(
            [e["period_end"] for e in edges[0]["evidence"]], ["2022-01-30", "2023-01-29"]
        )
        self.assertEqual(edges[-1]["evidence"][0]["period_end"], "2024-01-28")
        self.assertEqual(edges[-1]["evidence"][0]["role"], "later_observation")
        conflict = edition(second)
        p = conflict["assets"]["NVDA"]["world_facts"]["periods"][-1]
        p["raw"]["inventory_close"]["value"] *= 2
        w.record(db, conflict, w._time(second) + dt.timedelta(hours=1))
        v = w.dashboard(db, "NVDA")
        self.assertEqual(
            next(r for r in v["rows"] if r["kind"] == "inventory_days")["status"], "conflict"
        )
        wrong = edition(second)
        p = wrong["assets"]["NVDA"]["world_facts"]["periods"][-1]
        p["source_url"] = "https://untrusted.invalid/fake.htm"
        self.assertFalse(w._valid_period(p, "NVDA", 1045810))
