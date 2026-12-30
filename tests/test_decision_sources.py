import datetime as dt
from unittest import TestCase, main
from unittest.mock import patch

import decision_sources as ds


class DecisionDataTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = ds._load("decision_seed_v1.json")

    def test_seed_real_sources_periods_and_missingness(self):
        b = self.b
        self.assertGreater(b["universe"]["total"], 1000)
        self.assertEqual(len(b["universe"]["screened"]), 7)
        self.assertEqual(b["universe"]["request_count"] <= b["universe"]["request_cap"], True)
        self.assertEqual(b["assets"]["AAPL"]["years"][-1]["available_at"], "2026-11-03T13:05:15Z")
        self.assertEqual(b["assets"]["AAPL"]["years"][-1]["debt"], 80111)
        self.assertAlmostEqual(b["assets"]["MSFT"]["years"][-1]["cash"], 20935)
        self.assertAlmostEqual(b["assets"]["GOOGL"]["years"][-1]["ebit"], 129039)
        self.assertAlmostEqual(b["assets"]["NVDA"]["years"][-1]["securities"], 51951)
        for a in b["assets"].values():
            self.assertGreaterEqual(len(a["years"]), 4)
            self.assertGreater(len(a["bars"]), 1000)
            self.assertTrue(all(len(bar) == 5 for bar in a["bars"]))
            for y in a["years"]:
                self.assertTrue(y["url"].startswith("https://www.sec.gov/Archives/edgar/data/"))
                self.assertLess(y["end"], y["available_at"][:10])
                self.assertEqual([k for k in ds.DATA_KEYS if y[k] is None], y["missing"])
        self.assertGreater(len(b["benchmark"]["bars"]), 1000)

    def test_origin_timing_ignores_quarters_amendments_and_future(self):
        filing = dict(accession="0000000001-25-000001", filed_at="2025-03-01", end="2024-12-31")
        stem = {
            "form": "10-K",
            "accn": filing["accession"],
            "filed": filing["filed_at"],
            "end": filing["end"],
            "start": "2024-01-01",
            "val": 421000000,
        }
        facts = {
            "Revenues": {
                "units": {
                    "USD": [
                        dict(stem, start="2024-10-01", val=500),
                        dict(stem, accn="0000000001-26-000001", val=800),
                        dict(stem, form="10-K/A", val=221),
                        stem,
                    ]
                }
            }
        }
        self.assertEqual(ds._fact_values(facts, filing, "Revenues", flow=True)[0], 421)
        row = ds._year(facts, filing, "ABC")
        self.assertIsNone(row["debt"])
        self.assertIsNone(row["securities"])
        self.assertIsNone(row["shares"])
        facts["Revenues"]["units"]["USD"].append(dict(stem, val=900))
        self.assertIsNone(ds._fact_values(facts, filing, "Revenues", flow=True))

    def test_conservative_unknown_time_and_exact_acceptance(self):
        record = {
            "form": ["10-K"],
            "accessionNumber": ["0000000001-25-000001"],
            "reportDate": ["2024-12-31"],
            "filingDate": ["2025-02-24"],
            "primaryDocument": ["d.htm"],
        }
        self.assertEqual(ds._filings_from(record, 1, "2025-02-24T23:59:59Z"), [])
        self.assertEqual(
            ds._filings_from(record, 1, "2025-03-01T00:00:00Z")[0]["available_at"],
            "2025-02-25T05:00:00Z",
        )
        record["acceptanceDateTime"] = ["2025-02-24T21:14:29.000Z"]
        self.assertEqual(ds._filings_from(record, 1, "2025-02-24T21:14:28Z"), [])
        self.assertEqual(
            ds._filings_from(record, 1, "2025-02-24T21:14:29Z")[0]["availability_basis"],
            "SEC 接受时间",
        )

    def test_rotation_pins_and_symbol_deduplication(self):
        saved = ds._load("decision_universe.json")
        relevant = [row[0] for row in saved["rows"] if row[0] not in ds.CORE]
        first, rotation, pins, missing = ds._watchlist(saved, {}, relevant[4:16] + ["../INVALID"])
        self.assertEqual(len(pins), 10)
        self.assertEqual(len(missing), 3)
        self.assertTrue(set(ds.CORE).issubset(row[0] for row in first))
        second, next_rotation, _, _ = ds._watchlist(
            saved, {"universe": {"rotation_after": rotation[-1]}}, pins
        )
        self.assertFalse(set(rotation) & set(next_rotation))
        self.assertEqual(len({x[1] for x in second}), len(second))

    def test_split_price_volume_and_complete_sessions(self):
        def stamp(day):
            return dt.datetime.fromisoformat(day + "T14:00:00+00:00").timestamp()

        data = {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "symbol": "TEST",
                            "currency": "USD",
                            "exchangeTimezoneName": "America/New_York",
                        },
                        "timestamp": [stamp(d) for d in ("2026-03-04", "2026-03-05", "2026-03-06")],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [47.5, 50.75, None],
                                    "close": [50, 51, 52],
                                    "volume": [200, 220, None],
                                }
                            ]
                        },
                        "events": {
                            "splits": {
                                "s": {"date": stamp("2026-03-05"), "numerator": 2, "denominator": 1}
                            }
                        },
                    }
                ]
            }
        }

        class Feed:
            def read(self, _url):
                return data

        self.assertEqual(
            ds._market(Feed(), "TEST", "2026-03-06T15:00:00Z"),
            [["2026-03-04", 100, 50, 100, 1], ["2026-03-05", 51, 51, 220, 2]],
        )
        self.assertIsNone(ds._market(Feed(), "TEST", "2026-03-07T15:00:00Z")[-1][3])
        self.assertEqual(
            ds._market_data(Feed(), "TEST", "2026-03-07T15:00:00Z")[1],
            [["2026-03-04", 47.5], ["2026-03-05", 50.75]],
        )
        data["chart"]["result"][0]["indicators"]["quote"][0]["open"] = [12]
        self.assertEqual(ds._market_data(Feed(), "TEST", "2026-03-07T15:00:00Z")[1], [])
        with self.assertRaises(ValueError):
            ds.SourceClient().read("https://127.0.0.1/")

    def test_failure_preserves_data_and_marks_stale(self):
        old = self.b["assets"]["MSFT"]
        with (
            patch.object(ds, "_financials", side_effect=ds.Unavailable("source failure")),
            patch.object(ds, "_market_data", side_effect=ds.Unavailable("source failure")),
        ):
            r = ds._asset(
                None, ("MSFT", 789019, "MICROSOFT CORP", "Nasdaq"), old, "2027-01-01T00:00:00Z"
            )
        self.assertTrue(r["stale"])
        self.assertEqual(r["years"], old["years"])
        self.assertEqual(r["bars"], old["bars"])
        self.assertEqual(r["prices_checked_at"], old["prices_checked_at"])
        self.assertEqual(len(r["warnings"]), 2)


if __name__ == "__main__":
    main()
