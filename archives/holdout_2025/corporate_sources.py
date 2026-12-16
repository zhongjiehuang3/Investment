"""Archive primary corporate actions that affect registered identifiers and the price convention."""

import argparse
import datetime as dt
import gzip
import json
import subprocess
from pathlib import Path
from fetch import UTC, digest, dump, notice_table, snapshot

REFERENCES = {
    "wba_close": "https://www.sec.gov/Archives/edgar/data/1618921/000119312525190603/d87240d8k.htm",
    "wba_terms": "https://corporate.walgreens.com/news-and-stories/press-releases/2025/wba-definitive-agreement-acquired-by-sycamore-partners/",
    "wba_contingent": "https://www.sycamorepartners.com/news-article/villagemd-enters-into-definitive-agreements-to-sell-substantially-all-its-operations",
    "hon_oct": "https://investor.honeywell.com/news-releases/news-release-details/honeywell-completes-spin-solstice-advanced-materials",
    "hon_june": "https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-399",
    "hon_reverse": "https://investor.honeywell.com/reverse-stock-split",
    "hon_venue": "https://www.honeywell.com/us/en/news/press-releases/2021/04/honeywell-announces-transfer-of-stock-exchange-listing-to-nasdaq",
    "xom_conversion": "https://www.sec.gov/Archives/edgar/data/2115436/000119312526291990/d71068d8k12b.htm",
    "xom_ir": "https://investor.exxonmobil.com/company-information/press-releases/detail/1206/exxonmobil-announces-planned-effective-date-for-move-to",
}


EXHIBITS = {
    "wba_final_release": "https://www.sycamorepartners.com/news-article/sycamore-partners-completes-acquisition-of-walgreens-boots-alliance",
    "hon_oct_exchange": "https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2025-559",
    "xom_filing_issuer": "https://investor.exxonmobil.com/sec-filings/all-sec-filings/content/0001193125-26-291990/d71068d8k12b.htm",
}


def documents(dest, references, ua):
    out = {}
    for key, url in references.items():
        response = subprocess.run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--max-time",
                "25",
                "--fail",
                "--retry",
                "1",
                "--user-agent",
                ua,
                url,
            ],
            capture_output=True,
        )
        doc = {"url": url, "retrieved_at": dt.datetime.now(UTC).isoformat(timespec="seconds")}
        if response.returncode == 0:
            filename = key + ".html.gz"
            (dest / filename).write_bytes(gzip.compress(response.stdout, mtime=0))
            doc.update(file=filename, content_sha256=digest(response.stdout))
        else:
            doc["archive_status"] = "source_link_only"
        out[key] = doc
    return out


def retrieve(dest):
    p, reg, f = snapshot()
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise ValueError("Use an empty destination")
    manifest = {"protocol_sha256": reg["protocol_sha256"], "files": {}, "documents": {}}
    manifest["documents"] = documents(dest, REFERENCES, f.UA)
    x = dict(
        next(a for a in p["members"] if a["symbol"] == "XOM"),
        cik=2115436,
        name="ExxonMobil Holdings Corporation",
    )
    fobj = f.filing_slice(x, p, [])
    manifest["files"]["sec:XOM_successor"] = f.write_json_gz(dest / "sec-XOM-successor.json.gz", fobj)
    log = []
    rows = f.filing_records(x, p["filings_from"], p["phases"][-1]["end"], log)
    base = [r for r in rows if r["accessionNumber"] == "0001193125-26-291990"]
    if len(base) != 1 or base[0]["form"] != "8-K12B":
        raise ValueError("Successor registration accession missing")
    manifest["successor_registration"] = {
        k: base[0][k]
        for k in (
            "accessionNumber",
            "filingDate",
            "acceptanceDateTime",
            "reportDate",
            "form",
            "primaryDocument",
        )
    }
    manifest["files"]["notices:XOM_successor"] = f.write_json_gz(
        dest / "notices-XOM-successor.json.gz",
        {
            "cik": x["cik"],
            "symbol": "XOM",
            "raw_sources": log,
            "table": notice_table(
                x, [r for r in rows if p["filings_from"] <= r["filingDate"] <= p["phases"][-1]["end"]]
            ),
        },
    )
    (dest / "manifest.json").write_bytes(dump(manifest))
    print({k: v.get("archive_status", "archived") for k, v in manifest["documents"].items()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--exhibits", action="store_true")
    args = ap.parse_args()
    dest = args.output.resolve()
    if args.exhibits:
        if (dest / "exhibits.json").exists():
            raise ValueError("Use an unpopulated supplement")
        _, reg, f = snapshot()
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "exhibits.json").write_bytes(
            dump({"protocol_sha256": reg["protocol_sha256"], "documents": documents(dest, EXHIBITS, f.UA)})
        )
    else:
        retrieve(dest)
