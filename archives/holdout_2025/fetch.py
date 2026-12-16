"""Download a new public vintage only after verifying the registered protocol and frozen acquisition code."""

import argparse
import datetime as dt
import gzip
import hashlib
import json
import re
import ssl
import subprocess
import time
import types
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
UTC = dt.timezone.utc
KEYS = ("accessionNumber", "form", "primaryDocument", "filingDate", "reportDate", "acceptanceDateTime", "items")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def dump(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def snapshot():
    reg = json.loads((HERE / "registration.json").read_bytes())
    raw = (HERE / "protocol.json").read_bytes()
    if digest(raw) != reg["protocol_sha256"]:
        raise ValueError("Registered protocol changed")
    p = json.loads(raw)
    if digest((HERE / "policy.zip").read_bytes()) != p["kernel_sha256"]:
        raise ValueError("Registered policy changed")
    source = "archives/replay_v2/fetch.py"
    with zipfile.ZipFile(HERE / "policy.zip") as z:
        code = z.read(source)
    if digest(code) != p["kernel_files"][source]:
        raise ValueError("Original data collector changed")
    f = types.ModuleType("sealed_fetch")
    f.__file__ = str(HERE / source)
    exec(compile(code, f.__file__, "exec"), f.__dict__)
    return p, reg, f


def check_release(release, members):
    # URLs originate only in the sealed protocol. The original HTML is retained with the response hash.
    origin = release["url"]
    if not re.fullmatch(r"https://press\.spglobal\.com/[0-9a-zA-Z-]+", origin):
        raise ValueError("Unregistered index source")
    raw = subprocess.check_output(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "40", "--retry", "2", origin]
    )
    body = raw.decode()
    for member in members:
        if not re.search(r"\b" + member["symbol"] + r"\b", body):
            raise ValueError("Original announcement no longer matches the issuer list")
    return raw


def notice_table(member, records):
    rows = {}
    for r in records:
        if r.get("form") in {"8-K", "8-K/A"}:
            record = {k: r.get(k) for k in KEYS}
            if rows.setdefault(r["accessionNumber"], record) != record:
                raise ValueError("Conflicting accession")
    values = sorted(rows.values(), key=lambda a: (a["filingDate"], a["accessionNumber"]))
    return {k: [r[k] for r in values] for k in KEYS}


def retrieve(dest):
    p, reg, f = snapshot()
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("Use an empty destination for a separate source vintage")
    m = {
        "protocol_sha256": reg["protocol_sha256"],
        "started_at": dt.datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {},
        "raw_releases": [],
    }
    for rel in p["releases"]:
        raw = check_release(rel, [x for x in p["members"] if x["group"] == rel["group"]])
        filename = "announcement-" + rel["group"] + ".html.gz"
        (dest / filename).write_bytes(gzip.compress(raw, mtime=0))
        m["raw_releases"].append(
            dict(
                rel,
                file=filename,
                content_sha256=digest(raw),
                retrieved_at=dt.datetime.now(UTC).isoformat(timespec="seconds"),
            )
        )

    def save(key, filename, obj):
        m["files"][key] = f.write_json_gz(dest / filename, obj)

    for symbol in ["SPY"] + [x["symbol"] for x in p["members"]]:
        log = []
        try:
            obj = f.prices(symbol, p, log)
        except (ValueError, KeyError, TypeError, IndexError, subprocess.CalledProcessError) as exc:
            # Keep the original member and the missing rowset. No substitute modern ticker or assumed proceeds.
            command = exc.cmd if isinstance(exc, subprocess.CalledProcessError) else []
            obj = {
                "symbol": symbol,
                "currency": "USD",
                "bars": [],
                "splits": {},
                "raw_sources": log,
                "unavailable": {
                    "reason": type(exc).__name__,
                    "checked_at": dt.datetime.now(UTC).isoformat(timespec="seconds"),
                    "url": command[-1] if command and command[-1].startswith(f.MARKET) else f.MARKET + symbol,
                },
            }
        save("market:" + symbol, "market-" + symbol + ".json.gz", obj)
        print(symbol, "market", len(obj["bars"]), flush=True)
    original = f.fetch
    for x in p["members"]:
        symbol = x["symbol"]
        cache = {}

        def cached(url, log):
            if url not in cache:
                meta = []
                raw = original(url, meta)
                cache[url] = (raw, meta[0])
            raw, entry = cache[url]
            log.append(entry)
            return raw

        f.fetch = cached
        obj = f.filing_slice(x, p, [])
        save("sec:" + symbol, "sec-" + symbol + ".json.gz", obj)
        log = []
        first = p["filings_from"]
        last = str(dt.date.fromisoformat(p["phases"][-1]["end"]) + dt.timedelta(days=8))
        all_rows = f.filing_records(x, first, last, log)
        filtered = [r for r in all_rows if first <= r.get("filingDate", "") <= last]
        table = notice_table(x, filtered)
        save(
            "notices:" + symbol,
            "notices-" + symbol + ".json.gz",
            {"cik": x["cik"], "symbol": symbol, "raw_sources": log, "table": table},
        )
        print(
            symbol,
            "periodic",
            len(obj["meta"]["filings"]["recent"]["form"]),
            "8K",
            len(table["form"]),
            flush=True,
        )
    m["completed_at"] = dt.datetime.now(UTC).isoformat(timespec="seconds")
    (dest / "manifest.json").write_bytes(dump(m))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True)
    retrieve(ap.parse_args().output.resolve())
