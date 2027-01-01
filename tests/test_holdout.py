import copy
from decimal import Decimal
import hashlib
import gzip
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "archives/holdout_2025"


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class HoldoutAudit(unittest.TestCase):
    def test_registered_before_sources_and_original_outputs_immutable(self):
        launcher = module("registered_holdout_launch", ARCHIVE / "run.py")
        p = launcher.registered()
        source = json.loads((ARCHIVE / "sources/manifest.json").read_bytes())
        self.assertLess(p["registered_at"], source["started_at"])
        self.assertEqual(
            hashlib.sha256((ROOT / "data/strategy_replay_v2.json").read_bytes()).hexdigest(),
            "aef58a505b14baa793926bb6c10c1637acfbb31b0f0caa3eca87f0f48c2885dc",
        )
        self.assertEqual(p["cohorts"]["feb_2024"], ["AMZN", "WBA"])
        self.assertEqual(p["members"][-1]["symbol"], "DOW")
        self.assertTrue(all(r["announced"] < p["phases"][0]["start"] for r in p["releases"]))

    def test_future_changes_leave_observed_bundle_and_forecasts_intact(self):
        launcher = module("registered_holdout_time", ARCHIVE / "run.py")
        code = """
import copy
import study, strategy_v2 as v

h = study.Holdout()
day = "2025-06-30"
stamp = study.r.iso(study.r.time_at(day))
old = h.bundle(day)
old_input = v.research(old, study.r.time_at(day), {})[1]

# Change only prices and disclosures beyond the decision cutoff.
for rows in h.markets.values():
    for r in rows:
        if r[0] > day:
            r[1] = 0.01
            r[2] = 0.02
            r[4] = 7
for s in h.documents.values():
    for y in s["years"]:
        if y["available_at"] > stamp:
            y["revenue"] = -1200
    for row in s["measurements"] + s["events"]:
        if row["available_at"] > stamp:
            row["current"] = 99988877

cur = h.bundle(day)
assert cur == old and v.research(cur, study.r.time_at(day), {})[1] == old_input
assert all(b[0] <= day for a in cur["assets"].values() for b in a["bars"])
assert all(
    row["observed_at"] <= stamp and row["available_at"] <= stamp for row in cur["measurements"]
)
assert h.bundle("2026-06-30")["assets"]["XOM"]["cik"] == 34088
assert h.bundle("2026-07-31")["assets"]["XOM"]["cik"] == 2115436
"""
        with launcher.sealed() as tmp:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ARCHIVE), str(tmp))))
            subprocess.run([sys.executable, "-B", "-c", code], cwd=tmp, env=env, check=True)

    def test_independent_paths_disclosures_and_realized_labels(self):
        audit = module("registered_holdout_check", ARCHIVE / "check.py")
        self.assertEqual(audit.audit(), json.loads((ARCHIVE / "independent.json").read_bytes()))
        sample = {
            "decisions": [
                {
                    "variant": "full",
                    "as_of": "2024-12-31",
                    "rows": [
                        {
                            "symbol": "A",
                            "label": {
                                "status": "observed",
                                "entry": "2025-01-02",
                                "target": "2025-01-02",
                                "gross_excess": 0.0013,
                                "success": False,
                            },
                        }
                    ],
                }
            ]
        }
        dates = ["2025-01-02"]
        d = dates[0]
        markets = {"A": {d: [d, 100, 100.13, 1, 1]}, "SPY": {d: [d, 100, 100, 1, 1]}}
        self.assertEqual(
            audit.verify_labels(sample, markets, dates, 1, Decimal("0.0013")), {"observed": 1}
        )
        altered = copy.deepcopy(sample)
        altered["decisions"][0]["rows"][0]["label"]["success"] = True
        with self.assertRaises(AssertionError):
            audit.verify_labels(altered, markets, dates, 1, Decimal("0.0013"))

    def test_inactive_unknown_and_zero_return_are_distinct(self):
        report = json.loads((ROOT / "data/holdout.json").read_bytes())
        groups = {x["id"]: x for x in report["cohorts"]}
        self.assertIsNone(groups["all"]["variants"][0]["return_pct"])
        self.assertEqual(groups["all"]["status"], "unidentified")
        self.assertEqual(groups["nov_2024"]["coverage"]["missing_by_symbol"], {})
        self.assertGreater(groups["all"]["coverage"]["labels"]["delisted_before_entry"], 0)
        self.assertGreater(groups["all"]["coverage"]["labels"]["pending"], 0)
        self.assertGreater(groups["all"]["coverage"]["labels"]["unidentified"], 0)
        self.assertIsNone(report["corporate_actions"]["wba"]["right_settled_value"])
        cash = next(x for x in groups["all"]["variants"] if x["id"] == "cash")
        self.assertEqual(cash["return_pct"], 0)
        self.assertIsNone(cash["sharpe"])
        records = json.loads(gzip.decompress((ARCHIVE / "observations.json.gz").read_bytes()))
        signals = [d for d in records["all"]["decisions"] if d["variant"] == "full"]
        self.assertTrue(all(d["calibration_as_of"] == signals[0]["decision_at"] for d in signals))
        self.assertTrue(all(d["decision_at"][:10] < d["entry"] for d in signals))


if __name__ == "__main__":
    unittest.main()
