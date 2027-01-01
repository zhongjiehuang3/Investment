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
    session_prices = {
        day: (D(str(open_usd)), D(str(close_usd)), D(str(split_ratio)))
        for day, open_usd, close_usd, _, split_ratio in price["bars"]
        if day.startswith("2024-")
    }
    test = next(
        p
        for p in json.loads((ROOT / "data/strategy_replay_v2.json").read_text())["phases"]
        if p["id"] == "test"
    )
    prior_close_usd = {r[0]: D(str(prev[2])) for prev, r in zip(price["bars"], price["bars"][1:])}
    benchmarks = {}
    for name, weight in [("spy_100", D(1)), ("spy_70", D(".70"))]:
        shares = 0
        cash_usd = D(100000)
        previous_month = None
        peak_usd = cash_usd
        max_drawdown = D(0)
        fills = 0
        for day, (open_usd, close_usd, split) in sorted(session_prices.items()):
            shares *= int(split)
            if day[:7] != previous_month:
                # Set the dollar budget at the prior close and size whole shares at the open.
                prior_value_usd = shares * prior_close_usd[day]
                budget_usd = weight * (cash_usd + prior_value_usd) - prior_value_usd
                cost_per_share_usd = open_usd * D("1.0005") * D("1.0001")
                if budget_usd > 0:
                    trade_shares = max(
                        0, int((min(budget_usd, cash_usd) - D(".50")) / cost_per_share_usd)
                    )
                else:
                    trade_shares = -min(shares, int(-budget_usd / open_usd))
                target_shares = shares + trade_shares
                if trade_shares:
                    notional_usd = (
                        open_usd * trade_shares * (D("1.0005") if trade_shares > 0 else D(".9995"))
                    )
                    cash_usd -= notional_usd + abs(notional_usd) * D(".0001") + D(".50")
                    shares = target_shares
                    fills += 1
                previous_month = day[:7]
            equity_usd = cash_usd + shares * close_usd
            peak_usd = max(peak_usd, equity_usd)
            max_drawdown = min(max_drawdown, equity_usd / peak_usd - 1)
        row = next(x for x in test["variants"] if x["id"] == name)
        net_return = float(equity_usd / D(100000) - 1)
        assert math.isclose(net_return, row["return_pct"], abs_tol=1e-12)
        assert (
            math.isclose(float(max_drawdown), row["max_drawdown"], abs_tol=1e-12)
            and fills == row["trades"]
        )
        benchmarks[name] = dict(net=net_return, drawdown=float(max_drawdown), trades=fills)
    records = json.loads(gzip.decompress((folder / "results.json.gz").read_bytes()))
    checked = 0
    seen = set()
    for phase in records:
        for batch in phase["decisions"]:
            assert (
                batch["as_of"] < batch["entry"]
                and batch["calibration_as_of"] <= batch["decision_at"]
            )
            for candidate in batch["rows"]:
                key = (batch["variant"], batch["as_of"], candidate["symbol"])
                assert key not in seen
                seen.add(key)
                if candidate["source_available_at"]:
                    assert candidate["source_available_at"] <= batch["decision_at"]
                if candidate["within_phase"]:
                    assert (
                        candidate["label"]["entry"] > batch["as_of"]
                        and candidate["label"]["target"] >= candidate["label"]["entry"]
                    )
                checked += 1
    return dict(
        days=len(session_prices), benchmarks=benchmarks, unique_variant_date_symbols=checked
    )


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
