"""Independent check of frozen operating confirmations/refutations and 63-session market outcomes.

Only the Python standard library and original filing slices / OHLC archives are consulted.
No imports from the strategy, evidence, learning, or replay implementation.
"""

import argparse
import datetime as dt
from decimal import Decimal
import gzip
import json
import math
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent.parent / "data/strategy_replay_v2.json"


def archive(name, symbol):
    return json.loads(gzip.decompress((HERE / f"{name}-{symbol}.json.gz").read_bytes()))


def near(a, b):
    if not math.isclose(a, b, rel_tol=1e-11, abs_tol=1e-11):
        raise AssertionError((a, b))


def pairs(symbol, point):
    sec = archive("sec", symbol)
    f = sec["companyfacts"]["facts"]["us-gaap"]
    table = sec["meta"]["filings"]["recent"]
    acc = point["accession"]
    ix = table["accessionNumber"].index(acc)
    accepted = dt.datetime.fromisoformat(table["acceptanceDateTime"][ix].replace("Z", "+00:00"))
    assert accepted <= dt.datetime.fromisoformat(point["available_at"].replace("Z", "+00:00"))
    actual = {}
    for field in ("revenue", "operating_income"):
        fact = point["inputs"][field]
        tag = fact["tag"].split(":", 1)[1]
        values = []
        for begin, end in (
            (fact["prior_period_start"], fact["prior_period_end"]),
            (fact["period_start"], fact["period_end"]),
        ):
            seen = {
                v["val"]
                for v in f[tag]["units"]["USD"]
                if v.get("accn") == acc
                and v.get("form") == table["form"][ix]
                and v.get("filed") == table["filingDate"][ix]
                and v.get("start") == begin
                and v.get("end") == end
            }
            if len(seen) != 1:
                raise ValueError("Same-filing fact missing or conflicting: " + tag)
            values.append(seen.pop() / 1e6)
        actual[field] = values
    revenues, op = actual["revenue"], actual["operating_income"]
    new = revenues[1] / revenues[0] - 1
    margin = op[1] / revenues[1] - op[0] / revenues[0]
    near(new, point["actual"]["revenue_growth"])
    near(margin, point["actual"]["margin_change"])
    return {
        "accession": acc,
        "url": point["source_url"],
        "available_at": point["available_at"],
        "revenue_millions": revenues,
        "operating_profit_millions": op,
        "revenue_growth": new,
        "margin_change": margin,
    }


def verify_operating(case):
    symbol = case["symbol"]
    initial = pairs(symbol, case["origin"])
    later = pairs(symbol, case["subsequent"])
    t = case["target"]
    assert initial["available_at"] <= case["issued_at"] < later["available_at"] <= case["observed_at"]
    for field in ("revenue_growth", "margin_change"):
        near(t[field], round(initial[field] / 2, 8))
    ok = all(t["direction"] * (later[k] - t[k]) >= 0 for k in ("revenue_growth", "margin_change"))
    assert case["result"] == ("confirmed" if ok else "contradicted")
    return {
        "symbol": symbol,
        "kind": case["result"],
        "decision": case["issued_at"],
        "observed": case["observed_at"],
        "before": initial,
        "then": later,
        "target": t,
    }


def verify_price(case, observations):
    sym = case["symbol"]
    raw = archive("market", sym)["bars"]
    spy = archive("market", "SPY")["bars"]
    cal = [r[0] for r in spy if r[0] > case["as_of"]][:63]
    assert len(cal) == 63 and (cal[0], cal[-1]) == (case["label"]["entry"], case["label"]["target"])
    data = {}
    legs = {}
    for symbol, frame in ((sym, raw), ("SPY", spy)):
        rows = {r[0]: r for r in frame}
        window = [rows[d] for d in cal]
        a = window[0][1]
        b = window[-1][2]
        factor = math.prod(r[4] for r in window[1:])
        legs[symbol] = (
            Decimal(str(b)) * math.prod(Decimal(str(r[4])) for r in window[1:]),
            Decimal(str(a)),
        )
        ret = b * factor / a - 1
        data[symbol] = {"open": a, "close": b, "split_change": factor, "return_pct": ret}
    excess = data[sym]["return_pct"] - data["SPY"]["return_pct"]
    near(excess, case["label"]["gross_excess"])
    stock_close, stock_open = legs[sym]
    index_close, index_open = legs["SPY"]
    beats = (stock_close * index_open - index_close * stock_open) > Decimal("0.0013") * stock_open * index_open
    assert beats == case["label"]["success"]
    # The directional illustration must also trace to the originally published statement.
    proof = next(v for v in observations if v.get("accession") == case["accession"] and v.get("symbol") == sym)
    quantitative = pairs(sym, proof)
    assert (quantitative["margin_change"] > 0) == (case["direction"] > 0)
    return {
        "kind": case["kind"],
        "symbol": sym,
        "signal": case["as_of"],
        "entry": cal[0],
        "target": cal[-1],
        "periods": 63,
        "operating_facts": quantitative,
        "legs": data,
        "gross_excess": excess,
        "target_exceeded": beats,
    }


def timestamp(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_original(cik, table, doc):
    index = table["accessionNumber"].index(doc["accession"])
    assert timestamp(table["acceptanceDateTime"][index]) == timestamp(doc["available_at"])
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{doc['accession'].replace('-', '')}/{table['primaryDocument'][index]}"
    assert doc["source_url"] == url and doc["form"] == table["form"][index]
    return index


def verify_notice(ledger):
    monthly = [d for phase in ledger for d in phase["decisions"] if d["variant"] == "full"]
    for before, after in zip(monthly, monthly[1:]):
        later = {row["symbol"]: row for row in after["rows"]}
        for row in before["rows"]:
            notice = row["recent_results_notice"]
            symbol = row["symbol"]
            resolved = later[symbol]
            filing = resolved["normalized_results_filing"]
            if (
                not notice
                or row["chain"] != "awaiting_filing"
                or not filing
                or resolved["recent_results_notice"]
            ):
                continue
            if (
                not notice["available_at"]
                <= before["decision_at"]
                < filing["available_at"]
                <= after["decision_at"]
            ):
                continue
            announced, filed = timestamp(notice["available_at"]), timestamp(filing["available_at"])
            if filed - announced > dt.timedelta(days=45):
                continue
            original = archive("notices", symbol)
            notices = original["table"]
            periodic = archive("sec", symbol)["meta"]["filings"]["recent"]
            ix = check_original(original["cik"], notices, notice)
            jx = check_original(original["cik"], periodic, filing)
            items = [re.split(r"[\s,;]+", x) for x in notices["items"]]
            assert "2.02" in items[ix] and notice["form"] in {"8-K", "8-K/A"}
            if any(
                "2.02" in codes and announced < timestamp(t) <= filed
                for t, codes in zip(notices["acceptanceDateTime"], items)
            ):
                continue
            assert filing["form"] in {"10-Q", "10-K"} and periodic["reportDate"][jx] == filing["period_end"]
            return {
                "symbol": symbol,
                "held_at": before["decision_at"],
                "notice_acceptance": notice["available_at"],
                "notice_url": notice["source_url"],
                "reconciled_observation": after["decision_at"],
                "filing_acceptance": filing["available_at"],
                "period_end": filing["period_end"],
                "filing_url": filing["source_url"],
            }
    raise ValueError(
        "No adjacent monthly hold and reconciliation with independently verified original documents."
    )


def verify():
    report = json.loads(REPORT.read_text())
    ledger = json.loads(gzip.decompress((HERE / "results.json.gz").read_bytes()))
    proofs = []
    operating = [verify_operating(x) for x in report["operating_examples"]]
    for phase in ledger:
        for record in phase["operating_checks"]:
            if record["result"] not in ("confirmed", "contradicted"):
                continue
            proofs.extend([record["origin"], record["subsequent"]])
    price = [verify_price(x, proofs) for x in report["examples"]]
    if {x["kind"] for x in operating} != {"confirmed", "contradicted"} or {x["kind"] for x in price} != {
        "strengthening",
        "weakening",
    }:
        raise ValueError("A real opposing example is missing.")
    return {
        "operating_examples": operating,
        "market_examples": price,
        "results_notice_example": verify_notice(ledger),
        "policy": "经营与价格例子各取首个可复核的正反观察；另列相邻月份中可用原始文件核对的首次业绩暂缓与恢复。",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    out = verify()
    path = HERE / "examples.json"
    if args.write:
        path.write_text(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    elif json.loads(path.read_text()) != out:
        raise SystemExit("Independent example report differs")
    print("Verified opposing operating and price examples and original 8-K-to-filing dates.")
