"""Independent deterministic policy challenges. Monetary/pricing overlays are artificial, never production data."""

import copy
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import adaptive_learning as learning
import evidence_policy as evidence
import storage as st
import strategy
import strategy_engine as eng
import strategy_v2 as policy
from strategy_engine import iso

NOW = dt.datetime(2026, 12, 2, 14, 5, tzinfo=dt.timezone.utc)


def synthetic_asset():
    # Financial history used only as a shape for a mythical issuer with deliberately controlled quotes.
    base = json.loads(
        (Path(__file__).resolve().parents[1] / "data/decision_seed_v1.json").read_text()
    )
    a = base["assets"]["AAPL"]
    a.update(
        results_notices_checked_at=iso(NOW),
        symbol="FIX",
        cik=999990001,
        name="受控实验公司",
        financials_checked_at=iso(NOW),
    )
    for r in a["years"]:
        r["url"] = (
            "https://www.sec.gov/Archives/edgar/data/999990001/"
            + r["accession"].replace("-", "")
            + "/fixture.htm"
        )
    base.update(assets={"FIX": a}, events=[], measurements=[], collected_at=iso(NOW))
    # Place the valuation-only score in the ambiguous bin to test crossing, not tune any live policy.
    base_bars = a["bars"]
    low, high = 0.1, 1.0
    for _ in range(26):
        scale = (low + high) / 2
        a["bars"] = [[d, p * scale, adj * scale, vol, split] for d, p, adj, vol, split in base_bars]
        _, cs, _, _ = eng.research(base, NOW)
        if policy.anchor_score(cs[0]["raw_return"]) > 0.018:
            low = scale
        else:
            high = scale
    return base


def fact(
    end="2026-10-31",
    prior_end="2025-10-31",
    revenue=140.0,
    income=38.0,
    available="2026-12-01T21:15:00Z",
    seq=100,
):
    start = (dt.date.fromisoformat(end) - dt.timedelta(days=91)).isoformat()
    start0 = (dt.date.fromisoformat(prior_end) - dt.timedelta(days=91)).isoformat()
    accession = f"0999990001-26-{seq:06}"

    def both(tag, current, previous):
        return dict(
            tag="us-gaap:" + tag,
            current=current,
            previous=previous,
            unit="USD million",
            period_start=start,
            period_end=end,
            prior_period_start=start0,
            prior_period_end=prior_end,
        )

    return dict(
        symbol="FIX",
        id="exp" + str(seq),
        metric="revenue",
        previous=100.0,
        current=revenue,
        verification="verified",
        period_end=end,
        prior_period_end=prior_end,
        observed_at=available,
        available_at=available,
        accession=accession,
        source_url="https://www.sec.gov/Archives/edgar/data/999990001/"
        + accession.replace("-", "")
        + "/fixture.htm",
        inputs={
            "revenue": both("Revenues", revenue, 100.0),
            "operating_income": both("OperatingIncomeLoss", income, 20.0),
        },
    )


def train(db, reverse_at=None, direction_only=False):
    day = dt.date(2026, 11, 30)
    days = []
    while len(days) < 63 * 16:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day -= dt.timedelta(days=1)
    days.reverse()
    for i in range(16):
        block = days[63 * i : 63 * (i + 1)]
        opened = eng.session_at(block[0], 8, 0)
        done = eng.session_at(block[-1], 17, 0)
        reference = (dt.date.fromisoformat(block[0]) - dt.timedelta(days=1)).isoformat()
        observations = {}
        candidates = []
        for s, score, excess in [
            ("UONE", 0.04, 0.08),
            ("UTWO", 0.04, 0.08),
            ("DONE", -0.04, -0.06),
            ("DTWO", -0.04, -0.06),
            ("SPY", 0, 0),
        ]:
            terminal = (
                100.0
                if s == "SPY"
                else round(
                    100
                    * (
                        1
                        + learning.COST
                        + (excess if reverse_at is None or i < reverse_at else -excess)
                    ),
                    8,
                )
            )
            observations[s] = {
                "opens": [[d, 100.0] for d in block],
                "bars": [[d, terminal, terminal, 2e6, 1.0] for d in block],
            }
            if s != "SPY":
                candidates.append(
                    dict(
                        symbol=s,
                        as_of=reference,
                        forecast63=score if not direction_only else excess + learning.COST,
                    )
                )
        learning.freeze(db, "training-" + str(i), candidates, opened)
        bench = observations.pop("SPY")
        learning.import_prices(db, dict(assets=observations, benchmark=bench), done)
        learning.advance(db, done)
    return learning.context(db, NOW)


class DecisionChain(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {"INV_DB": str(Path(self.temp.name) / "paper.sqlite")})
        env.start()
        self.addCleanup(env.stop)
        self.bundle = synthetic_asset()
        empty = copy.deepcopy(self.bundle)
        empty["assets"] = {}
        with (
            patch("decision_sources.load_seed", return_value=empty),
            patch("strategy.now", return_value=NOW),
        ):
            st.initialize()

    def experiment(self):
        with st.session(True) as db:
            model = train(db)
            self.assertIsNotNone(model["model_version"])
            nofact = strategy.view(db, strategy.store(db, self.bundle, NOW), NOW)
            base = nofact["candidates"][0]
            self.assertEqual(nofact["action"], "defer")
            self.assertAlmostEqual(base["forecast63"], 0.018, places=6)
            self.bundle["events"] = [fact()]
            accepted = strategy.view(db, strategy.store(db, self.bundle, NOW), NOW)
            c = accepted["candidates"][0]
            self.assertEqual(accepted["action"], "buy")
            self.assertGreater(c["forecast63"], 0.02)
            self.assertGreater(c["models"][0]["price"], c["baseline_values"][0])
            self.assertTrue(c["probability_forecast"]["calibrated"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM strategy_orders").fetchone()[0], 0)
            strategy.review(db, accepted["id"], "approve", {}, "isolated-reviewer", NOW)
            pending = db.execute(
                "SELECT count(*) FROM strategy_orders WHERE status='pending'"
            ).fetchone()[0]
            self.assertEqual(pending, 1)
            learning.rollback(db, NOW, "isolated-reviewer", "实验撤回")
            strategy.invalidate_orders(db, NOW)
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM strategy_orders WHERE status='cancelled'"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(strategy.book.holdings(db), {})
            after = strategy.view(db, strategy.generate(db, NOW), NOW)
            self.assertEqual(after["action"], "defer")
            return dict(
                data_kind="controlled synthetic prices, filings, labels and isolated approval",
                training_periods=8,
                shadow_periods=8,
                prior_score=base["forecast63"],
                changed_score=c["forecast63"],
                original_fcff=c["baseline_values"][0],
                changed_fcff=c["models"][0]["price"],
                probability=c["probability_forecast"]["probability"],
                lower=c["probability_forecast"]["lower"],
                without_evidence=nofact["action"],
                with_evidence=accepted["action"],
                shares=accepted["positions"][0]["quantity"],
                orders_before_approval=0,
                orders_after_isolated_approval=pending,
                orders_cancelled_on_rollback=1,
                after_rollback=after["action"],
            )

    def test_actual_policy_forecast_approval_and_rollback(self):
        self.experiment()

    def test_reject_false_unavailable_conflicting_or_duplicate_information(self):
        v = fact()

        def state(events, when=NOW):
            b = {**self.bundle, "events": events}
            return evidence.thesis(evidence.observations(b, "FIX", when), when)

        self.assertEqual(state([v, v])["growth_shift"], state([v])["growth_shift"])
        for k, w in [
            ("verification", "unverified"),
            ("available_at", "2027-01-01T12:00:00Z"),
            ("observed_at", "2027-01-01T12:00:00Z"),
            ("source_url", "https://example.invalid/article"),
            ("current", 999),
        ]:
            self.assertNotEqual(state([dict(v, **{k: w})])["state"], "applied")
        bad = fact(revenue=160)
        self.assertEqual(state([v, bad])["state"], "conflict")
        upstream = dict(v, verification="conflict", conflict_observed_at=iso(NOW))
        self.assertEqual(state([upstream])["state"], "conflict")
        self.assertEqual(state([v], NOW + dt.timedelta(days=190))["state"], "expired")
        self.assertEqual(policy.research(self.bundle, NOW - dt.timedelta(days=1), {})[1], [])

    def test_new_unreconciled_earnings_release_stops_old_evidence(self):
        self.bundle["events"] = [fact()]
        company = self.bundle["assets"]["FIX"]
        accession = "0999990001-26-999912"
        notice = dict(
            symbol="FIX",
            accession=accession,
            item="2.02",
            status="new_results_pending",
            source_url="https://www.sec.gov/Archives/edgar/data/999990001/"
            + accession.replace("-", "")
            + "/fixture.htm",
            available_at="2026-12-02T09:00:00Z",
            observed_at="2026-12-02T12:00:00Z",
        )
        company["recent_results_notice"] = notice
        c = policy.research(self.bundle, NOW, {})[1][0]
        self.assertEqual(
            (c["chain"]["state"], c["status"], c["forecast63"]), ("awaiting_filing", "review", None)
        )
        self.assertEqual(c["baseline_values"], [v["price"] for v in c["models"]])
        late = copy.deepcopy(self.bundle)
        late["events"] = [fact("2026-07-31", "2025-07-31")]
        older = late["assets"]["FIX"]
        older["years"] = [y for y in older["years"] if y["end"] < "2026-07-31"]
        older["recent_results_notice"] = {
            **notice,
            "available_at": "2026-11-20T10:00:00Z",
            "comparison": "newer_fiscal_period",
            "period_end": "2026-10-31",
        }
        self.assertEqual(evidence.decision_chain(late, "FIX", NOW, {})["state"], "awaiting_filing")
        company["recent_results_notice"] = {**notice, "observed_at": "2026-12-03T12:00:00Z"}
        self.assertEqual(policy.research(self.bundle, NOW, {})[1][0]["chain"]["state"], "applied")
        company["results_notices_checked_at"] = None
        self.assertIsNone(policy.research(self.bundle, NOW, {})[1][0]["forecast63"])

    def test_disclosure_preceding_initial_issue_is_excluded_and_operating_pin_retries(self):
        with st.session(True) as db:
            self.bundle["events"] = [fact()]
            strategy.store(db, self.bundle, NOW)
            later = NOW + dt.timedelta(days=100)
            self.assertIn("FIX", evidence.due_symbols(db, later))
            evidence.mark_attempts(db, ["FIX"], later)
            self.assertNotIn("FIX", evidence.due_symbols(db, later + dt.timedelta(days=3)))
            self.assertIn("FIX", evidence.due_symbols(db, later + dt.timedelta(days=7)))
            release = fact(seq=799)
            self.bundle["assets"]["FIX"]["recent_results_notice"] = dict(
                release,
                item="2.02",
                status="new_results_pending",
                available_at="2026-12-02T10:00:00Z",
                observed_at=iso(later),
            )
            evidence.check(db, self.bundle, later)
            self.assertEqual(evidence.stats(db, later)["unscorable"], 1)
            self.assertEqual(evidence.stats(db, later)["confirmed"], 0)
            self.assertEqual(evidence.due_symbols(db, later + dt.timedelta(days=9)), [])
            self.assertEqual(evidence.operating_control(db, later), {})

    def test_disproved_operating_forecast_suspends_same_rule_until_revalidated(self):
        with st.session(True) as db:
            self.bundle["events"] = [fact()]
            first = strategy.store(db, self.bundle, NOW)
            old = strategy.view(db, first, NOW)["candidates"][0]["chain"]
            later = dt.datetime(2027, 3, 1, 22, tzinfo=dt.timezone.utc)
            new = fact("2027-01-31", "2026-01-31", 105, 21, "2027-02-25T20:00:00Z", seq=101)
            self.bundle["events"].append(new)
            evidence.check(db, self.bundle, later)
            evidence.check(db, self.bundle, later)
            self.assertEqual(evidence.stats(db, later)["contradicted"], 1)
            self.assertFalse(evidence.operating_control(db, NOW))
            self.assertEqual(
                evidence.governed(old, evidence.operating_control(db, later))["state"],
                "quarantined",
            )
            self.assertEqual(strategy.view(db, first, later)["candidates"][0]["chain"], old)


if __name__ == "__main__":
    unittest.main()
