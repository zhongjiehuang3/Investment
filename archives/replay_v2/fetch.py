"""Freeze public data for the six-security, predeclared historical queue. No database or credentials."""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import time
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
SEC = "https://data.sec.gov/"
MARKET = "https://query1.finance.yahoo.com/v8/finance/chart/"
UA = "Investment Research/1.0 (investment.zhongjiehuang.com)"


def dump(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json_gz(path, value):
    raw = dump(value)
    tmp = path.with_suffix(".partial")
    tmp.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    tmp.replace(path)
    return {"file": path.name, "content_sha256": sha(raw), "compressed_bytes": path.stat().st_size}


def fetch(url, log):
    if not (
        url.startswith(SEC)
        or url.startswith(MARKET)
        or url.startswith("https://press.spglobal.com/2020-08-24-")
    ):
        raise ValueError("Unapproved archive origin")
    if url.startswith(SEC):
        time.sleep(0.20)
    raw = subprocess.check_output(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "55",
            "--retry",
            "2",
            "--user-agent",
            "Mozilla/5.0 Investment Research" if url.startswith(MARKET) else UA,
            url,
        ]
    )
    log.append(
        {
            "url": url,
            "sha256": sha(raw),
            "retrieved_at": dt.datetime.now(UTC).isoformat(timespec="seconds"),
            "bytes": len(raw),
        }
    )
    return raw


def read_table(table):
    n = len(table["accessionNumber"])
    return [
        {key: values[i] for key, values in table.items() if isinstance(values, list) and len(values) == n}
        for i in range(n)
    ]


def filing_records(member, first, last, log):
    padded = str(member["cik"]).zfill(10)
    submissions = json.loads(fetch(SEC + "submissions/CIK" + padded + ".json", log))
    if str(submissions.get("cik")).zfill(10) != padded:
        raise ValueError("Issuer identity mismatch")
    records = read_table(submissions["filings"]["recent"])
    for extra in submissions["filings"].get("files", []):
        if extra.get("filingTo", "") < first or extra.get("filingFrom", "") > last:
            continue
        name = extra["name"]
        if not re.fullmatch("CIK" + padded + r"-submissions-\d{3}\.json", name):
            raise ValueError("Invalid historical SEC file identifier")
        records.extend(read_table(json.loads(fetch(SEC + "submissions/" + name, log))))
    return records


def filing_slice(member, p, log):
    padded = str(member["cik"]).zfill(10)
    records = filing_records(member, p["filings_from"], p["phases"][-1]["end"], log)
    originals = {}
    for row in records:
        if (
            row.get("form") not in {"10-Q", "10-K", "10-Q/A", "10-K/A"}
            or not p["filings_from"] <= row.get("filingDate", "") <= p["phases"][-1]["end"]
        ):
            continue
        old = originals.get(row["accessionNumber"])
        if old is not None and any(
            old.get(k) != row.get(k)
            for k in ("form", "reportDate", "filingDate", "acceptanceDateTime", "primaryDocument")
        ):
            raise ValueError("Conflicting SEC metadata for same accession")
        originals[row["accessionNumber"]] = row
    if not originals:
        raise ValueError("No period-matched issuer filings")
    records = sorted(originals.values(), key=lambda row: (row["filingDate"], row["accessionNumber"]))
    meta = {
        "cik": padded,
        "name": member["name"],
        "filings": {"recent": {k: [r.get(k, "") for r in records] for k in records[0]}, "files": []},
    }
    company = json.loads(fetch(SEC + "api/xbrl/companyfacts/CIK" + padded + ".json", log))
    if str(company.get("cik")).zfill(10) != padded:
        raise ValueError("Issuer fact identity mismatch")
    groups = {}
    for namespace in ("us-gaap", "dei"):
        kept = {}
        for key, fact in company.get("facts", {}).get(namespace, {}).items():
            units = {}
            for unit, observations in fact.get("units", {}).items():
                if unit not in {"USD", "shares"}:
                    continue
                rows = [
                    x
                    for x in observations
                    if x.get("accn") in originals and x.get("filed") == originals[x["accn"]]["filingDate"]
                ]
                if rows:
                    units[unit] = rows
            if units:
                kept[key] = {"units": units}
        groups[namespace] = kept
    return {"meta": meta, "companyfacts": {"cik": member["cik"], "facts": groups}, "raw_sources": log}


def prices(symbol, p, log):
    start = int(dt.datetime.fromisoformat(p["warmup"]).replace(tzinfo=UTC).timestamp())
    # The provider may rebase old share units for later splits. Fetch those actions explicitly,
    # undo them for original-dollar prices, then drop post-study OHLC from the research input.
    end = int(dt.datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    url = MARKET + symbol + f"?period1={start}&period2={end}&interval=1d&events=div%2Csplits%2CcapitalGains"
    payload = json.loads(fetch(url, log))["chart"]["result"][0]
    m = payload["meta"]
    q = payload["indicators"]["quote"][0]
    if m["symbol"] != symbol or m["currency"] != "USD" or m["exchangeTimezoneName"] != "America/New_York":
        raise ValueError("Market ID mismatch")
    splits = {}
    for event in payload.get("events", {}).get("splits", {}).values():
        day = dt.datetime.fromtimestamp(event["date"], NY).date().isoformat()
        ratio = event["numerator"] / event["denominator"]
        old = splits.setdefault(day, ratio)
        if old != ratio or not 0 < ratio < 10000:
            raise ValueError("Ambiguous corporate action")
    rows = []
    factor = 1.0
    for stamp, opening, closing, volume in reversed(
        list(zip(payload["timestamp"], q["open"], q["close"], q["volume"], strict=True))
    ):
        day = dt.datetime.fromtimestamp(stamp, NY).date().isoformat()
        if day <= p["phases"][-1]["end"]:

            def historical(x):
                return round(x * factor, 5) if type(x) in (int, float) and math.isfinite(x) and x > 0 else None

            v = (
                round(volume / factor)
                if type(volume) in (int, float) and math.isfinite(volume) and volume >= 0
                else None
            )
            rows.append([day, historical(opening), historical(closing), v, splits.get(day, 1)])
        factor *= splits.get(day, 1)
    rows.reverse()
    if not rows or any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
        raise ValueError("Invalid history")
    return {
        "symbol": symbol,
        "currency": "USD",
        "price_url": f"https://finance.yahoo.com/quote/{symbol}/history/",
        "columns": [
            "date",
            "open_contemporaneous_shares",
            "close_contemporaneous_shares",
            "volume_contemporaneous_shares",
            "split_ratio",
        ],
        "bars": rows,
        "splits": splits,
        "raw_sources": log,
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument(
        "--output", type=Path, required=True, help="new or empty directory for a separate retrieval vintage"
    )
    opts = args.parse_args()
    p = json.loads((HERE / "protocol.json").read_text())
    destination = opts.output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise SystemExit("Destination must be empty; frozen vintages cannot be overwritten.")
    (destination / "protocol.json").write_bytes((HERE / "protocol.json").read_bytes())
    manifest = destination / "manifest.json"
    release = []
    raw = fetch(p["universe_source"], release).decode()
    if any(not re.search(r"\b" + m["symbol"] + r"\b", raw) for m in p["members"]) or "August 31" not in raw:
        raise ValueError("Membership source changed, verify the original announcement")
    spot = {
        "protocol_sha256": sha((HERE / "protocol.json").read_bytes()),
        "universe_source": release[0],
        "files": {},
        "retrieval": "later-reconstruction",
    }
    for symbol in ["SPY"] + [m["symbol"] for m in p["members"]]:
        obj = prices(symbol, p, [])
        spot["files"]["market:" + symbol] = write_json_gz(destination / ("market-" + symbol + ".json.gz"), obj)
        print(symbol, "market", len(obj["bars"]), flush=True)
    for m in p["members"]:
        obj = filing_slice(m, p, [])
        spot["files"]["sec:" + m["symbol"]] = write_json_gz(
            destination / ("sec-" + m["symbol"] + ".json.gz"), obj
        )
        print(m["symbol"], "filings", len(obj["meta"]["filings"]["recent"]["form"]), flush=True)
    spot["completed_at"] = dt.datetime.now(UTC).isoformat(timespec="seconds")
    dest = manifest.with_suffix(".partial")
    dest.write_text(json.dumps(spot, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    dest.replace(manifest)


if __name__ == "__main__":
    main()
