import unittest
from unittest.mock import patch

import discovery


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.inputs = {
            "cik": "0000789019",
            "name": "MICROSOFT CORP",
            "tickers": ["MSFT"],
            "exchanges": ["Nasdaq"],
            "filings": {
                "recent": {
                    "form": ["8-K", "10-Q", "10-K", "10-Q", "10-Q/A", "4"],
                    "filingDate": [
                        "2025-11-05",
                        "2025-10-27",
                        "2025-07-29",
                        "2025-04-29",
                        "2025-04-01",
                        "2025-03-01",
                    ],
                    "reportDate": [
                        "2025-11-04",
                        "2025-09-30",
                        "2025-06-30",
                        "2025-03-31",
                        "2024-12-31",
                        "",
                    ],
                    "accessionNumber": ["0001193125-25-00000" + str(i) for i in range(6)],
                    "primaryDocument": [
                        "current.htm",
                        "quarter.htm",
                        "annual.htm",
                        "quarter2.htm",
                        "amend.htm",
                        "exhibit.htm",
                    ],
                    "items": ["5.02,9.01", "", "", "", "", ""],
                }
            },
        }

    def test_exact_ticker_and_conservative_names(self):
        for query in ("msft", "Microsoft", "Microsoft Corporation", "$MSFT"):
            match, _ = discovery._resolve(query, discovery.FALLBACK)
            self.assertEqual(match[2], "MSFT")
        self.assertIsNone(discovery._resolve("Alphabet", discovery.FALLBACK)[0])
        self.assertIn("GOOG", discovery._resolve("Alphabet", discovery.FALLBACK)[1])
        self.assertEqual(discovery._resolve("BRK.B", discovery.FALLBACK)[0][2], "BRK-B")
        self.assertIsNone(discovery._resolve("AI", discovery.FALLBACK)[0])

    def test_discovery_returns_dated_original_sources_and_separates_form_types(self):
        with (
            patch.object(discovery, "_directory", return_value=discovery.FALLBACK),
            patch.object(discovery, "_json_source", return_value=self.inputs) as source,
        ):
            result = discovery.discover("Microsoft")
        source.assert_called_once_with("https://data.sec.gov/submissions/CIK0000789019.json")
        self.assertEqual(result["symbol"], "MSFT")
        self.assertEqual(
            [i["date"] for i in result["items"]],
            ["2025-11-05", "2025-10-27", "2025-07-29", "2025-04-29"],
        )
        self.assertIn("董事或高管", result["items"][0]["detail"])
        self.assertTrue(all("待人工核验" in r["detail"] for r in result["items"]))
        self.assertTrue(result["items"][0]["url"].endswith("/000119312525000000/current.htm"))

    def test_unsupported_and_ambiguous_queries_do_not_fetch_filing_documents(self):
        with (
            patch.object(discovery, "_directory", return_value=discovery.FALLBACK),
            patch.object(discovery, "_json_source") as source,
        ):
            for query in (
                "Alphabet",
                "Unlisted Sample",
                "https://example.org",
                "http://127.0.0.1",
                "",
                "研究主题",
            ):
                self.assertEqual(discovery.discover(query)["items"], [])
        source.assert_not_called()

    def test_unsafe_documents_and_identity_mismatch(self):
        for filename in [
            "../secret.htm",
            "https://bad.test/x.htm",
            "foo%2fbar.htm",
            "fee.htm?x",
            "x.js",
        ]:
            self.assertIsNone(discovery._document_url(789019, "0001193125-25-000000", filename))
        self.assertIsNone(discovery._document_url("1/../../", "0001193125-25-000000", "q.htm"))
        with self.assertRaises(ValueError):
            discovery._json_source("https://data.sec.gov/submissions/CIK0000789019.json?target=x")
        with (
            patch.object(discovery, "_directory", return_value=discovery.FALLBACK),
            patch.object(
                discovery, "_json_source", return_value=dict(self.inputs, cik="0000320193")
            ),
        ):
            with self.assertRaises(discovery.SourceError):
                discovery.discover("MSFT")

    def test_directory_blocked_never_invents_an_empty_result(self):
        with (
            patch.object(
                discovery, "_directory", side_effect=discovery.Unavailable("HTTP 403", 403)
            ),
            patch.object(discovery, "_json_source", return_value=self.inputs),
        ):
            self.assertTrue(discovery.discover("MSFT")["items"])
            with self.assertRaises(discovery.Unavailable):
                discovery.discover("Unlisted Sample")
            with self.assertRaises(discovery.Unavailable):
                discovery.discover("Taiwan")
        with (
            patch.object(discovery, "_directory", return_value=discovery.FALLBACK),
            patch.object(discovery, "_json_source", side_effect=discovery.Unavailable("network")),
        ):
            with self.assertRaises(discovery.Unavailable):
                discovery.discover("MSFT")

    def test_stale_ticker_and_inconsistent_metadata(self):
        with (
            patch.object(discovery, "_directory", return_value=discovery.FALLBACK),
            patch.object(
                discovery, "_json_source", return_value=dict(self.inputs, tickers=["OLDX"])
            ),
        ):
            self.assertFalse(discovery.discover("MSFT")["items"])
        self.inputs["filings"]["recent"]["form"].pop()
        with self.assertRaises(discovery.SourceError):
            discovery._items(self.inputs, 789019, "MSFT")


if __name__ == "__main__":
    unittest.main()
