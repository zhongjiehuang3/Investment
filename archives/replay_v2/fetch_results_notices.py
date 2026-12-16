"""Freeze the complete SEC 8-K/8-K/A index slice for each original replay issuer."""

import argparse
import datetime as dt
import json
from pathlib import Path

from fetch import HERE, UTC, filing_records, sha, write_json_gz


COLUMNS = (
    "accessionNumber",
    "form",
    "primaryDocument",
    "filingDate",
    "reportDate",
    "acceptanceDateTime",
    "items",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="a new or empty retrieval directory")
    dest = parser.parse_args().output.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise SystemExit("Use an empty directory to keep earlier source vintages.")
    protocol_file = HERE / "protocol.json"
    p = json.loads(protocol_file.read_bytes())
    first, last = p["warmup"], p["phases"][-1]["end"]
    first_filed = str(dt.date.fromisoformat(first) - dt.timedelta(days=8))
    last_filed = str(dt.date.fromisoformat(last) + dt.timedelta(days=8))
    manifest = {"protocol_sha256": sha(protocol_file.read_bytes()), "start": first, "end": last, "files": {}}
    for member in p["members"]:
        symbol, cik = member["symbol"], member["cik"]
        sources = []
        rows = {}
        for row in filing_records(member, first_filed, last_filed, sources):
            if (
                row.get("form") not in {"8-K", "8-K/A"}
                or not first_filed <= row.get("filingDate", "") <= last_filed
            ):
                continue
            projected = {field: row.get(field) for field in COLUMNS}
            old = rows.setdefault(row["accessionNumber"], projected)
            if old != projected:
                raise ValueError("Conflicting SEC index metadata: " + row["accessionNumber"])
        if not rows:
            raise ValueError("Empty 8-K index slice: " + symbol)
        ordered = sorted(rows.values(), key=lambda row: (row["filingDate"], row["accessionNumber"]))
        table = {field: [r[field] for r in ordered] for field in COLUMNS}
        obj = {"symbol": symbol, "cik": cik, "raw_sources": sources, "table": table}
        manifest["files"][symbol] = write_json_gz(dest / f"notices-{symbol}.json.gz", obj)
        print(symbol, len(rows), "8-K originals and amendments", flush=True)
    manifest["completed_at"] = dt.datetime.now(UTC).isoformat(timespec="seconds")
    (dest / "notices-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
