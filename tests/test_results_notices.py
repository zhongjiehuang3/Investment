from unittest import TestCase
from unittest.mock import patch

import decision_sources as ds
import opportunity_sources as op


class SecResultsNoticeTests(TestCase):
    def setUp(self):
        self.company = ["ABC", 12345, "Example", "Nasdaq"]
        self.now = "2026-11-21T23:05:00Z"
        self.meta = {
            "cik": 12345,
            "tickers": ["ABC"],
            "exchanges": ["Nasdaq"],
            "filings": {
                "files": [],
                "recent": {
                    k: []
                    for k in (
                        "form",
                        "accessionNumber",
                        "items",
                        "filingDate",
                        "reportDate",
                        "acceptanceDateTime",
                        "primaryDocument",
                    )
                },
            },
        }
        self.ac = "0000012345-26-000010"
        self.norm = {
            "accession": "0000012345-26-000006",
            "symbol": "ABC",
            "cik": 12345,
            "form": "10-Q",
            "period_end": "2026-07-31",
            "filed_at": "2026-08-20",
            "available_at": "2026-08-20T20:30:00Z",
            "observed_at": "2026-08-21T01:00:00Z",
        }

    def add(
        self,
        accession=None,
        items="2.02,9.01",
        form="8-K",
        filed="2026-11-20",
        event=None,
        accepted="2026-11-20T21:16:00Z",
        doc="abc-release.htm",
    ):
        row = dict(
            form=form,
            accessionNumber=accession or self.ac,
            items=items,
            filingDate=filed,
            reportDate=event or filed,
            acceptanceDateTime=accepted,
            primaryDocument=doc,
        )
        for k, v in row.items():
            self.meta["filings"]["recent"][k].append(v)

    def base_notices(self):
        return op.issuer_results_notices(self.company, self.meta, self.now)

    def test_later_8k_blocks_without_estimating_its_period_or_figures(self):
        self.add()
        self.add(accession="0000012345-26-000002", items="12.02,9.01")
        self.add(accession="0000012345-26-000013", form="8-K", items="5.02")
        self.add(form="6-K")
        notices = self.base_notices()
        self.assertEqual(len(notices), 1)
        active = op.pending_results_notice(notices, self.norm, self.now)
        self.assertEqual(active["comparison"], "newer_results_period_unconfirmed")
        self.assertIsNone(active["period_end"])
        self.assertFalse(active["supplies_normalized_numbers"])
        self.assertEqual(active["event_date"], "2026-11-20")
        self.assertIsNone(op.pending_results_notice(notices, self.norm, "2026-11-20T23:00:00Z"))

    def test_known_same_session_and_cross_midnight_ny_simple_reconciliation(self):
        self.add()
        original = self.base_notices()[0]
        normalized = dict(
            self.norm,
            period_end="2026-10-31",
            available_at="2026-11-21T00:10:00Z",
            observed_at=self.now,
        )
        self.assertIsNone(op.pending_results_notice([original], normalized, self.now))
        known = dict(original, period_end="2026-10-31", available_at="2026-11-21T00:11:00Z")
        self.assertIsNone(op.pending_results_notice([known], normalized, self.now))
        unknown = dict(known, period_end=None)
        self.assertEqual(
            op.pending_results_notice([unknown], normalized, self.now)["comparison"],
            "same_day_period_unconfirmed",
        )
        amendment = dict(known, form="8-K/A")
        self.assertEqual(
            op.pending_results_notice([amendment], normalized, self.now)["comparison"],
            "subsequent_update_to_reported_period",
        )
        self.assertEqual(
            op.pending_results_notice(
                [dict(original, period_end="2026-10-31")],
                dict(normalized, period_end="2026-07-31"),
                self.now,
            )["comparison"],
            "newer_fiscal_period",
        )

    def test_future_fallback_conflict_and_invalid_origin_do_not_grant_coverage(self):
        self.add(accepted="2026-11-22T21:16:00Z", filed="2026-11-22")
        self.assertFalse(self.base_notices())
        self.setUp()
        self.add(accepted="")
        n = self.base_notices()[0]
        self.assertIsNone(n["published_at"])
        self.assertEqual(n["available_at"], "2026-11-21T05:00:00Z")
        self.add(accepted="", doc="other.htm")
        idx = op.results_notice_index(self.company, self.meta, self.now)
        self.assertFalse(idx["notices"])
        self.assertEqual(op.results_notice_coverage(idx, self.norm), "partial")
        self.setUp()
        self.add(doc="http://127.0.0.1/private")
        idx = op.results_notice_index(self.company, self.meta, self.now)
        self.assertFalse(idx["notices"])
        self.assertEqual(op.results_notice_coverage(idx, self.norm), "partial")
        self.meta["cik"] = 400
        self.assertEqual(
            op.results_notice_index(self.company, self.meta, self.now)["status"], "unavailable"
        )

    def test_missing_items_and_truncated_history_remain_unknown(self):
        self.add(items="")
        idx = op.results_notice_index(self.company, self.meta, self.now)
        self.assertEqual(op.results_notice_coverage(idx, self.norm), "partial")
        self.meta["filings"]["recent"]["items"] = []
        idx = op.results_notice_index(self.company, self.meta, self.now)
        self.assertEqual(op.results_notice_coverage(idx, self.norm), "unavailable")
        self.meta["filings"]["recent"]["items"] = ["5.02"]
        self.meta["filings"]["files"] = [{"name": "older"}]
        idx = op.results_notice_index(self.company, self.meta, self.now)
        self.assertEqual(op.results_notice_coverage(idx, self.norm), "partial")

    def test_new_notice_survives_loss_of_companyfacts_and_cannot_clear_on_outage(self):
        self.add()
        idx = op.results_notice_index(self.company, self.meta, self.now)

        def broken(_client, _company, _now, receiver):
            receiver(idx)
            raise ds.Unavailable("facts missing")

        prior = {"normalized_results_filing": self.norm}
        with (
            patch.object(ds, "_financials", side_effect=broken),
            patch.object(ds, "_market_data", return_value=([["2026-11-20", 50, 50, 100, 1]], [])),
        ):
            asset = ds._asset(None, self.company, prior, self.now)
        self.assertTrue(asset["stale"])
        self.assertEqual(asset["recent_results_notice"]["accession"], self.ac)
        self.assertEqual(asset["results_notices_checked_at"], self.now)
        with (
            patch.object(ds, "_financials", side_effect=ds.Unavailable("index down")),
            patch.object(ds, "_market_data", return_value=([["2026-11-20", 50, 50, 100, 1]], [])),
        ):
            next_asset = ds._asset(None, self.company, asset, self.now)
        self.assertIsNone(next_asset["results_notices_checked_at"])
        self.assertEqual(next_asset["recent_results_notice"]["accession"], self.ac)

    def test_official_newer_release_and_older_same_day_pairs_in_real_archive(self):
        b = ds.load_seed()
        nv = b["assets"]["NVDA"]
        n = nv["recent_results_notice"]
        self.assertEqual(n["accession"], "0001045810-26-000088")
        self.assertEqual(n["period_end"], "2026-10-25")
        self.assertEqual(n["event_date"], "2026-11-17")
        self.assertEqual(n["available_at"], "2026-11-17T21:20:51Z")
        self.assertEqual(n["prior_period_end"], "2026-07-26")
        self.assertIn("investor.nvidia.com", n["period_source_url"])
        self.assertLessEqual(n["observed_at"], b["collected_at"])
        self.assertTrue(
            all(
                a["results_notices_checked_at"]
                for a in b["assets"].values()
                if a["results_notices_coverage"] == "checked"
            )
        )
        for symbol in ("MRVL", "MSFT", "GTLB"):
            self.assertIsNone(b["assets"][symbol]["recent_results_notice"])
        self.assertIn("2.02", b["assets"]["A"]["recent_results_notice"]["item"])
