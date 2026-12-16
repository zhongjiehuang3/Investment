"""Auditable historical research. The web service only reads a precomputed summary."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import datetime as dt
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from statistics import mean, stdev
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "archives" / "replay_v2"
SUMMARY = ROOT / "data" / "strategy_replay_v2.json"
NY = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
VARIANTS = {
    "full": "完整策略",
    "no_evidence": "关闭经营证据",
    "no_learning": "关闭学习，采用弃答先验",
    "spy_100": "100% SPY",
    "spy_70": "70% SPY / 30% 现金",
    "cash": "现金",
}
VARIANT_OPTIONS = {"full": (True, True), "no_evidence": (False, True), "no_learning": (True, False)}


def report():
    """No network, policy computation, personal accounts or write access at request time."""
    try:
        obj = json.loads(SUMMARY.read_text())
        if obj["status"] == "ready" and obj["phases"] and obj["protocol_id"]:
            return obj
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {
        "status": "unavailable",
        "phases": [],
        "examples": [],
        "limitations": ["历史档案报告尚未核验或不可读。"],
    }


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def published(obj):
    """Freeze numeric output after every forecast, label, allocation and eligibility decision."""
    if type(obj) is float:
        if not math.isfinite(obj):
            raise ValueError("Non-finite replay output")
        number = Decimal(str(obj))
        with localcontext() as context:
            context.prec = max(28, number.adjusted() + 14)
            number = number.quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN)
        return float(number) if number else 0.0
    if isinstance(obj, dict):
        return {key: published(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [published(value) for value in obj]
    return obj


def time_at(day, hour=16, minute=40):
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour, minute), NY).astimezone(UTC)


def iso(when):
    return when.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def records(table):
    if len({len(values) for values in table.values()}) > 1:
        raise ValueError("Inconsistent SEC filing column lengths")
    return [dict(zip(table, values)) for values in zip(*table.values())]


def archive_file(manifest, key):
    entry = manifest["files"][key]
    raw = gzip.decompress((ARCHIVE / entry["file"]).read_bytes())
    if digest(raw) != entry["content_sha256"]:
        raise ValueError("Frozen source mismatch: " + key)
    return json.loads(raw)


def audited_year(facts, filing, symbol, bindings):
    import decision_sources as sec

    row = sec._year(facts, filing, symbol)
    expected = bindings["rows"].get(symbol, {}).get(filing["accession"])
    if expected is not None:
        values = [sec._fact_values(facts, filing, k) for k in bindings["tags"]]
        if not all(v is not None for v in values) or [v[0] for v in values] != expected:
            raise ValueError("Frozen statement cross-check failed: " + filing["accession"])
        row.update(securities=expected[0], debt=expected[1] + expected[2])
        loc = bindings["locators"][symbol]
        row["definitions"].update(
            securities=bindings["tags"][0] + " · " + loc, debt=" + ".join(bindings["tags"][1:]) + " · " + loc
        )
        row["missing"] = [k for k in sec.DATA_KEYS if row.get(k) is None]
    return row


def historical_facts(member, source, bindings, cutoff):
    import decision_sources as sec
    import opportunity_sources as events_api

    s, cik = member["symbol"], member["cik"]
    meta = source["meta"]
    # Ticker/read-through identity comes from the original membership release, never today's SEC list.
    meta = dict(meta, tickers=[s], exchanges=[member["exchange"]])
    facts = source["companyfacts"]
    table = meta["filings"]["recent"]
    forms = sec._filings_from(table, cik, cutoff)
    first = {}
    for f in sorted(forms, key=lambda r: (r["available_at"], r["accession"])):
        first.setdefault(f["end"], f)
    years = [
        audited_year(facts["facts"].get("us-gaap", {}), f, s, bindings)
        for f in sorted(first.values(), key=lambda r: r["end"])
    ]
    measurements = {}
    events = {}
    issues = Counter()
    company = [s, cik, member["name"], member["exchange"]]
    for row in records(table):
        if row["form"] not in ("10-K", "10-Q"):
            continue
        accepted = events_api.timestamp(row.get("acceptanceDateTime"))
        if not accepted:
            filed = dt.date.fromisoformat(row["filingDate"]) + dt.timedelta(days=1)
            accepted = dt.datetime.combine(filed, dt.time(), NY).astimezone(UTC)
        if iso(accepted) > cutoff:
            continue
        filing = {
            "cik": cik,
            "accession": row["accessionNumber"],
            "form": row["form"],
            "period_end": row["reportDate"],
            "filed_at": row["filingDate"],
            "source_url": sec._document_url(cik, row["accessionNumber"], row["primaryDocument"]),
        }
        hit, audit = events_api.verify_filing(company, filing, meta, facts, iso(accepted))
        issues[audit["status"]] += 1
        for rows, cache in ((hit, events), (audit.get("measurements", []), measurements)):
            for item in rows:
                old = cache.setdefault(item["id"], item)
                if old != item:
                    raise ValueError("Conflicting evidence identity: " + item["id"])
    return {
        "years": years,
        "events": list(events.values()),
        "measurements": list(measurements.values()),
        "filing_audit": dict(issues),
    }


def market_slice(rowset, day):
    """Rebuild split comparability on the decision day's own share basis."""
    factor = 1.0
    bars = []
    opens = []
    for d, opening, closing, volume, split in reversed(rowset):
        if d > day:
            continue
        if positive(closing):
            bars.append([d, closing, closing / factor, volume, split])
        if positive(opening):
            opens.append([d, opening / factor])
        factor *= split
    return list(reversed(bars)), list(reversed(opens))


def notice_fields(member, table, eligible, stamp, archive_span):
    import opportunity_sources as origin

    symbol, cik = member["symbol"], member["cik"]
    company = (symbol, cik, member["name"], member["exchange"])
    # Every submissions shard intersecting the bounded filing window was merged before filtering.
    metadata = {
        "cik": cik,
        "tickers": [symbol],
        "exchanges": [member["exchange"]],
        "filings": {"recent": table},
    }
    index = origin.results_notice_index(company, metadata, stamp)
    normalized = max(
        (r for r in eligible if r["metric"] == "operating_margin" and r["verification"] == "verified"),
        key=lambda r: (r["period_end"], r["available_at"], r["accession"]),
        default=None,
    )
    coverage = origin.results_notice_coverage(index, normalized)
    notice = origin.pending_results_notice(index["notices"], normalized, stamp)
    # A positive within-window notice remains actionable even when no comparable statement exists.
    # An empty bounded history alone cannot prove the absence of an earlier outstanding release.
    first = archive_span["start"]
    if not first <= stamp[:10] <= archive_span["end"] or not (
        (normalized and normalized["available_at"][:10] >= first)
        or (notice and notice["available_at"][:10] >= first)
    ):
        coverage = "partial"
    return {
        "normalized_results_filing": (
            {
                k: normalized[k]
                for k in (
                    "symbol",
                    "cik",
                    "accession",
                    "period_end",
                    "form",
                    "available_at",
                    "observed_at",
                    "source_url",
                    "filed_at",
                )
            }
            if normalized
            else None
        ),
        "results_notices_coverage": coverage,
        "results_notices_checked_at": stamp if coverage == "checked" else None,
        "results_notices_read_at": stamp,
        "results_notices_count": len(index["notices"]),
        "recent_results_notice": notice,
    }


class History:
    def __init__(self):
        self.protocol = json.loads((ARCHIVE / "protocol.json").read_text())
        self.manifest = json.loads((ARCHIVE / "manifest.json").read_text())
        self.notice_manifest = json.loads((ARCHIVE / "notices-manifest.json").read_text())
        protocol_hash = digest((ARCHIVE / "protocol.json").read_bytes())
        if any(m["protocol_sha256"] != protocol_hash for m in (self.manifest, self.notice_manifest)):
            raise ValueError("Registered protocol changed after retrieval")
        bindings = json.loads((ARCHIVE / "statement_bindings.json").read_text())
        self.members = {m["symbol"]: m for m in self.protocol["members"]}
        self.markets = {}
        self.documents = {}
        self.notices = {}
        end = self.protocol["phases"][-1]["end"] + "T23:59:59Z"
        for s in ["SPY", *self.members]:
            m = archive_file(self.manifest, "market:" + s)
            self.markets[s] = m["bars"]
            if s != "SPY":
                self.documents[s] = historical_facts(
                    self.members[s], archive_file(self.manifest, "sec:" + s), bindings, end
                )
                obj = archive_file(self.notice_manifest, s)
                if obj["symbol"] != s or obj["cik"] != self.members[s]["cik"]:
                    raise ValueError("Wrong issuer for frozen results notice index: " + s)
                self.notices[s] = obj["table"]
        calendar = json.loads((ARCHIVE / "sessions.json").read_text())
        first_day = self.protocol["phases"][0]["start"]
        self.days = [row[0] for row in self.markets["SPY"] if row[0] < first_day]
        for phase in self.protocol["phases"]:
            self.days.extend(exchange_sessions(phase, calendar))
        self.prices = {s: {row[0]: row for row in rows} for s, rows in self.markets.items()}

    def bundle(self, day):
        stamp = iso(time_at(day))
        result = {
            "assets": {},
            "events": [],
            "measurements": [],
            "collected_at": stamp,
            "universe": {"source_url": self.protocol["universe_source"], "event_selected": []},
            "observation_mode": "historical_reconstruction",
        }
        for s in ["SPY", *self.members]:
            bars, opens = market_slice(self.markets[s], day)
            a = {
                "symbol": s,
                "bars": bars,
                "opens": opens,
                "price_url": f"https://finance.yahoo.com/quote/{s}/history/",
                "stale": False,
            }
            if s == "SPY":
                result["benchmark"] = a
                continue
            m = self.members[s]
            f = self.documents[s]
            a.update(m)
            a.update(
                years=[r for r in f["years"] if r["available_at"] <= stamp],
                financials_checked_at=stamp,
                source_url=f"https://www.sec.gov/edgar/browse/?CIK={m['cik']}",
            )
            measured = [
                x for x in f["measurements"] if x["available_at"] <= stamp and x["observed_at"] <= stamp
            ]
            result["measurements"].extend(measured)
            result["events"].extend(
                x for x in f["events"] if x["available_at"] <= stamp and x["observed_at"] <= stamp
            )
            a.update(notice_fields(m, self.notices[s], measured, stamp, self.notice_manifest))
            result["assets"][s] = a
        return result


def security_label(history, symbol, decision_day, horizon=63):
    i = bisect_right(history.days, decision_day)
    days = history.days[i : i + horizon]
    if len(days) != horizon:
        return {"status": "pending", "entry": days[0] if days else None, "target": None}
    start, end = days[0], days[-1]
    panel = {}
    for s in (symbol, "SPY"):
        rows = [history.prices[s].get(d) for d in days]
        if any(r is None or not positive(r[1]) or not positive(r[2]) or not positive(r[4]) for r in rows):
            return {
                "status": "unidentified",
                "entry": start,
                "target": end,
                "reason": "共同持有窗口有未解释的停牌、缺失报价或未知退出价值",
            }
        factor = math.prod(Decimal(str(r[4])) for r in rows[1:])
        panel[s] = (Decimal(str(rows[-1][2])) * factor, Decimal(str(rows[0][1])))
    sc, so = panel[symbol]
    bc, bo = panel["SPY"]
    beats = (sc * bo - bc * so) > Decimal(str(history.protocol["target_excess"])) * so * bo
    panel = {s: float(close / opening - 1) for s, (close, opening) in panel.items()}
    diff = panel[symbol] - panel["SPY"]
    return {
        "status": "observed",
        "entry": start,
        "target": end,
        "stock_return": panel[symbol],
        "benchmark_return": panel["SPY"],
        "gross_excess": diff,
        "success": beats,
    }


def partition(history):
    phases = history.protocol["phases"]
    months = {}
    for i in range(1, len(history.days)):
        prior, day = history.days[i - 1 : i + 1]
        if prior[:7] != day[:7]:
            months[day[:7]] = (prior, day)
    return {p["id"]: [pair for pair in months.values() if p["start"] <= pair[1] <= p["end"]] for p in phases}


def usable_label(label, phase):
    return label["status"] == "observed" and phase["start"] <= label["entry"] <= label["target"] <= phase["end"]


def execution(cash, holdings, target, opening, policy):
    """Compute every leg before moving the paper book; buying must cover actual slippage and fees."""
    after = cash
    fees = slip = 0.0
    tickets = []
    for symbol in sorted(set(holdings) | set(target)):
        quantity = target.get(symbol, 0) - holdings.get(symbol, 0)
        if not quantity:
            continue
        px = opening.get(symbol)
        if not positive(px):
            return None
        fill = px * (1 + math.copysign(policy["slippage_bps"] / 10000, quantity))
        notional = quantity * fill
        fee = policy["fee_fixed"] + abs(notional) * policy["fee_bps"] / 10000
        after -= notional + fee
        fees += fee
        slip += abs(fill - px) * abs(quantity)
        tickets.append({"symbol": symbol, "signed_quantity": quantity, "open": px, "fill": fill, "fee": fee})
    if after < -0.000001 or any(v < 0 for v in target.values()):
        return None
    return max(0, after), {s: q for s, q in target.items() if q > 0}, fees, slip, tickets


def benchmark_target(cash, holdings, weight, prior_close, opening, policy):
    if not positive(opening) or not positive(prior_close):
        return None
    old = holdings.get("SPY", 0)
    prior_stock = old * prior_close
    # Freeze a dollar instruction at the previous close. The auction only converts it to funded whole shares.
    signed_budget = (cash + prior_stock) * weight - prior_stock
    if signed_budget > 0:
        each = opening * (1 + policy["slippage_bps"] / 10000) * (1 + policy["fee_bps"] / 10000)
        target = old + max(0, math.floor((min(cash, signed_budget) - policy["fee_fixed"]) / each))
    else:
        target = old - min(old, math.floor(-signed_budget / opening))
    return {"SPY": target} if target else {}


def metrics(values, capital):
    if not values:
        return dict(return_pct=None, annualized_return=None, max_drawdown=None, drawdown=None, sharpe=None)
    peak = capital
    worst = 0.0
    prev = capital
    daily = []
    for x in values:
        if not positive(x):
            return metrics([], capital)
        peak = max(peak, x)
        worst = min(worst, x / peak - 1)
        daily.append(x / prev - 1)
        prev = x
    deviation = stdev(daily) if len(daily) > 1 else 0
    return dict(
        return_pct=prev / capital - 1,
        annualized_return=(prev / capital) ** (252 / len(daily)) - 1,
        max_drawdown=worst,
        drawdown=worst,
        sharpe=math.sqrt(252) * mean(daily) / deviation if deviation > 0 else None,
    )


def exchange_sessions(phase, calendar):
    day = dt.date.fromisoformat(phase["start"])
    end = dt.date.fromisoformat(phase["end"])
    out = []
    while day <= end:
        if day.weekday() < 5 and day.strftime("%m-%d") not in calendar["closures"][str(day.year)]:
            out.append(day.isoformat())
        day += dt.timedelta(days=1)
    return out


def unknown_prices(history, days, symbols):
    return [
        {"symbol": s, "date": d}
        for s in symbols
        for d in days
        if (row := history.prices[s].get(d)) is None
        or not positive(row[1])
        or not positive(row[2])
        or not positive(row[4])
    ]


def strategy_fill(book, outcome, candidates, day, history, policy):
    from strategy_book import risk_check

    targets, risk = outcome
    held = book["held"]
    symbols = set(held) | set(targets)
    by = {c["symbol"]: c for c in candidates}
    opening = {s: history.prices[s][day][1] for s in symbols}
    for s in symbols:
        change = targets.get(s, 0) - held.get(s, 0)
        if not change:
            continue
        proof = (by[s].get("chain") or {}).get("proof") or {}
        expiry = proof.get("valid_until")
        if (
            not expiry
            or expiry < iso(time_at(day, 9, 30))
            or history.prices[s][day][4] != 1
            or not positive(by[s].get("liquidity"))
            or abs(change) * opening[s] > policy["max_participation"] * by[s]["liquidity"]
        ):
            return None
    result = execution(book["cash"], held, targets, opening, policy)
    if result:
        free, positions, *_ = result
        total = free + sum(positions[s] * opening[s] for s in positions)
        if risk_check(
            {s: q * opening[s] / total for s, q in positions.items()},
            {"candidates": candidates, "risk": risk},
        ):
            return None
    return result


def phase_run(history, phase, pairs, states, calendar, artifact):
    import adaptive_learning as learning
    import evidence_policy as evidence
    import strategy_v2 as v2

    policy = v2.POLICY
    capital = policy["initial_cash"]
    days = exchange_sessions(phase, calendar)
    gaps = unknown_prices(history, days, ["SPY", *history.members])
    by_entry = {entry: prior for prior, entry in pairs}
    books = {
        k: {
            "cash": capital,
            "held": {},
            "nav": [],
            "fees": 0.0,
            "slippage": 0.0,
            "trades": 0,
            "rejections": 0,
            "tickets": [],
        }
        for k in VARIANTS
    }
    stats = {k: Counter() for k in VARIANT_OPTIONS}
    calibration = {}
    predictions = {k: [] for k in VARIANT_OPTIONS}
    phase_records = []
    blocked = {k: False for k in VARIANTS}
    missing_days = {g["date"] for g in gaps}
    missing_spy = {g["date"] for g in gaps if g["symbol"] == "SPY"}
    for day in days:
        prior_holdings = {key: dict(book["held"]) for key, book in books.items()}
        for book in books.values():
            for s in list(book["held"]):
                if (row := history.prices[s].get(day)) and positive(row[4]):
                    book["held"][s] *= row[4]
        if day in by_entry:
            prior = by_entry[day]
            missing_reference = unknown_prices(history, [prior], ["SPY", *history.members])
            if missing_reference:
                gaps.extend(x for x in missing_reference if x not in gaps)
                for key in VARIANT_OPTIONS:
                    blocked[key] = True
                if any(x["symbol"] == "SPY" for x in missing_reference):
                    blocked["spy_100"] = blocked["spy_70"] = True
            when = time_at(prior)
            bundle = history.bundle(prior)
            label_end_index = bisect_right(history.days, prior) + history.protocol["horizon_sessions"] - 1
            cutoff_purged = label_end_index >= len(history.days) or history.days[label_end_index] > phase["end"]
            for variant, (use_evidence, use_learning) in VARIANT_OPTIONS.items():
                db = states[variant]
                learning.import_prices(db, bundle, when)
                learning.advance(db, when)
                evidence.check(db, bundle, when)
                if phase["id"] == "train" or variant not in calibration:
                    calibration[variant] = learning.context(db, when)
                inputs = {**calibration[variant], "operating_control": evidence.operating_control(db, when)}
                _, candidates, series, _ = v2.research(
                    bundle, when, inputs, use_evidence=use_evidence, use_learning=use_learning
                )
                book = books[variant]
                free = book["cash"]
                score = stats[variant]
                ident = phase["id"] + "-" + prior + "-" + variant
                db.execute("INSERT INTO strategy_decisions(id) VALUES(?)", (ident,))
                if use_evidence:
                    evidence.freeze(db, ident, candidates, when)
                frozen = {
                    "phase": phase["id"],
                    "variant": variant,
                    "as_of": prior,
                    "entry": day,
                    "decision_at": iso(when),
                    "calibration_as_of": iso(when) if phase["id"] == "train" else iso(time_at(pairs[0][0])),
                    "calibration_status": inputs.get("status"),
                    "operating_controls": len(inputs["operating_control"]),
                    "rows": [],
                }
                for c in candidates:
                    s = c["symbol"]
                    pred = c["probability_forecast"]
                    chain = c["chain"]
                    proof = chain.get("proof") or {}
                    raw = c.get("forecast63")
                    base = c.get("baseline_score63")
                    label = security_label(history, s, prior)
                    kept = usable_label(label, phase)
                    finite_score = raw is not None
                    item = {
                        "symbol": s,
                        "status": c["status"],
                        "model_input_status": c["model_input_status"],
                        "forecast63": raw,
                        "baseline_score63": base,
                        "probability": pred["probability"] if pred["calibrated"] else None,
                        "probability_status": pred["status"],
                        "probability_n": pred["n"],
                        "chain": chain["state"],
                        "direction": chain.get("direction"),
                        "evidence_id": proof.get("event_id"),
                        "accession": proof.get("accession"),
                        "source_url": proof.get("source_url"),
                        "source_available_at": proof.get("available_at"),
                        "results_notices_checked_at": bundle["assets"][s]["results_notices_checked_at"],
                        "results_notices_coverage": bundle["assets"][s]["results_notices_coverage"],
                        "recent_results_notice": bundle["assets"][s]["recent_results_notice"],
                        "normalized_results_filing": bundle["assets"][s]["normalized_results_filing"],
                        "period_end": proof.get("period_end"),
                        "actual_inputs": proof.get("actual"),
                        "annual_source_url": c.get("source_url"),
                        "growth_shift": chain["growth_shift"] if use_evidence else 0.0,
                        "margin_shift": chain["margin_shift"] if use_evidence else 0.0,
                        "prior_failure": chain.get("prior_failure"),
                        "label": label,
                        "within_phase": kept,
                        "reason": c["reason"],
                    }
                    frozen["rows"].append(item)
                    score["candidates"] += 1
                    score["scored"] += finite_score
                    score["evidence_applied"] += use_evidence and chain["state"] == "applied"
                    score["changed_score"] += raw is not None and base is not None and abs(raw - base) > 1e-10
                    score["labelled_scores"] += finite_score and kept
                    score["purged"] += finite_score and cutoff_purged
                    score["probabilities"] += item["probability"] is not None
                    if kept and finite_score:
                        predictions[variant].append(
                            (raw, item["probability"], label["gross_excess"], label["success"])
                        )
                if use_learning and phase["id"] != "test" and not cutoff_purged and not blocked[variant]:
                    learning.freeze(db, ident, candidates, when)
                if not blocked[variant]:
                    at_close = prior_holdings[variant]
                    equity = free + sum(q * history.prices[s][prior][2] for s, q in at_close.items())
                    ledger = {
                        "cash": free,
                        "equity": equity,
                        "positions": [{"symbol": s, "quantity": q} for s, q in at_close.items()],
                        "orders": [],
                    }
                    outcome, stop = v2.allocate(candidates, series, ledger)
                    frozen["allocation"] = outcome[0] if outcome else None
                    frozen["allocation_note"] = stop
                    if (
                        outcome
                        and day not in missing_days
                        and any(
                            outcome[0].get(s, 0) != at_close.get(s, 0) for s in set(outcome[0]) | set(at_close)
                        )
                    ):
                        fill = strategy_fill(book, outcome, candidates, day, history, policy)
                        if fill is None:
                            book["rejections"] += 1
                        else:
                            apply_fill(book, fill, day)
                phase_records.append(frozen)
            if not blocked["spy_100"] and day not in missing_spy:
                px = history.prices["SPY"][day][1]
                for variant, weight in (("spy_100", 1.0), ("spy_70", 0.70)):
                    book = books[variant]
                    target = benchmark_target(
                        book["cash"], book["held"], weight, history.prices["SPY"][prior][2], px, policy
                    )
                    result = execution(book["cash"], book["held"], target, {"SPY": px}, policy)
                    if result is None:
                        raise ValueError("Benchmark unable to fund a registered rebalance")
                    apply_fill(book, result, day)
        # A later suspension never changes an earlier signal. Once unresolved, suppress the whole period's
        # performance instead of dropping the member or pretending the shares were redeemed at zero or par.
        if day in missing_days:
            for k in VARIANT_OPTIONS:
                blocked[k] = True
        if day in missing_spy:
            blocked["spy_100"] = blocked["spy_70"] = True
        for variant, b in books.items():
            if not blocked[variant]:
                b["nav"].append(b["cash"] + sum(q * history.prices[s][day][2] for s, q in b["held"].items()))
    calculated = []
    for variant, b in books.items():
        row = {
            "id": variant,
            "name": VARIANTS[variant],
            "status": "unidentified" if blocked[variant] else "computed",
            "fees": b["fees"] if not blocked[variant] else None,
            "slippage": b["slippage"] if not blocked[variant] else None,
            "trades": b["trades"] if not blocked[variant] else None,
            "rejected": b["rejections"],
            "session_count": len(b["nav"]),
            **metrics([] if blocked[variant] else b["nav"], capital),
        }
        calculated.append(row)
    market = next(r["return_pct"] for r in calculated if r["id"] == "spy_100")
    matched = next(r["return_pct"] for r in calculated if r["id"] == "spy_70")
    for row in calculated:
        row["excess_vs_spy"] = (
            row["return_pct"] - market if row["return_pct"] is not None and market is not None else None
        )
        row["excess_vs_matched"] = (
            row["return_pct"] - matched if row["return_pct"] is not None and matched is not None else None
        )
        if row["id"] in stats:
            row["signal_counts"] = dict(stats[row["id"]])
            row["prediction_scores"] = scoring(predictions[row["id"]])
    final_cut = time_at(days[-1])
    final_bundle = history.bundle(days[-1])
    db = states["full"]
    for db_variant in states.values():
        learning.import_prices(db_variant, final_bundle, final_cut)
        learning.advance(db_variant, final_cut)
        evidence.check(db_variant, final_bundle, final_cut)
    operating_checks = []
    for rec in db.execute(
        """SELECT h.symbol,h.created,h.payload AS original,c.observed_at,c.payload AS result
             FROM operating_checks c JOIN operating_hypotheses h ON h.id=c.hypothesis_id WHERE substr(c.observed_at,1,10) BETWEEN ? AND ?
             ORDER BY c.observed_at,h.created,h.symbol,h.id""",
        (phase["start"], phase["end"]),
    ):
        h = json.loads(rec["original"])
        v = json.loads(rec["result"])
        operating_checks.append(
            {
                "symbol": rec["symbol"],
                "issued_at": rec["created"],
                "observed_at": rec["observed_at"],
                "result": v["result"],
                "target": h["target"],
                "origin": h["proof"],
                "subsequent": v["proof"],
                "within_deadline": v["within_deadline"],
            }
        )
    cutoff_context = calibration["full"]
    scores = scoring(predictions["full"])
    full = stats["full"]
    contrasts = [r["return_pct"] for r in calculated[:3]]
    different = not any(x is None for x in contrasts) and max(contrasts) - min(contrasts) > 1e-10
    detail = (
        "观察到该历史区间组合表现差异，因果归因仍受队列及重叠窗口限制。"
        if different
        else "未观察到可分离的交易收益差异。可核对证据是否改变输入分数；相同现金结果不能证明证据或学习无效。"
    )
    artifact.append(
        {
            "phase": phase["id"],
            "decisions": phase_records,
            "operating_checks": operating_checks,
            "books": {
                k: {"dates": days[: len(b["nav"])], "equity": b["nav"], "executions": b["tickets"]}
                for k, b in books.items()
            },
        }
    )
    return {
        **phase,
        "decision_count": len(pairs),
        "session_count": len(days),
        "variants": calculated,
        "coverage_gaps": gaps,
        "results_notice_observations": dict(
            Counter(
                (
                    "coverage_partial"
                    if row["results_notices_coverage"] != "checked"
                    else "awaiting_normalization"
                    if row["recent_results_notice"]
                    else "reconciled"
                )
                for d in phase_records
                if d["variant"] == "full"
                for row in d["rows"]
            )
        ),
        "calibration": {
            "forecast_count": full["scored"],
            "probability_count": full["probabilities"],
            "observed_labels": full["labelled_scores"],
            "purged": full["purged"],
            "pretest_status": cutoff_context["status"],
            "pretest_matured": cutoff_context["matured"],
            "pretest_cohorts": cutoff_context["cohorts"],
            **scores,
        },
        "operating_validation": {
            **evidence.stats(db, final_cut),
            "checked_this_phase": sum(r["result"] in ("confirmed", "contradicted") for r in operating_checks),
            "unscorable_this_phase": sum(r["result"] == "unscorable" for r in operating_checks),
            "quarantined_at_end": len(evidence.operating_control(db, final_cut)),
        },
        "ablation": {
            "status": "observed_difference" if different else "not_identifiable",
            "detail": detail,
            "changed_score_count": full["changed_score"],
        },
        "cohort": {
            "candidates": full["candidates"],
            "published_annual_filings": {s: len(a["years"]) for s, a in final_bundle["assets"].items()},
        },
    }


def apply_fill(book, fill, day):
    book["cash"], book["held"], fee, slip, tickets = fill
    book["fees"] += fee
    book["slippage"] += slip
    book["trades"] += len(tickets)
    book["tickets"].extend({**t, "day": day} for t in tickets)


def scoring(predictions):
    probabilities = [(p, y) for _, p, _, y in predictions if p is not None]
    # Do not substitute a 0.5 base rate for an abstention. Brier/log loss require actual ex-ante probabilities.
    brier = mean((p - y) ** 2 for p, y in probabilities) if probabilities else None
    los = None
    if probabilities and all((0 < p < 1 or (p == 1 and y) or (p == 0 and not y)) for p, y in probabilities):
        los = mean(-math.log(p if y else 1 - p) for p, y in probabilities)
    return {
        "brier": brier,
        "log_loss": los,
        "probability_scored": len(probabilities),
        "score_mae": mean(abs(f - r) for f, _, r, _ in predictions) if predictions else None,
        "realized_target_frequency": mean(int(y) for *_, y in predictions) if predictions else None,
        "magnitude_pairs": len(predictions),
        "direction_agreement": mean((f > 0.0013) == y for f, _, _, y in predictions) if predictions else None,
    }


def examples(details):
    chosen = {}
    for phase in details:
        for d in phase["decisions"]:
            if d["variant"] != "full":
                continue
            for r in d["rows"]:
                if (
                    r["chain"] != "applied"
                    or not r["within_phase"]
                    or r["forecast63"] is None
                    or not r["source_url"]
                ):
                    continue
                label = "strengthening" if r["direction"] == 1 else "weakening"
                if label not in chosen:
                    chosen[label] = {"kind": label, "as_of": d["as_of"], "decision_at": d["decision_at"], **r}
    return list(chosen.values())


def checked_examples(details):
    selected = {}
    for group in details:
        for record in group["operating_checks"]:
            if record["result"] in ("confirmed", "contradicted"):
                selected.setdefault(record["result"], record)
    return list(selected.values())


def rebuild():
    import adaptive_learning as learning
    import evidence_policy as evidence
    import strategy_v2

    history = History()
    p = history.protocol
    dates = partition(history)
    calendar = json.loads((ARCHIVE / "sessions.json").read_text())
    full = []
    states = {v: sqlite3.connect(":memory:") for v in VARIANT_OPTIONS}
    try:
        for db in states.values():
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("CREATE TABLE strategy_decisions(id TEXT PRIMARY KEY)")
            learning.initialize(db)
            evidence.initialize(db)
        phases = [phase_run(history, ph, dates[ph["id"]], states, calendar, full) for ph in p["phases"]]
    finally:
        for db in states.values():
            db.close()
    sources = [
        p["universe_source"],
        *calendar["sources"],
        "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
        "https://finance.yahoo.com/quote/SPY/history/",
    ]
    files = [
        "strategy_replay.py",
        "strategy_v2.py",
        "strategy_engine.py",
        "strategy_book.py",
        "strategy_learning.py",
        "market.py",
        "storage.py",
        "discovery.py",
        "adaptive_learning.py",
        "evidence_policy.py",
        "opportunity_sources.py",
        "decision_sources.py",
        "archives/replay_v2/protocol.json",
        "archives/replay_v2/manifest.json",
        "archives/replay_v2/notices-manifest.json",
        "archives/replay_v2/fetch_results_notices.py",
        "archives/replay_v2/statement_bindings.json",
        "archives/replay_v2/sessions.json",
    ]
    fingerprint = {name: digest((ROOT / name).read_bytes()) for name in files}
    published_details = published(full)
    final_assets = history.bundle(p["phases"][-1]["end"])["assets"]
    summary = {
        "status": "ready",
        "policy_version": strategy_v2.POLICY["version"],
        "protocol_id": p["id"],
        "registered_at": p["registered_at"],
        "vintage": history.manifest["completed_at"],
        "notices_vintage": history.notice_manifest["completed_at"],
        "results_notice_archive": {
            s: {
                "raw_8k_with_boundary_buffer": len(history.notices[s]["form"]),
                "item_202_available_at_final_cutoff": a["results_notices_count"],
            }
            for s, a in final_assets.items()
        },
        "universe": {
            "source_url": p["universe_source"],
            "announced": p["universe_announced"],
            "effective": p["universe_effective"],
            "symbols": list(history.members),
            "count": len(history.members),
            "scope": p["universe_rule"],
        },
        "phases": phases,
        "examples": examples(full),
        "operating_examples": checked_examples(full),
        "source_urls": sources,
        "decision_frequency": p["decision_frequency"],
        "label": p["label"],
        "archive_filing_audit": {s: f["filing_audit"] for s, f in history.documents.items()},
        "fingerprints": fingerprint,
        "details_sha256": digest(canonical(published_details)),
        "limitations": [
            p["design"],
            p["limits"],
            p["benchmark_policy"],
            p["purge"],
            "同意所有历史有效提议是回放假设。各阶段从相同模拟资金独立启动，阶段收益不可拼接成前瞻实绩。研究期内有来源时使用真实观察值，累计日期重叠的63日标签不充当独立样本。",
            "70% SPY 对照匹配股票总敞口上限，实际波动率和行业风险仍有差别。基准按上次可见收盘冻结调仓美元数，开盘才按该预算折算整股与成本。",
            "第一天比较阶段开盘资金和收盘净值，此后按收盘至收盘。夏普采用零息现金基准，价格回报均不含股息或利息。",
            "SEC Item 2.02 索引来自事后下载的六家历史发行人 8-K 及修订。收到业绩公告后，等待同口径收入与经营利润核对。8-K 事项日期不作为财务期末，其他渠道更早发出的消息可能未被该索引记录。",
            "验证及最终测试冻结入场前可得的概率校准，固定的经营证据规则仍按随后公开的财报逐次纠错。关闭证据组移除经营证据对增长和利润率的调整，保留共同的资料、风险、交易门槛。",
        ],
    }
    return published(summary), published_details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="recompute from frozen sources and compare immutable artifacts"
    )
    args = parser.parse_args()
    sealed = ROOT / "archives" / "holdout_2025" / "run.py"
    if sealed.is_file():
        # The published experiment keeps its original evaluator when live collectors evolve.
        import subprocess
        import sys

        subprocess.run([sys.executable, "-B", str(sealed), "--verify-old"], check=True)
        return
    summary, details = rebuild()
    dst = ARCHIVE / "results.json.gz"
    expected = canonical(summary)
    if args.verify:
        if (
            not SUMMARY.exists()
            or SUMMARY.read_bytes() != expected + b"\n"
            or gzip.decompress(dst.read_bytes()) != canonical(details)
        ):
            raise SystemExit("Replay output differs from frozen report")
    else:
        for path, raw in ((dst, gzip.compress(canonical(details), mtime=0)), (SUMMARY, expected + b"\n")):
            tmp = path.with_suffix(".partial")
            tmp.write_bytes(raw)
            tmp.replace(path)
    print(
        "Verified" if args.verify else "Built",
        summary["protocol_id"],
        len(details),
        "phases;",
        summary["details_sha256"],
    )


if __name__ == "__main__":
    main()
