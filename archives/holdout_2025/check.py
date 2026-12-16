"""Independent source, benchmark and outcome audit. This script imports no strategy or replay modules."""

import argparse
import datetime as dt
from decimal import Decimal as D
import gzip
import hashlib
import html
import json
import math
from pathlib import Path
import re
import statistics

HERE = Path(__file__).resolve().parent
DATA = HERE.parent.parent / "data"


def obj(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def times(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def approx(left, right, tol=1e-10):
    if not math.isclose(float(left), float(right), abs_tol=tol, rel_tol=tol):
        raise ValueError((left, right))


def decimal(value):
    return D(str(value))


def indexed(key, manifest, path):
    entry = manifest["files"][key]
    raw = gzip.decompress((path / entry["file"]).read_bytes())
    assert sha(raw) == entry["content_sha256"], key
    return json.loads(raw)


def next_window(dates, point, horizon):
    return [d for d in dates if d > point][:horizon]


def endpoints(table, days, symbol):
    rows = [table.get(d) for d in days]
    if any(not row or not row[1] or not row[2] for row in rows):
        return None
    product = D(1)
    for row in rows[1:]:
        # Legal parent share ratios independently transcribed from archived Nasdaq corporate action alerts.
        if symbol == "HON" and row[0] == "2025-10-30":
            ratio = D(1)
        elif symbol == "HON" and row[0] == "2026-06-29":
            ratio = D("0.5")
        else:
            ratio = decimal(row[4])
        product *= ratio
    return decimal(rows[-1][2]) * product, decimal(rows[0][1])


def verify_labels(full, markets, calendar, horizon, target):
    statuses = {}
    for decision in full["decisions"]:
        if decision["variant"] != "full":
            continue
        days = next_window(calendar, decision["as_of"], horizon)
        for row in decision["rows"]:
            label = row["label"]
            s = row["symbol"]
            if s == "WBA" and days and days[0] >= "2025-08-28":
                status = "delisted_before_entry"
            elif len(days) < horizon:
                status = "pending"
            else:
                stock = endpoints(markets[s], days, s)
                market = endpoints(markets["SPY"], days, "SPY")
                status = "observed" if stock and market else "unidentified"
                if status == "observed":
                    stock_close, stock_open = stock
                    index_close, index_open = market
                    flag = (
                        stock_close * index_open - index_close * stock_open > target * stock_open * index_open
                    )
                    assert label["success"] is flag
                    approx(label["gross_excess"], stock_close / stock_open - index_close / index_open)
            assert label["status"] == status
            assert label["entry"] == (days[0] if days else None)
            assert label["target"] == (
                days[-1] if len(days) == horizon and status != "delisted_before_entry" else None
            )
            statuses[status] = statuses.get(status, 0) + 1
    return statuses


def benchmark(spy, dates, prior, weight, capital, costs):
    cash = decimal(capital)
    shares = 0
    values = []
    fees = slips = D(0)
    trades = 0
    fee = decimal(costs["per_order_usd"])
    commission = decimal(costs["commission_bps"]) / 10000
    impact = decimal(costs["slippage_bps"]) / 10000
    for d in dates:
        bar = spy[d]
        opening = decimal(bar[1])
        close = decimal(bar[2])
        if d[:7] != prior[:7]:
            previous = decimal(spy[prior][2])
            budget = (cash + shares * previous) * weight - shares * previous
            if budget > 0:
                q = max(0, int((min(cash, budget) - fee) / (opening * (1 + impact) * (1 + commission))))
            else:
                q = -min(shares, int(-budget / opening))
            if q:
                traded = opening * (1 + impact if q > 0 else 1 - impact)
                paid = fee + abs(q) * traded * commission
                cash -= q * traded + paid
                shares += q
                fees += paid
                slips += abs(q) * (abs(traded - opening))
                trades += 1
            assert shares >= 0 and cash >= 0
        values.append(cash + shares * close)
        prior = d
    peak = prev = decimal(capital)
    dd = D(0)
    returns = []
    for value in values:
        peak = max(peak, value)
        dd = min(dd, value / peak - 1)
        returns.append(float(value / prev - 1))
        prev = value
    return values, {
        "return_pct": float(prev / decimal(capital) - 1),
        "max_drawdown": float(dd),
        "fees": float(fees),
        "slippage": float(slips),
        "trades": trades,
        "sharpe": math.sqrt(252) * statistics.mean(returns) / statistics.stdev(returns),
    }


def source_example(example, raw):
    meta = raw["meta"]["filings"]["recent"]
    acc = example["accession"]
    i = meta["accessionNumber"].index(acc)
    accepted = times(meta["acceptanceDateTime"][i])
    assert accepted == times(example["available_at"]) and accepted <= times(example["decision_at"])
    path = (
        "https://www.sec.gov/Archives/edgar/data/"
        + str(int(raw["companyfacts"]["cik"]))
        + "/"
        + acc.replace("-", "")
        + "/"
        + meta["primaryDocument"][i]
    )
    assert path == example["filing_url"] and meta["reportDate"][i] == example["period_end"]
    g = raw["companyfacts"]["facts"]["us-gaap"]
    m = example["observed_inputs"]

    def lines(tag):
        observed = {}
        for fact in g.get(tag, {}).get("units", {}).get("USD", []):
            if (
                fact.get("accn") != acc
                or fact.get("form") != meta["form"][i]
                or fact.get("filed") != meta["filingDate"][i]
            ):
                continue
            if fact.get("start") and fact.get("end"):
                observed.setdefault((fact["start"], fact["end"]), set()).add(decimal(fact["val"]) / 1000000)
        return {period: next(iter(values)) for period, values in observed.items() if len(values) == 1}

    op = lines("OperatingIncomeLoss")
    for tag in ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"]:
        rev = lines(tag)
        now = [
            period
            for period, val in rev.items()
            if period[1] == example["period_end"] and val == decimal(m["revenue"]) and period in op
        ]
        previous = [
            period for period, val in rev.items() if val == decimal(m["prior_revenue"]) and period in op
        ]
        for latest in now:
            for prior in previous:
                if not 345 <= (dt.date.fromisoformat(latest[1]) - dt.date.fromisoformat(prior[1])).days <= 385:
                    continue
                a = op[latest] / rev[latest]
                b = op[prior] / rev[prior]
                approx(a, m["margin"])
                approx(b, m["prior_margin"])
                approx(a - b, m["margin_change"])
                approx(rev[latest] / rev[prior] - 1, m["revenue_growth"])
                return {
                    "symbol": example["symbol"],
                    "accession": acc,
                    "form": meta["form"][i],
                    "source": path,
                    "tag": tag,
                    "prior_period": list(prior),
                    "period": list(latest),
                    "prior_revenue_usd_m": float(rev[prior]),
                    "revenue_usd_m": float(rev[latest]),
                    "operating_income_usd_m": float(op[latest]),
                    "first_open": example["entry"],
                    "sixty_third_close": example["target"],
                    "exceeded_cost": example["success"],
                }
    raise ValueError("Comparable same-accession revenue and operating profit missing for example")


def audit():
    p = obj(HERE / "protocol.json")
    reg = obj(HERE / "registration.json")
    report = obj(DATA / "holdout.json")
    curves = obj(DATA / "holdout_curves.json")
    frozen = obj(HERE / "observations.json.gz")
    manifest = obj(HERE / "sources/manifest.json")
    corp = obj(HERE / "corporate/manifest.json")
    exhibits = obj(HERE / "corporate/exhibits.json")
    registration = reg["protocol_sha256"]
    assert (
        sha((HERE / "protocol.json").read_bytes())
        == registration
        == manifest["protocol_sha256"]
        == corp["protocol_sha256"]
        == exhibits["protocol_sha256"]
    )
    assert times(reg["registered_at"]) <= times(manifest["started_at"])
    assert (
        sha(gzip.decompress((HERE / "observations.json.gz").read_bytes()))
        == report["fingerprints"]["details_sha256"]
    )
    assert sha((DATA / "holdout_curves.json").read_bytes()) == report["fingerprints"]["curves_sha256"]
    markets = {
        s: {r[0]: r for r in indexed("market:" + s, manifest, HERE / "sources")["bars"]}
        for s in ["SPY", *p["cohorts"]["all"]]
    }
    cal = obj(HERE / "sessions.json")
    start = p["phases"][0]["start"]
    end = p["phases"][0]["end"]
    date = dt.date.fromisoformat(start)
    expected_days = []
    while str(date) <= end:
        if date.weekday() < 5 and date.strftime("%m-%d") not in cal["closures"][str(date.year)]:
            expected_days.append(str(date))
        date += dt.timedelta(days=1)
    assert sorted(d for d in markets["SPY"] if start <= d <= end) == expected_days
    counts = verify_labels(
        frozen["all"], markets, expected_days, p["horizon_sessions"], decimal(p["target_excess"])
    )
    assert counts == report["cohorts"][0]["coverage"]["labels"]
    # Independently recalculate both complete daily net-asset paths, fees, drawdowns and sample Sharpe.
    benchmarks = {}
    anchor = curves["cohorts"]["all"][0]["date"]
    for variant, weight in [("spy_100", D(1)), ("spy_70", D(".70"))]:
        path, readout = benchmark(markets["SPY"], expected_days, anchor, weight, p["start_capital"], p["costs"])
        for cohort in report["cohorts"]:
            q = next(v for v in cohort["variants"] if v["id"] == variant)
            for key, v in readout.items():
                approx(q[key], v)
            plot = curves["cohorts"][cohort["id"]]
            assert [a["date"] for a in plot] == [anchor, *expected_days]
            for a, b in zip(plot[1:], path):
                approx(a[variant], b)
            by_day = {d: v for d, v in zip(expected_days, path)}
            for period in cohort["periods"]:
                row = next(v for v in period["variants"] if v["id"] == variant)
                opening = by_day.get(period["base_date"], decimal(p["start_capital"]))
                closing = by_day[period["end"]]
                approx(row["opening_equity"], opening)
                approx(row["closing_equity"], closing)
                approx(row["return_pct"], closing / opening - 1)
            if "WBA" in cohort["symbols"]:
                assert cohort["status"] == "unidentified" and all(a["full"] is None for a in plot[1:])
            else:
                assert cohort["status"] == "computed" and all(a["full"] is not None for a in plot)
        benchmarks[variant] = {k: round(v, 10) if isinstance(v, float) else v for k, v in readout.items()}
    proofs = []
    for case in report["examples"]:
        src = indexed("sec:" + case["symbol"], manifest, HERE / "sources")
        proofs.append(source_example(case, src))
        row = next(
            r
            for d in frozen[case["cohort"]]["decisions"]
            if d["as_of"] == case["as_of"] and d["variant"] == "full"
            for r in d["rows"]
            if r["symbol"] == case["symbol"]
        )
        assert case["success"] is row["label"]["success"] and case["probability"] == row["probability"]
    assert {x["exceeded_cost"] for x in proofs} == {True, False}
    for cohort in report["cohorts"]:
        assert cohort["symbols"] == p["cohorts"][cohort["id"]]
    documents = {**corp["documents"], **exhibits["documents"]}
    checks = {
        "wba_final_release": ["$11.45", "$3.00"],
        "wba_contingent": ["amount and timing", "net post-tax"],
        "hon_oct_exchange": ["for every four"],
        "hon_june": ["reverse split", "one-for-two"],
        "xom_filing_issuer": ["exchanged for one share", "successor registrant"],
    }
    for key, phrases in checks.items():
        doc = documents[key]
        body = gzip.decompress((HERE / "corporate" / doc["file"]).read_bytes())
        assert sha(body) == doc["content_sha256"]
        content = " ".join(html.unescape(re.sub("<[^>]+>", " ", body.decode(errors="replace"))).lower().split())
        for phrase in phrases:
            assert phrase in content, (key, phrase)
    return {
        "protocol_id": p["id"],
        "session_count": len(expected_days),
        "label_count": counts,
        "benchmarks": benchmarks,
        "source_checked_examples": proofs,
        "original_corporate_documents_checked": list(checks),
        "earliest_entry": expected_days[0],
        "last_observed_close": expected_days[-1],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    out = audit()
    path = HERE / "independent.json"
    data = (json.dumps(out, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    if a.write:
        path.write_bytes(data)
    elif data != path.read_bytes():
        raise ValueError("Independent audit differs")
    print("Independent source, daily benchmark and maturity audit verified", out["label_count"])
