import hashlib
import unittest
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile
from decimal import Decimal
from urllib.request import Request
from xml.etree import ElementTree as ET

import research_sources as sec


class FinancialSourcesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = sec.load_apple()

    def test_published_nearest_annual_report(self):
        row = next(r for r in self.dataset["years"] if r["year"] == 2026)
        self.assertEqual(
            (row["start"], row["end"], row["filed_at"]), ("2025-09-28", "2026-09-26", "2026-11-03")
        )
        self.assertEqual(row["values"]["revenue"], 478834)
        self.assertEqual(row["values"]["services_gross_profit"], 93943)
        self.assertEqual(row["values"]["fcf"], 136056)
        self.assertEqual(row["values"]["debt"], 80111)
        self.assertEqual(row["values"]["marketable_securities"], 100630)
        self.assertEqual(row["values"]["shares"], 14532.259)
        self.assertNotEqual(row["values"]["shares"], row["values"]["diluted_average_shares"])
        self.assertEqual(self.dataset["definitions"]["shares"]["unit"], "百万股")

    def test_each_value_links_to_its_original_annual_report(self):
        for row in self.dataset["years"]:
            reported = row["values"]
            self.assertEqual(set(reported), set(self.dataset["definitions"]))
            self.assertEqual(set(reported), set(row["provenance"]))
            source = self.dataset["sources"][row["source_id"]]
            self.assertRegex(source["sha256"], r"^[a-f0-9]{64}$")
            for key, meta in row["provenance"].items():
                self.assertTrue(meta["url"].startswith(source["url"]))
                self.assertTrue(meta["locator"])
                if key in sec.FIELDS:
                    self.assertIn("#", meta["url"])
            self.assertEqual(
                reported["services_revenue"] + reported["products_revenue"], reported["revenue"]
            )
            self.assertEqual(reported["operating_cashflow"] - reported["capex"], reported["fcf"])

    def test_hypotheses_and_map_keep_conditions_and_opposing_sources(self):
        source_ids = self.dataset["sources"]
        graph = self.dataset["graph"]
        ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            self.assertIn(edge["from"], ids)
            self.assertIn(edge["to"], ids)
        for item in [*graph["nodes"], *graph["edges"], *self.dataset["hypotheses"]]:
            for side in ("evidence", "counterevidence"):
                self.assertTrue(item[side])
                for evidence in item[side]:
                    self.assertIn(evidence["source_id"], source_ids)
                    self.assertTrue(evidence["text"])
            self.assertTrue(item.get("condition") or item.get("invalidation"))

    def test_companyfacts_does_not_mix_quarters_restatements_and_dates(self):
        filing = {"end": "2026-09-26", "accession": "A", "filed": "2026-11-03"}
        annual = {
            "start": "2025-09-28",
            "end": "2026-09-26",
            "form": "10-K",
            "accn": "A",
            "filed": "2026-11-03",
            "val": 3000000,
        }
        rows = [
            annual,
            dict(annual, start="2026-06-28", val=2900000),
            dict(annual, accn="B", filed="2027-11-03", val=8000000),
        ]
        facts = {"RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": rows}}}
        start, result = sec._facts_for(facts, filing)
        self.assertEqual(start, annual["start"])
        self.assertEqual(result, {"revenue": Decimal(3)})
        rows.append(dict(annual, val=3100000))
        with self.assertRaises(sec.SourceError):
            sec._facts_for(facts, filing)

    def test_missing_reported_values_never_become_zero(self):
        filing = {
            "end": "2026-09-26",
            "accession": "A",
            "filed": "2026-11-03",
            "url": "https://www.sec.gov/",
        }
        reported = {
            "revenue": Decimal(10),
            "operating_cashflow": Decimal(1),
            "commercial_paper": Decimal(0),
        }
        row = sec._build_year(
            filing, "2025-09-28", reported, {}, None, None, "2026-12-02T00:00:00Z"
        )
        self.assertIsNone(row["values"]["fcf"])
        self.assertIsNone(row["values"]["debt"])
        self.assertEqual(row["values"]["commercial_paper"], 0)
        with self.assertRaises(sec.SourceError):
            sec._build_year(
                filing, "2025-09-28", reported, {"revenue": (Decimal(11), "f-1")}, None, None, ""
            )

    def test_cached_segment_requires_the_exact_accession(self):
        filing = {
            "end": "2026-09-26",
            "accession": "A",
            "filed": "2026-11-03",
            "url": "https://www.sec.gov/",
        }
        cached = {
            "values": {"services_revenue": 4},
            "provenance": {
                "services_revenue": {
                    "url": "https://www.sec.gov/#f-1",
                    "source_id": "apple-10k-2026",
                    "retrieved_at": "older",
                }
            },
        }
        args = (filing, "2025-09-28", {"revenue": Decimal(10)}, {}, cached)
        result = sec._build_year(*args, {"accession": "A"}, "now")
        self.assertEqual(result["values"]["services_revenue"], 4)
        self.assertEqual(result["provenance"]["services_revenue"]["retrieved_at"], "older")
        changed = sec._build_year(*args, {"accession": "B"}, "now")
        self.assertIsNone(changed["values"]["services_revenue"])

    def test_nil_zero_dash_and_numeric_scaling(self):
        self.assertIsNone(sec._inline_number(ET.fromstring("<f/>")))
        self.assertEqual(sec._inline_number(ET.fromstring('<f format="ixt:fixed-zero">—</f>')), 0)
        self.assertEqual(
            sec._inline_number(ET.fromstring('<f scale="3" sign="-">14,500</f>')), -14500000
        )
        self.assertIsNone(sec._inline_number(ET.fromstring("<f>—</f>")))

    def test_ir_fallback_checks_pinned_accession_period_and_amount(self):
        filing = {"accession": "0000320193-26-000026", "end": "2026-09-26"}
        xml = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:dei="http://xbrl.sec.gov/dei/2026"
                xmlns:gaap="http://fasb.org/us-gaap/2026"><context id="c-1"><entity>
                <identifier>0000320193</identifier></entity><period><startDate>2025-09-28</startDate>
                <endDate>2026-09-26</endDate></period></context><unit id="usd"><measure>iso4217:USD</measure></unit>
                <dei:DocumentType>10-K</dei:DocumentType><dei:DocumentPeriodEndDate>2026-09-26</dei:DocumentPeriodEndDate>
                <dei:EntityCentralIndexKey>0000320193</dei:EntityCentralIndexKey>
                <gaap:RevenueFromContractWithCustomerExcludingAssessedTax id="f-1" contextRef="c-1" unitRef="usd">
                478834000000</gaap:RevenueFromContractWithCustomerExcludingAssessedTax></xbrl>"""
        bundle = BytesIO()
        with ZipFile(bundle, "w") as archive:
            archive.writestr("aapl-20260926_htm.xml", xml)
        digest = hashlib.sha256(xml).hexdigest()
        with (
            patch.object(sec, "_fetch", return_value=bundle.getvalue()),
            patch.dict(sec.IR_MIRRORS, {filing["accession"]: ("verified", "bundle", digest)}),
        ):
            facts, metadata = sec._ir_instance(None, filing, "2025-09-28")
            self.assertEqual(facts["revenue"], (Decimal(478834), "f-1"))
            self.assertEqual(metadata["instance_sha256"], digest)
            with self.assertRaises(sec.SourceError):
                sec._ir_instance(None, dict(filing, end="2025-09-27"), "2024-09-29")
        with patch.object(sec, "_fetch", return_value=bundle.getvalue()):
            with self.assertRaises(sec.SourceError):
                sec._ir_instance(None, filing, "2025-09-28")

    def test_network_targets_fixed_and_redirects_refused(self):
        for url in [
            "http://127.0.0.1/",
            "https://www.sec.gov.evil.test/file",
            sec.ARCHIVE + "000032019326000026/../../secrets",
            sec.FILINGS_URL + "?redirect=1",
        ]:
            with self.assertRaises(ValueError):
                sec._fetch(None, url)
        with self.assertRaises(sec.Unavailable):
            sec._NoRedirect().redirect_request(
                Request(sec.FILINGS_URL), None, 302, "", {}, sec.FACTS_URL
            )


if __name__ == "__main__":
    unittest.main()
