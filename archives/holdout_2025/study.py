"""Registered offline holdout, evaluated with source code from the sealed policy archive."""

import argparse
from collections import Counter
import copy
import datetime as dt
import gzip
import json
from pathlib import Path
import sqlite3

import adaptive_learning as learning
import evidence_policy as evidence
import strategy_replay as r

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GROUP_NAMES = {
    "all": "全部十二家",
    "original_2020": "2020 年公告 · 六家",
    "feb_2024": "2024 年二月公告 · 两家",
    "nov_2024": "2024 年十一月公告 · 四家",
}


def read(folder, manifest, key):
    row = manifest["files"][key]
    raw = gzip.decompress((folder / row["file"]).read_bytes())
    if r.digest(raw) != row["content_sha256"]:
        raise ValueError("Frozen source changed: " + key)
    return json.loads(raw)


class Holdout(r.History):
    def __init__(self):
        self.protocol = json.loads((HERE / "protocol.json").read_bytes())
        self.calendar = json.loads((HERE / "sessions.json").read_bytes())
        self.members = {m["symbol"]: m for m in self.protocol["members"]}
        # The original six-member roster preserves its venue at announcement. The transfer predates the new window.
        self.members["HON"] = dict(self.members["HON"], exchange="Nasdaq")
        self.successor = dict(self.members["XOM"], cik=2115436, name="ExxonMobil Holdings Corporation")
        source = HERE / "sources"
        corporate = HERE / "corporate"
        self.manifest = json.loads((source / "manifest.json").read_bytes())
        self.actions = json.loads((corporate / "manifest.json").read_bytes())
        exhibits = json.loads((corporate / "exhibits.json").read_bytes())
        expected = r.digest((HERE / "protocol.json").read_bytes())
        if any(m["protocol_sha256"] != expected for m in (self.manifest, self.actions, exhibits)):
            raise ValueError("Source not registered for this protocol")
        self.actions["documents"].update(exhibits["documents"])
        self.successor_known = self.actions["successor_registration"]["acceptanceDateTime"]
        for doc in self.actions["documents"].values():
            if (
                doc.get("file")
                and r.digest(gzip.decompress((corporate / doc["file"]).read_bytes())) != doc["content_sha256"]
            ):
                raise ValueError("Action reference changed")
        for doc in self.manifest["raw_releases"]:
            if r.digest(gzip.decompress((source / doc["file"]).read_bytes())) != doc["content_sha256"]:
                raise ValueError("Announcement changed")
        until = self.protocol["phases"][0]["end"]
        end = until + "T23:59:59Z"
        self.notice_manifest = {"start": self.protocol["filings_from"], "end": until}
        binding = json.loads((r.ARCHIVE / "statement_bindings.json").read_bytes())
        self.markets = {}
        self.documents = {}
        self.notices = {}
        for s in ["SPY", *self.members]:
            m = read(source, self.manifest, "market:" + s)
            if m["symbol"] != s:
                raise ValueError("Wrong market symbol")
            self.markets[s] = [list(row) for row in m["bars"]]
            if s == "HON":
                # Vendor factors restored the historical input OHLCs. Legal parent share counts drive returns.
                factors = {"2025-10-30": (1.061, 1.0), "2026-06-29": (0.9535, 0.5)}
                for day, (vendor, legal) in factors.items():
                    hits = [row for row in self.markets[s] if row[0] == day]
                    if len(hits) != 1 or hits[0][4] != vendor:
                        raise ValueError("Unrecognized HON corporate action")
                    hits[0][4] = legal
            if s == "SPY":
                continue
            self.documents[s] = r.historical_facts(
                self.members[s], read(source, self.manifest, "sec:" + s), binding, end
            )
            self.notices[s] = read(source, self.manifest, "notices:" + s)["table"]
        self.new_documents = r.historical_facts(
            self.successor, read(corporate, self.actions, "sec:XOM_successor"), binding, end
        )
        self.new_notices = read(corporate, self.actions, "notices:XOM_successor")["table"]
        start = self.protocol["phases"][0]["start"]
        self.days = [d[0] for d in self.markets["SPY"] if d[0] < start] + r.exchange_sessions(
            self.protocol["phases"][0], self.calendar
        )
        self.prices = {s: {row[0]: row for row in seq} for s, seq in self.markets.items()}

    def bundle(self, day):
        view = self
        if "XOM" in self.members and r.time_at(day) >= dt.datetime.fromisoformat(
            self.successor_known.replace("Z", "+00:00")
        ):
            view = copy.copy(self)
            view.members = {**self.members, "XOM": self.successor}
            view.documents = {**self.documents, "XOM": self.new_documents}
            view.notices = {**self.notices, "XOM": self.new_notices}
        return r.History.bundle(view, day)


def databases(prior=None):
    states = {}
    for key in r.VARIANT_OPTIONS:
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if prior:
            prior[key].backup(db)
        else:
            db.execute("CREATE TABLE strategy_decisions(id TEXT PRIMARY KEY)")
            learning.initialize(db)
            evidence.initialize(db)
        states[key] = db
    return states


def warm(p):
    historian = r.History()
    if list(historian.members) != p["prior_training"]["symbols"]:
        raise ValueError("Unregistered prior universe")
    prior = databases()
    phase = dict(id="train", start=p["prior_training"]["start"], end=p["prior_training"]["end"])
    pairs = sorted(pair for items in r.partition(historian).values() for pair in items)
    cal = json.loads((r.ARCHIVE / "sessions.json").read_bytes())
    summary = r.phase_run(historian, phase, pairs, prior, cal, [])
    for db in prior.values():
        db.commit()
    return prior, summary


def collect_examples(details):
    groups = {"original_2020", "feb_2024", "nov_2024"}
    rows = sorted(
        (d["decision_at"], cohort, row["symbol"], d, row)
        for cohort, part in details.items()
        if cohort in groups
        for d in part["decisions"]
        if d["variant"] == "full"
        for row in d["rows"]
    )
    result = {}
    for _, cohort, symbol, d, row in rows:
        label = row["label"]
        if (
            not row["within_phase"]
            or row["forecast63"] is None
            or not row["source_url"]
            or not row["accession"]
        ):
            continue
        hit = label["success"]
        if hit in result:
            continue
        result[hit] = {
            "kind": "exceeded_cost" if hit else "did_not_exceed_cost",
            "cohort": cohort,
            "symbol": symbol,
            "decision_at": d["decision_at"],
            "as_of": d["as_of"],
            "forecast63": row["forecast63"],
            "probability": row["probability"],
            "probability_status": row["probability_status"],
            "filing_url": row["source_url"],
            "accession": row["accession"],
            "period_end": row["period_end"],
            "available_at": row["source_available_at"],
            "observed_inputs": row["actual_inputs"],
            "price_source": f"https://finance.yahoo.com/quote/{symbol}/history/",
            "benchmark_source": "https://finance.yahoo.com/quote/SPY/history/",
            **label,
        }
    return [result[k] for k in (True, False) if k in result]


def build():
    h = Holdout()
    p = h.protocol
    phase = p["phases"][0]
    prior, training = warm(p)
    cohorts = []
    details = {}
    curves = {}
    for group, members in p["cohorts"].items():
        sample = copy.copy(h)
        sample.members = {s: h.members[s] for s in members}
        states = databases(prior)
        try:
            evidence_log = []
            s = r.phase_run(sample, phase, r.partition(sample)["test"], states, h.calendar, evidence_log)
            detail = evidence_log[0]
            # These ex-post label reasons and legal exit dates never enter the policy or its calibration.
            for decision in detail["decisions"]:
                for row in decision["rows"]:
                    if row["symbol"] != "WBA":
                        continue
                    label = row["label"]
                    if label["entry"] and label["entry"] >= "2025-08-28":
                        label.update(
                            status="delisted_before_entry", target=None, reason="入场前原普通股已停止交易。"
                        )
                    else:
                        label["reason"] = (
                            "持有窗口跨越退市；起始报价及或有结算金额缺失。"
                            if (label.get("target") or "") >= "2025-08-28"
                            else "退市前历史开收盘缺失。"
                        )
            details[group] = detail
        finally:
            for db in states.values():
                db.close()
        gaps = s.pop("coverage_gaps")
        counts = Counter(g["symbol"] for g in gaps)
        legal_rows = [r for d in detail["decisions"] if d["variant"] == "full" for r in d["rows"]]
        labels = Counter(row["label"]["status"] for row in legal_rows)
        scored = [row for row in legal_rows if row["forecast63"] is not None]
        matured = [row for row in scored if row["within_phase"]]
        windows = sorted({(row["label"]["target"], row["label"]["entry"]) for row in matured})
        last_end = ""
        nonoverlapping = 0
        for end, start in windows:
            if start > last_end:
                nonoverlapping += 1
                last_end = end
        s["calibration"].update(
            scored_by_symbol=dict(Counter(row["symbol"] for row in scored)),
            matured_by_symbol=dict(Counter(row["symbol"] for row in matured)),
            max_nonoverlapping_windows=nonoverlapping,
        )
        attributable = all(v["return_pct"] is not None for v in s["variants"] if v["id"] in r.VARIANT_OPTIONS)
        if not attributable:
            s["ablation"]["detail"] = "整组存在未解决的报价或退出权益，交易收益差异无法识别。"
        s.update(
            id=group,
            name=GROUP_NAMES[group],
            symbols=members,
            status="computed" if attributable else "unidentified",
            coverage={
                "missing_by_symbol": dict(counts),
                "wba_pre_exit_missing": sum(x["symbol"] == "WBA" and x["date"] < "2025-08-28" for x in gaps),
                "wba_post_exit_no_listed_quote": sum(
                    x["symbol"] == "WBA" and x["date"] >= "2025-08-28" for x in gaps
                ),
                "includes_starting_reference": min((x["date"] for x in gaps), default=phase["start"])
                < phase["start"],
                "first_missing": min((x["date"] for x in gaps), default=None),
                "asof_symbol_observations": len(legal_rows),
                "labels": dict(labels),
                "reason": "WBA 历史行情在固定供应商缺失，现金合并对价另有金额未确定的权益。"
                if "WBA" in counts
                else None,
            },
        )
        books = {k: dict(zip(b["dates"], b["equity"])) for k, b in detail["books"].items()}
        days = r.exchange_sessions(phase, h.calendar)
        curves[group] = [{"date": r.partition(sample)["test"][0][0], **{k: p["start_capital"] for k in books}}]
        curves[group].extend(
            {"date": day, **{k: points.get(day) for k, points in books.items()}} for day in days
        )
        s["periods"] = []
        opening = curves[group][0]
        for year in sorted({day[:4] for day in days}):
            points = [row for row in curves[group][1:] if row["date"].startswith(year)]
            variants = []
            for key in books:
                path = [row[key] for row in points]
                complete = opening[key] is not None and all(x is not None for x in path)
                variants.append(
                    {
                        "id": key,
                        "opening_equity": opening[key],
                        "closing_equity": points[-1][key],
                        **r.metrics(path if complete else [], opening[key]),
                    }
                )
            s["periods"].append(
                {
                    "year": year,
                    "start": points[0]["date"],
                    "end": points[-1]["date"],
                    "base_date": opening["date"],
                    "session_count": len(points),
                    "variants": variants,
                }
            )
            opening = points[-1]
        cohorts.append(s)
    for db in prior.values():
        db.close()
    dates = [x for x in p["releases"]]
    corp = h.actions["documents"]
    sources = [
        {"label": f"{item['announced']} 道指调整公告", "url": item["url"], "date": item["announced"]}
        for item in dates
    ]
    sources += [
        {
            "label": "SEC 申报与财务事实",
            "url": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
        },
        {"label": "SPY 开收盘历史", "url": "https://finance.yahoo.com/quote/SPY/history/"},
    ]
    codes = {
        "wba_final_release": "WBA 现金收购完成",
        "wba_contingent": "收购方更新或有权益",
        "hon_oct_exchange": "HON 分派 Solstice",
        "hon_june": "交易所核定并股与实物分派",
        "xom_filing_issuer": "XOM 新发行人一换一",
    }
    for key, label in codes.items():
        sources.append({"label": label, "url": corp[key]["url"]})
    controls = {
        "wba": {
            "ceased_trading_before_open": "2025-08-28",
            "cash_per_share": 11.45,
            "right_per_share": 1,
            "right_max_usd": 3.0,
            "right_settled_value": None,
            "quote_missing": True,
            "source_url": corp["wba_close"]["url"],
            "issuer_source_url": corp["wba_final_release"]["url"],
            "right_source_url": corp["wba_contingent"]["url"],
        },
        "hon": {
            "2025-10-30": {"vendor_factor": 1.061, "share_factor": 1.0, "distributed_shares_per_parent": 0.25},
            "2026-06-29": {"vendor_factor": 0.9535, "share_factor": 0.5, "distributed_shares_per_parent": 0.5},
            "price_only": True,
            "sources": [corp["hon_oct_exchange"]["url"], corp["hon_june"]["url"]],
        },
        "xom": {
            "predecessor_cik": 34088,
            "successor_cik": 2115436,
            "share_ratio": 1,
            "source_url": corp["xom_conversion"]["url"],
            "issuer_source_url": corp["xom_filing_issuer"]["url"],
            "successor_available_at": h.successor_known,
        },
    }
    reg = json.loads((HERE / "registration.json").read_bytes())
    curves = r.published(
        {
            "protocol_id": p["id"],
            "cutoff": phase["end"],
            "currency": "USD",
            "initial_cash": p["start_capital"],
            "cohorts": curves,
        }
    )
    full = r.published(details)
    sourcesig = {
        "protocol_sha256": reg["protocol_sha256"],
        "prior_summary_sha256": reg["prior_summary_sha256"],
        "prior_details_sha256": reg["prior_details_sha256"],
        "kernel_sha256": p["kernel_sha256"],
        "source_manifest_sha256": r.digest((HERE / "sources/manifest.json").read_bytes()),
        "corporate_manifest_sha256": r.digest((HERE / "corporate/manifest.json").read_bytes()),
        "exhibits_sha256": r.digest((HERE / "corporate/exhibits.json").read_bytes()),
        "details_sha256": r.digest(r.canonical(full)),
        "curves_sha256": r.digest(r.canonical(curves) + b"\n"),
        "study_sha256": r.digest(Path(__file__).read_bytes()),
    }
    s = {
        "status": "ready",
        "coverage_status": "partial" if any(x["status"] == "unidentified" for x in cohorts) else "complete",
        "protocol_id": p["id"],
        "policy_version": p["policy_version"],
        "registered_at": p["registered_at"],
        "retrieved_at": h.manifest["completed_at"],
        "start": phase["start"],
        "cutoff": phase["end"],
        "universe": {
            "count": len(p["members"]),
            "members": p["members"],
            "scope": p["scope"],
            "releases": dates,
        },
        "training": {
            "start": training["start"],
            "end": training["end"],
            "calibration_cutoff": r.partition(h)["test"][0][0],
            "symbols": p["prior_training"]["symbols"],
            "pre_holdout_forecasts": training["calibration"]["forecast_count"],
            "matured_training_labels": training["calibration"]["observed_labels"],
            "cross_boundary_excluded": training["calibration"]["purged"],
        },
        "cohorts": cohorts,
        "examples": collect_examples(details),
        "sources": sources,
        "corporate_actions": controls,
        "fingerprints": sourcesig,
        "measurement": p["measurement"],
        "limitations": [
            p["vintage"],
            p["corporate_actions"],
            p["scope"],
            "不同队列共用时段、SPY 和训练先验。相互重叠的 63 日标签不能算独立试验。相同现金路径无法识别策略的收益贡献。",
        ],
        "conclusion": "全十二家公司保留原始成员。WBA 的历史开收盘与或有权益无法完整核验，整组绩效缺失。已完整取价的预登记公告批次分别列示。",
    }
    return r.published(s), curves, full


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    s, c, d = build()
    for file, raw, compressed in [
        (ROOT / "data/holdout.json", r.canonical(s) + b"\n", False),
        (ROOT / "data/holdout_curves.json", r.canonical(c) + b"\n", False),
        (HERE / "observations.json.gz", r.canonical(d), True),
    ]:
        if args.build:
            temp = file.with_suffix(".partial")
            temp.write_bytes(gzip.compress(raw, mtime=0) if compressed else raw)
            temp.replace(file)
        elif (gzip.decompress(file.read_bytes()) if compressed else file.read_bytes()) != raw:
            raise ValueError("Frozen output differs: " + file.name)
    print("Built" if args.build else "Verified", s["protocol_id"], s["fingerprints"]["details_sha256"])


if __name__ == "__main__":
    main()
