"""Offline independent checks of the stored holdout returns and the controlled policy experiment."""

from decimal import Decimal as D
import gzip
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_decision_chain import DecisionChain
from strategy_engine import date_utc
import decision_sources
import strategy_v2


def assess_benchmarks():
    folder = ROOT / "archives/replay_v2"
    price = json.loads(gzip.decompress((folder / "market-SPY.json.gz").read_bytes()))
    raw = {
        day: (D(str(o)), D(str(c)), D(str(s))) for day, o, c, _, s in price["bars"] if day.startswith("2024-")
    }
    test = next(
        p
        for p in json.loads((ROOT / "data/strategy_replay_v2.json").read_text())["phases"]
        if p["id"] == "test"
    )
    prior_close = {r[0]: D(str(prev[2])) for prev, r in zip(price["bars"], price["bars"][1:])}
    vals = {}
    for name, weight in [("spy_100", D(1)), ("spy_70", D(".70"))]:
        shares = 0
        cash = D(100000)
        previous_month = None
        peak = cash
        dd = D(0)
        fills = 0
        for day, (o, c, split) in sorted(raw.items()):
            shares *= int(split)
            if day[:7] != previous_month:
                previous_value = shares * prior_close[day]
                budget = weight * (cash + previous_value) - previous_value
                per_share = o * D("1.0005") * D("1.0001")
                if budget > 0:
                    delta = max(0, int((min(budget, cash) - D(".50")) / per_share))
                else:
                    delta = -min(shares, int(-budget / o))
                target = shares + delta
                if delta:
                    moved = o * delta * (D("1.0005") if delta > 0 else D(".9995"))
                    cash -= moved + abs(moved) * D(".0001") + D(".50")
                    shares = target
                    fills += 1
                previous_month = day[:7]
            equity = cash + shares * c
            peak = max(peak, equity)
            dd = min(dd, equity / peak - 1)
        row = next(x for x in test["variants"] if x["id"] == name)
        value = float(equity / D(100000) - 1)
        assert math.isclose(value, row["return_pct"], abs_tol=1e-12)
        assert math.isclose(float(dd), row["max_drawdown"], abs_tol=1e-12) and fills == row["trades"]
        vals[name] = dict(net=value, drawdown=float(dd), trades=fills)
    records = json.loads(gzip.decompress((folder / "results.json.gz").read_bytes()))
    checked = 0
    duplicates = set()
    for phase in records:
        for batch in phase["decisions"]:
            assert batch["as_of"] < batch["entry"] and batch["calibration_as_of"] <= batch["decision_at"]
            for c in batch["rows"]:
                key = (batch["variant"], batch["as_of"], c["symbol"])
                assert key not in duplicates
                duplicates.add(key)
                if c["source_available_at"]:
                    assert c["source_available_at"] <= batch["decision_at"]
                if c["within_phase"]:
                    assert (
                        c["label"]["entry"] > batch["as_of"] and c["label"]["target"] >= c["label"]["entry"]
                    )
                checked += 1
    return dict(days=len(raw), benchmarks=vals, unique_variant_date_symbols=checked)


def experiment():
    suite = DecisionChain()
    try:
        suite.setUp()
        return suite.experiment()
    finally:
        suite.doCleanups()


def source_example():
    b = decision_sources.load_seed()
    at = date_utc(b["collected_at"])
    cc = strategy_v2.research(b, at, {})[1]
    out = []
    for c in cc:
        if c["symbol"] not in ("NVDA", "MRVL", "GTLB"):
            continue
        h = c["chain"]
        p = h.get("proof") or {}
        out.append(
            dict(
                symbol=c["symbol"],
                state=h["state"],
                source=p.get("source_url"),
                period=p.get("period_end"),
                available=p.get("available_at"),
                observed=p.get("observed_at"),
                assumption_shift=[h["growth_shift"], h["margin_shift"]],
                old_values=c["baseline_values"],
                new_values=[m["price"] for m in c["models"]],
                prior=c["baseline_score63"],
                score=c["forecast63"],
                probability=c["probability_forecast"]["probability"],
                decision_status=c["status"],
                newer_notice=(h.get("notice") or {}).get("source_url"),
            )
        )
    return dict(frozen=b["collected_at"], examples=out)


if __name__ == "__main__":
    output = dict(historical=assess_benchmarks(), controlled=experiment(), source=source_example())
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
