import copy
import hashlib
from pathlib import Path
from unittest import TestCase

import decision_sources as ds
import opportunity_sources as op
from research_sources import SourceError


class EventTests(TestCase):
    def setUp(self):
        self.company = ["ACME", 1234567, "Issuer", "Nasdaq"]
        self.acc = "0001234567-25-000001"
        self.now = "2025-11-06T00:00:00Z"
        self.filing = {
            "cik": self.company[1],
            "accession": self.acc,
            "form": "10-Q",
            "period_end": "2025-09-30",
            "filed_at": "2025-11-05",
        }
        recent = {
            "accessionNumber": [self.acc],
            "form": ["10-Q"],
            "reportDate": ["2025-09-30"],
            "filingDate": ["2025-11-05"],
            "primaryDocument": ["acme.htm"],
            "acceptanceDateTime": ["2025-11-05T22:19:00Z"],
        }
        self.meta = {
            "cik": "0001234567",
            "tickers": ["ACME"],
            "exchanges": ["Nasdaq"],
            "filings": {"recent": recent},
        }
        self.facts = {"cik": 1234567, "facts": {"us-gaap": {}}}
        for tag, a, b in [
            ("Revenues", 100, 150),
            ("OperatingIncomeLoss", 10, 30),
            ("GrossProfit", 25, 50),
            ("ResearchAndDevelopmentExpense", 20, 20.5),
        ]:
            self.facts["facts"]["us-gaap"][tag] = {
                "units": {
                    "USD": [
                        self.fact("2024-07-01", "2024-09-30", a),
                        self.fact("2025-07-01", "2025-09-30", b),
                    ]
                }
            }

    def fact(self, start, end, value):
        return {
            "start": start,
            "end": end,
            "val": value * 1e6,
            "form": "10-Q",
            "accn": self.acc,
            "filed": "2025-11-05",
        }

    def run_verify(self):
        return op.verify_filing(self.company, self.filing, self.meta, self.facts, self.now)

    def test_verified_threshold_and_neutral_measurement(self):
        events, audit = self.run_verify()
        self.assertEqual(audit["status"], "verified")
        self.assertEqual(len(audit["measurements"]), 3)
        self.assertEqual({v["metric"] for v in events}, {"revenue", "operating_margin"})
        r = events[0]
        self.assertEqual(r["available_at"], "2025-11-05T22:19:00Z")
        self.assertEqual(r["observed_at"], self.now)
        self.assertEqual(r["inputs"]["operating_income"]["tag"], "us-gaap:OperatingIncomeLoss")
        self.assertEqual(r["current"], 150)
        self.assertAlmostEqual(
            next(x["delta_points"] for x in events if x["metric"] == "operating_margin"),
            0.1,
        )
        self.assertEqual(
            op.latest_observation(self.company, self.meta, self.facts, self.now)["measurements"][0][
                "discovery_origin"
            ],
            "tracked_issuer_submissions",
        )

    def test_future_availability_original_issuer_and_url(self):
        self.now = "2025-11-05T22:18:59Z"
        self.assertEqual(self.run_verify()[1]["status"], "not_yet_public")
        self.now = "2025-11-07T00:00:00Z"
        self.meta["filings"]["recent"]["acceptanceDateTime"] = []
        self.assertEqual(self.run_verify()[0][0]["available_at"], "2025-11-06T05:00:00Z")
        self.filing["source_url"] = "https://127.0.0.1/private"
        self.assertEqual(self.run_verify()[1]["status"], "filing_mismatch")
        del self.filing["source_url"]
        self.facts["cik"] = 100
        self.assertEqual(self.run_verify()[1]["status"], "identity_mismatch")

    def test_conflicting_duplicates_wrong_period_other_accession_and_unit(self):
        raw = self.facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
        row = raw[-1]
        raw += [
            dict(row),
            dict(row, start="2025-01-01", val=400e6),
            dict(row, accn="0001234567-26-000002", val=999e6),
        ]
        self.assertEqual(self.run_verify()[0][0]["current"], 150)
        raw.append(dict(row, val=190e6))
        events, audit = self.run_verify()
        self.assertTrue("revenue:conflict" in audit["gaps"])
        self.assertEqual(events, [])
        self.facts["facts"]["us-gaap"]["Revenues"]["units"] = {"EUR": raw[:2]}
        self.assertEqual(self.run_verify()[0], [])

    def test_mismatch_in_quarter_lengths_and_aliases(self):
        base = self.facts["facts"]["us-gaap"]
        rv = base["Revenues"]["units"]["USD"]
        base["SalesRevenueNet"] = {"units": {"USD": [dict(rv[0]), dict(rv[1], val=151e6)]}}
        self.assertIn("revenue:conflict", self.run_verify()[1]["gaps"])
        del base["SalesRevenueNet"]
        base["OperatingIncomeLoss"]["units"]["USD"][1]["start"] = "2025-07-02"
        events, _ = self.run_verify()
        self.assertEqual([e["metric"] for e in events], ["revenue"])
        self.assertNotIn("operating_income", events[0]["inputs"])

    def test_long_delayed_report_is_preserved_for_history_only(self):
        self.now = "2026-11-06T00:00:00Z"
        self.filing["filed_at"] = "2026-11-05"
        self.meta["filings"]["recent"]["filingDate"] = ["2026-11-05"]
        self.meta["filings"]["recent"]["acceptanceDateTime"] = ["2026-11-05T22:19:00Z"]
        for metric in self.facts["facts"]["us-gaap"].values():
            for row in metric["units"]["USD"]:
                row["filed"] = "2026-11-05"
        events, audit = self.run_verify()
        self.assertEqual(events, [])
        self.assertLess(audit["measurements"][0]["valid_until"], audit["available_at"])

    def test_amendment_visible_only_after_acceptance(self):
        r = self.meta["filings"]["recent"]
        for k, v in [
            ("form", "10-Q/A"),
            ("reportDate", "2025-09-30"),
            ("filingDate", "2025-11-06"),
            ("acceptanceDateTime", "2025-11-06T20:30:00Z"),
            ("accessionNumber", "0001234567-25-000005"),
            ("primaryDocument", "amended.htm"),
        ]:
            r[k].append(v)
        self.assertEqual(self.run_verify()[1]["status"], "verified")
        self.now = "2025-11-06T20:31:00Z"
        self.assertEqual(self.run_verify()[1]["status"], "amendment_requires_review")

    def test_duplicate_and_changed_or_later_neutral_observations(self):
        _, audit = self.run_verify()
        old = audit["measurements"][0]
        new = dict(old, observed_at="2025-11-07T00:00:00Z")
        rows, events = op.merge_observations([old], [new], [], new["observed_at"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["observed_at"], old["observed_at"])
        self.assertTrue(events)
        rows, events = op.merge_observations(
            [old], [dict(new, current=249)], [], new["observed_at"]
        )
        self.assertEqual(rows[0]["verification"], "conflict")
        self.assertFalse(events)
        rows, events = op.merge_observations(
            [old],
            [],
            [
                {
                    "accession": self.acc,
                    "status": "verified",
                    "gaps": ["operating_income:conflict"],
                }
            ],
            new["observed_at"],
        )
        self.assertFalse(events)
        self.assertEqual(rows[0]["verification"], "conflict")
        newer = dict(
            new,
            id="SEC:later",
            period_end="2025-12-31",
            available_at="2026-01-20T00:00:00Z",
            observed_at="2026-01-20T17:00:00Z",
            threshold_crossed=False,
        )
        self.assertFalse(op.merge_observations([old], [newer], [], "2026-01-21T00:00:00Z")[1])
        self.assertFalse(op.merge_observations([old], [], [], "2027-01-01T00:00:00Z")[1])

    def test_index_deduplicates_refuses_exhibits_and_supplied_urls(self):
        s = {
            "form": "10-Q",
            "file_type": "10-Q",
            "sequence": 1,
            "ciks": ["0001234567"],
            "adsh": self.acc,
            "file_date": "2025-11-05",
            "period_ending": "2025-09-30",
            "display_names": ["text https://127.0.0.1 should never be followed"],
        }
        hit = {"_id": self.acc + ":acme.htm", "_source": s}
        hits = [
            hit,
            copy.deepcopy(hit),
            dict(hit, _source=dict(s, file_type="EX-99.1")),
            dict(hit, _id=self.acc + ":../other.htm"),
        ]
        raw = {"hits": {"hits": hits, "total": {"value": 4}}, "_shards": {"failed": 0}}
        directory = {"rows": [self.company]}
        filings = op.indexed_filings(raw, directory, self.now)
        self.assertEqual(len(filings), 1)
        self.assertTrue(filings[0]["source_url"].startswith("https://www.sec.gov/Archives/"))
        self.assertFalse(op.allowed_url(op.index_url(self.now) + "&foo=http://127.0.0.1"))
        self.assertFalse(op.allowed_url("https://127.0.0.1"))

        class Client:
            def __init__(self, test):
                self.requests = 0
                self.test = test

            def read(self, url):
                self.requests += 1
                if op.allowed_url(url):
                    return raw
                if url == op.SUBMISSIONS + "0001234567.json":
                    return self.test.meta
                if url == op.FACTS + "0001234567.json":
                    return self.test.facts
                raise AssertionError("unregistered url")

        result = op.collect(Client(self), directory, {}, self.now)
        self.assertEqual(result["event_selected"], ["ACME"])
        self.assertEqual(result["event_coverage"]["request_count"], 3)

        class Offline:
            requests = 0

            def read(self, url):
                self.requests += 1
                raise SourceError("offline")

        retained = op.collect(Offline(), directory, result, self.now)
        self.assertEqual(retained["event_selected"], [])
        self.assertEqual(retained["event_coverage"]["status"], "unavailable")
        self.assertEqual(retained["measurements"], result["measurements"])

    def test_real_archived_batch(self):
        seed = ds.load_seed()
        cov = seed["universe"]["event_coverage"]
        self.assertLessEqual(cov["request_count"], cov["request_limit"])
        self.assertGreater(cov["matched_filings"], cov["checked_filings"])
        self.assertEqual(cov["checked_filings"], 4)
        mrvl = next(
            x for x in seed["measurements"] if x["symbol"] == "MRVL" and x["metric"] == "revenue"
        )
        self.assertEqual((mrvl["previous"], mrvl["current"]), (2074.5, 3155.2))
        self.assertEqual(mrvl["available_at"], "2026-12-01T21:15:04Z")
        self.assertEqual(mrvl["inputs"]["operating_income"]["current"], 643.9)
        self.assertGreater(cov["tracked_verified"], 0)
        self.assertTrue(set(seed["universe"]["event_selected"]) - set(ds.CORE))
        self.assertFalse(
            seed["event_market_context"][mrvl["accession"]]["available_by_reference_open"]
        )
        pending = next(
            x for x in seed["filing_leads"] if x["review_status"] == "outside_batch_budget"
        )
        self.assertIsNone(pending["available_at"])
        self.assertEqual(seed["assets"]["MRVL"]["years"][-1]["securities"], 21.7)
        self.assertTrue(
            all(
                x["available_at"] <= x["observed_at"] <= seed["collected_at"]
                for x in seed["measurements"]
            )
        )
        for a in [seed["benchmark"], *seed["assets"].values()]:
            self.assertTrue(a["opens"])
            self.assertEqual(len({v[0] for v in a["opens"]}), len(a["opens"]))
        self.assertEqual(
            hashlib.sha256((Path(ds.DATA) / "decision_seed_v1.json").read_bytes()).hexdigest(),
            "314366bfb755e70b9366726937937cc9e2996bcb64d81a3fa1c08fc37cd5eb71",
        )
