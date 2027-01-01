"""Source-bound inventory, research-spending and relative-price observations. This module has no order or valuation writer."""

import bisect
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from discovery import EXCHANGES, _document_url

UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
VERSION = "inventory-research-relative-v1"
SEED = Path(__file__).resolve().parent / "data" / "world_seed.json"
# Fixed before examining the archive. Units are days or fractional rates, not probability scores.
RULES = {
    "inventory_days": {
        "name": "库存周转天数",
        "unit": "天",
        "trigger": 10.0,
        "target_step": 0.01,
        "target_name": "下一财年毛利率",
        "target_unit": "ratio",
        "mechanism": "库存占用时间变长可能增加打折、报废或存储压力。周转变快可能减轻这些压力。",
        "challenge": "备货、供应保障、并购、成本通胀与产品结构也会改变库存，财务库存不能直接证明销量或缺货。",
    },
    "research_intensity": {
        "name": "研发费用占收入",
        "unit": "ratio",
        "trigger": 0.015,
        "target_step": 0.02,
        "target_name": "下一财年收入同比增速",
        "target_unit": "ratio",
        "mechanism": "新增研发资源若转化为可销售产品，可能使下一年度收入增长加快。",
        "challenge": "费用确认、收入基数与研发周期均会影响该比率。技术性能、上市进度和商业转化需要独立证据。",
    },
    "relative_price": {
        "name": "63 个交易日相对 SPY 的价格变化",
        "unit": "ratio",
        "trigger": 0.10,
        "target_step": 0.02,
        "target_name": "随后 21 个完整交易日相对 SPY 的价格变化",
        "target_unit": "ratio",
        "mechanism": "测试一段相对重估是否会短期延续，或随后回归。",
        "challenge": "市场折现率、行业因素和短期资金流均可改变相对价格。股价变化不能验证企业经营假设。",
    },
}
TAGS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "gross_profit": ("GrossProfit",),
    "cost": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
    "rd": ("ResearchAndDevelopmentExpense",),
    "inventory": ("InventoryNet",),
}
FORM_LIMIT = 7
SYMBOL = re.compile(r"[A-Z]{1,5}(?:-[AB])?\Z")
ACC = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}\Z")


def _day(v):
    try:
        return (
            dt.date.fromisoformat(v)
            if isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v)
            else None
        )
    except ValueError:
        return None


def _time(v):
    if isinstance(v, str):
        try:
            v = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(v, dt.datetime) and v.tzinfo is not None:
        return v.astimezone(UTC)
    return None


def _iso(v):
    return v.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _finite(v):
    return type(v) in (int, float) and math.isfinite(v)


def _dump(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _id(*parts):
    return hashlib.sha256(_dump(parts).encode()).hexdigest()[:26]


def _filings(meta, cik, observed, forms):
    recent = meta.get("filings", {}).get("recent", {})
    rows = []
    amendments = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in ("10-K", "10-K/A"):
            continue
        try:
            end = recent["reportDate"][i]
            filed = recent["filingDate"][i]
            acc = recent["accessionNumber"][i]
            doc = recent["primaryDocument"][i]
        except (TypeError, IndexError, KeyError):
            continue
        dates = recent.get("acceptanceDateTime") or []
        if i < len(dates):
            accepted = _time(dates[i])
        else:
            accepted = None
        if not _day(end) or not _day(filed) or end > filed or not ACC.fullmatch(str(acc)):
            continue
        accepted = accepted or dt.datetime.combine(
            _day(filed) + dt.timedelta(days=1), dt.time(), NY
        ).astimezone(UTC)
        url = _document_url(cik, acc, doc)
        if not url or accepted > observed:
            continue
        if form == "10-K/A":
            amendments.append((end, _iso(accepted)))
            continue
        rows.append(
            dict(end=end, filed_at=filed, accession=acc, available_at=_iso(accepted), url=url)
        )
    for r in forms or []:
        acc = r.get("accession")
        accepted = _time(r.get("available_at"))
        url = r.get("url", "")
        doc = url.rsplit("/", 1)[-1]
        end = r.get("end")
        filed = r.get("filed_at")
        if (
            accepted
            and accepted <= observed
            and _day(end)
            and _day(filed)
            and end <= filed
            and _document_url(cik, acc, doc) == url
        ):
            rows.append({k: r[k] for k in ("end", "filed_at", "accession", "available_at", "url")})
    by_end = {}
    for row in sorted(rows, key=lambda f: (f["end"], f["available_at"], f["accession"])):
        by_end.setdefault(row["end"], row)
    for row in by_end.values():
        row["amended_at"] = next(
            (t for end, t in sorted(amendments) if end == row["end"] and t >= row["available_at"]),
            None,
        )
    return sorted(by_end.values(), key=lambda f: f["end"])[-FORM_LIMIT:]


def _read_fact(facts, filing, kind, end, start=None, flow=False):
    dates = {}
    candidates = []
    for tag in TAGS[kind]:
        pairs = set()
        for row in facts.get(tag, {}).get("units", {}).get("USD", []):
            if (
                row.get("form") != "10-K"
                or row.get("accn") != filing["accession"]
                or row.get("filed") != filing["filed_at"]
                or row.get("end") != end
                or not _finite(row.get("val"))
            ):
                continue
            begin = row.get("start")
            if flow:
                if (
                    not _day(begin)
                    or not 350 <= (_day(end) - _day(begin)).days + 1 <= 380
                    or (start and begin != start)
                ):
                    continue
            elif begin:
                continue
            pairs.add((begin, row["val"]))
        if len(pairs) > 1:
            return None, "conflict"
        if pairs:
            begin, value = pairs.pop()
            candidates.append(
                {
                    "tag": "us-gaap:" + tag,
                    "value": value / 1e6,
                    "unit": "USD million",
                    "start": begin,
                    "end": end,
                }
            )
            dates[(begin, value)] = True
    if len(dates) > 1:
        return None, "conflict"
    if candidates:
        return (candidates[0], None)
    return (None, "missing")


def _raw_period(company, source, facts, observed_at):
    symbol, cik = company[:2]
    end = source["end"]
    raw = {}
    issues = {}
    for key in ("revenue", "cost", "gross_profit", "rd"):
        row, issue = _read_fact(facts, source, key, end, flow=True)
        if row:
            raw[key] = row
        if issue:
            issues[key] = issue
    start = (raw.get("revenue") or raw.get("cost") or {}).get("start")
    for key in list(raw):
        if raw[key]["start"] != start:
            issues[key] = "period_mismatch"
            del raw[key]
    if start:
        for key, date in [
            ("inventory_open", (_day(start) - dt.timedelta(days=1)).isoformat()),
            ("inventory_close", end),
        ]:
            row, issue = _read_fact(facts, source, "inventory", date)
            if row:
                raw[key] = row
            if issue:
                issues[key] = issue
    return {
        "symbol": symbol,
        "cik": cik,
        "form": "10-K",
        "accession": source["accession"],
        "start": start,
        "end": end,
        "filed_at": source["filed_at"],
        "available_at": source["available_at"],
        "observed_at": observed_at,
        "amended_at": source.get("amended_at"),
        "source_url": source["url"],
        "raw": raw,
        "gaps": issues,
    }


def extract_facts(company, meta, companyfacts, observed_at, filings=None):
    """Attach to the existing SEC response, with validated older annual filing metadata optionally supplied."""
    if isinstance(company, dict):
        company = (
            company.get("symbol"),
            company.get("cik"),
            company.get("name"),
            company.get("exchange"),
        )
    symbol, cik = company[:2]
    when = _time(observed_at)
    out = {
        "symbol": symbol,
        "cik": cik,
        "observed_at": _iso(when) if when else None,
        "status": "insufficient",
        "periods": [],
        "gaps": [],
    }
    registered = {
        s
        for s, x in zip(meta.get("tickers", []), meta.get("exchanges", []))
        if str(x).upper() in EXCHANGES
    }
    if (
        not when
        or not SYMBOL.fullmatch(str(symbol))
        or type(cik) is not int
        or not 0 < cik < 10**10
        or symbol not in registered
        or any(str(x.get("cik", "")).zfill(10) != str(cik).zfill(10) for x in (meta, companyfacts))
    ):
        out["gaps"] = ["发行人、证券代码、来源或观察时点未匹配。"]
        return out
    if str(meta.get("sic", ""))[:2] in {str(i) for i in range(60, 68)}:
        out["gaps"] = ["金融或房地产投资机构的库存、成本与通用经营指标缺乏可比性。"]
        return out
    facts = companyfacts.get("facts", {}).get("us-gaap", {})
    out["facts_url"] = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
    out["submissions_url"] = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
    if facts:
        out["periods"] = [
            _raw_period(company, f, facts, out["observed_at"])
            for f in _filings(meta, cik, when, filings)
        ]
    out["status"] = "observed" if out["periods"] else "insufficient"
    if not out["periods"]:
        out["gaps"] = ["没有已公开、相同发行人且可匹配的美国 GAAP 原始年报。"]
    return out


def measures(period):
    data = period.get("raw", {})
    gaps = period.get("gaps", {})
    values = {k: r["value"] for k, r in data.items() if _finite(r.get("value"))}
    rev, cost, gross, rd = (values.get(k) for k in ("revenue", "cost", "gross_profit", "rd"))
    if rev is not None and gross is not None and cost is None and gaps.get("cost") == "missing":
        cost = rev - gross
    if (
        rev is not None
        and cost is not None
        and gross is None
        and gaps.get("gross_profit") == "missing"
    ):
        gross = rev - cost
    balanced = not (
        rev is not None
        and gross is not None
        and cost is not None
        and abs(rev - gross - cost) > max(0.001, abs(rev) * 0.00005)
    )
    begin, end = (_day(period.get(k)) for k in ("start", "end"))
    if begin and end:
        days = (end - begin).days + 1
    else:
        days = None
    opening, closing = (values.get(k) for k in ("inventory_open", "inventory_close"))
    inventory = (
        (opening + closing) / 2 * days / cost
        if balanced
        and days
        and cost is not None
        and cost > 0
        and opening is not None
        and closing is not None
        and min(opening, closing) >= 0
        else None
    )
    return {
        "inventory_days": inventory,
        "gross_margin": gross / rev if balanced and rev and rev > 0 and gross is not None else None,
        "research_intensity": rd / rev if rev and rev > 0 and rd is not None and rd >= 0 else None,
        "revenue": rev,
        "cost": cost if balanced else None,
        "days": days,
        "balanced": balanced,
    }


def _period_ref(p):
    return {
        k: p.get(k)
        for k in (
            "symbol",
            "cik",
            "form",
            "accession",
            "start",
            "end",
            "filed_at",
            "available_at",
            "observed_at",
            "source_url",
            "raw",
            "gaps",
            "amended_at",
        )
    }


def _year_pair(a, b):
    ends = _day(a.get("end")), _day(b.get("end"))
    return all(ends) and 350 <= (ends[1] - ends[0]).days <= 380


def _valid_period(p, symbol, cik):
    if (
        not isinstance(p, dict)
        or p.get("symbol") != symbol
        or p.get("cik") != cik
        or p.get("form") != "10-K"
    ):
        return False
    url = p.get("source_url")
    if (
        not isinstance(url, str)
        or not url
        or _document_url(cik, p.get("accession"), url.rsplit("/", 1)[-1]) != url
    ):
        return False
    begin, end = _day(p.get("start")), _day(p.get("end"))
    available = _time(p.get("available_at"))
    seen = _time(p.get("observed_at"))
    if (
        not end
        or not available
        or not seen
        or available > seen
        or end > available.astimezone(NY).date()
    ):
        return False
    if begin and not 350 <= (end - begin).days + 1 <= 380:
        return False
    for name, item in p.get("raw", {}).items():
        if name in ("inventory_open", "inventory_close"):
            tag_type = "inventory"
        else:
            tag_type = name
        if (
            tag_type not in TAGS
            or not isinstance(item, dict)
            or item.get("tag") not in {"us-gaap:" + v for v in TAGS[tag_type]}
            or item.get("unit") != "USD million"
            or not _finite(item.get("value"))
        ):
            return False
        if tag_type == "inventory":
            if name == "inventory_close":
                expected = end
            elif begin:
                expected = begin - dt.timedelta(days=1)
            else:
                expected = None
            if item.get("start") or _day(item.get("end")) != expected:
                return False
        elif not begin or _day(item.get("start")) != begin or _day(item.get("end")) != end:
            return False
    return True


def annual_rows(facts, when):
    visible = [
        p
        for p in facts.get("periods", [])
        if _valid_period(p, facts.get("symbol"), facts.get("cik"))
        and _time(p["available_at"]) <= when
    ]
    visible.sort(key=lambda p: p["end"])
    out = []
    for i, p in enumerate(visible):
        if i and _year_pair(visible[i - 1], p):
            prev = visible[i - 1]
        else:
            prev = None
        if prev:
            a = measures(prev)
        else:
            a = {}
        b = measures(p)
        for kind in ("inventory_days", "research_intensity"):
            current = b[kind]
            old = a.get(kind)
            rev = b.get("revenue")
            prior_rev = a.get("revenue")
            if _finite(rev) and _finite(prior_rev) and prior_rev > 0:
                growth = rev / prior_rev - 1
            else:
                growth = None
            if _finite(current) and _finite(old):
                delta = current - old
            else:
                delta = None
            source_conflict = any(
                row.get("amended_at") and _time(row["amended_at"]) <= when
                for row in [p] + ([prev] if prev else [])
            )
            if kind == "inventory_days":
                target_baseline = b["gross_margin"]
            else:
                target_baseline = growth
            if source_conflict:
                status = "conflict"
            elif delta is None or target_baseline is None:
                status = "insufficient"
            else:
                status = "observed"
            counter = (
                b["gross_margin"] - a["gross_margin"]
                if b["gross_margin"] is not None and a.get("gross_margin") is not None
                else None
            )
            refs = [_period_ref(x) for x in ([prev, p] if prev else [p])]
            row = {
                "kind": kind,
                "symbol": facts["symbol"],
                "cik": facts["cik"],
                "title": RULES[kind]["name"],
                "period_start": p["start"],
                "period_end": p["end"],
                "previous_period_end": prev["end"] if prev else None,
                "previous": old,
                "current": current,
                "delta": delta,
                "unit": RULES[kind]["unit"],
                "status": status,
                "reason": (
                    "有修订备案，原比较需要重新核对。"
                    if source_conflict
                    else "需要相邻两期同口径原始年报、可复算指标及检验基线。"
                    if status == "insufficient"
                    else "已核对相邻期原始申报的定义与财年长度。"
                ),
                "gross_margin": b["gross_margin"],
                "change_in_gross_margin": counter,
                "revenue_growth": growth,
                "target_baseline": target_baseline,
                "source_url": p["source_url"],
                "sources": refs,
                "facts_url": facts.get("facts_url"),
                "available_at": max(x["available_at"] for x in refs),
                "observed_at": max(x["observed_at"] for x in refs),
                "limitations": [RULES[kind]["challenge"]],
            }
            row["id"] = _id(
                VERSION,
                kind,
                row["symbol"],
                [(x["accession"], x["raw"], x["gaps"], x["amended_at"]) for x in refs],
            )
            out.append(row)
    return out


def _prices(asset, symbol):
    source = asset.get("price_url") or asset.get("source_url")
    expected = f"https://finance.yahoo.com/quote/{symbol}/history/"
    stamp = _time(asset.get("prices_checked_at") or asset.get("observed_at"))
    if source != expected or not stamp:
        return {}, None
    once = {}
    duplicate = set()
    archive = "closes" in asset
    for row in asset.get("closes" if archive else "bars", []):
        if archive:
            i = 1
        else:
            i = 2
        if (
            not isinstance(row, (list, tuple))
            or len(row) <= i
            or not _day(row[0])
            or not _finite(row[i])
            or row[i] <= 0
        ):
            continue
        if row[0] in once and once[row[0]] != row[i]:
            duplicate.add(row[0])
        once[row[0]] = row[i]
    return {d: p for d, p in once.items() if d not in duplicate}, {
        "symbol": symbol,
        "source_url": source,
        "observed_at": _iso(stamp),
    }


def _market_inputs(asset, benchmark, symbol):
    prices, ref = _prices(asset, symbol)
    bench, bref = _prices(benchmark, "SPY")
    return (prices, bench, ref, bref)


def _complete(day, when):
    return dt.datetime.combine(_day(day), dt.time(16, 20), NY).astimezone(UTC) <= when


def price_row(symbol, data, end, when):
    prices, bench, ref, bref = data
    days = sorted(bench)
    stop = bisect.bisect_right(days, end)
    segment = days[max(0, stop - 64) : stop]
    if len(segment) == 64:
        start = segment[0]
    else:
        start = None
    if segment:
        actual_end = segment[-1]
    else:
        actual_end = None
    complete = (
        start
        and actual_end == end
        and all(d in prices for d in segment)
        and _complete(end, when)
        and ref
        and bref
    )
    if complete:
        a = prices[end] / prices[start] - 1
    else:
        a = None
    if complete:
        b = bench[end] / bench[start] - 1
    else:
        b = None
    if complete:
        relative = (1 + a) / (1 + b) - 1
    else:
        relative = None
    refs = [
        dict(r, start_close=close[start], end_close=close[end], start=start, end=end)
        if complete
        else r
        for r, close in ((ref, prices), (bref, bench))
        if r
    ]
    if _day(end):
        known = _iso(dt.datetime.combine(_day(end), dt.time(16, 20), NY))
    else:
        known = None
    row = {
        "kind": "relative_price",
        "symbol": symbol,
        "title": RULES["relative_price"]["name"],
        "period_start": start,
        "period_end": end,
        "previous": None,
        "current": relative,
        "delta": relative,
        "unit": "ratio",
        "status": "observed" if complete else "insufficient",
        "reason": "同一 64 个 SPY 交易日中两条拆股可比收盘价格完整。"
        if complete
        else "需要连续 64 个基准交易日，两方均须有可比收盘价格。",
        "stock_return": a,
        "benchmark_return": b,
        "comparison_basis": "证券和 SPY 的同区间累计价格回报，以上期相对水平为 1。",
        "target_baseline": 0.0 if complete else None,
        "source_url": ref["source_url"] if ref else None,
        "sources": refs,
        "available_at": known,
        "observed_at": max((r["observed_at"] for r in refs), default=None),
        "limitations": [
            RULES["relative_price"]["challenge"],
            "单一行情供应商，美元价格回报未计入现金股息。",
        ],
    }
    row["id"] = _id(
        VERSION,
        "relative_price",
        symbol,
        start,
        end,
        [(r.get("start_close"), r.get("end_close")) for r in refs],
    )
    return row


def _blank_row(symbol, kind, stamp, reason):
    return {
        "id": _id("missing", VERSION, symbol, kind, reason),
        "symbol": symbol,
        "kind": kind,
        "title": RULES[kind]["name"],
        "period_start": None,
        "period_end": None,
        "previous": None,
        "current": None,
        "delta": None,
        "unit": RULES[kind]["unit"],
        "available_at": None,
        "observed_at": stamp,
        "source_url": None,
        "sources": [],
        "status": "insufficient",
        "reason": reason,
        "limitations": [RULES[kind]["challenge"]],
    }


def hypothesis(row, formed, mode="forward"):
    kind = row["kind"]
    rule = RULES[kind]
    delta = row.get("delta")
    base = row.get("target_baseline")
    end = _day(row.get("period_end"))
    if row["status"] != "observed" or not _finite(delta) or not _finite(base) or not end:
        return None
    accepted, seen = _time(row.get("available_at")), _time(row.get("observed_at"))
    if not accepted or accepted > formed or (mode == "forward" and (not seen or seen > formed)):
        return None
    threshold = rule["trigger"]
    local = formed.astimezone(NY).date()
    if (kind == "research_intensity" and delta < threshold) or abs(delta) < threshold:
        return None
    if kind == "relative_price":
        if not 0 <= (local - end).days <= 5:
            return None
        if delta > 0:
            sign = 1
        else:
            sign = -1
        earliest = local + dt.timedelta(days=24)
        deadline = local + dt.timedelta(days=60)
        claim = "相对重估可能在下一段完整交易日延续。"
        reference = "首个在形成时点之后开盘的完整交易日收盘，到其后第 21 个 SPY 交易日收盘。"
        counter = f"证券窗口价格回报 {100 * row['stock_return']:.2f}%，SPY {100 * row['benchmark_return']:.2f}%。共同市场冲击或相对回归仍能推翻延续判断。"
    else:
        # Never open a forward forecast when the target fiscal period may already have ended.
        if local >= end + dt.timedelta(days=350):
            return None
        if kind == "research_intensity" or delta < 0:
            sign = 1
        else:
            sign = -1
        earliest = end + dt.timedelta(days=380)
        deadline = end + dt.timedelta(days=510)
        claim = (
            (
                "库存占用变长，下一财年毛利率可能下降。"
                if sign < 0
                else "库存周转加快，下一财年毛利率可能上升。"
            )
            if kind == "inventory_days"
            else "研发费用率上升，下一财年收入增长可能加快。"
        )
        reference = "仅比对下一相邻财年原始 10-K，财年末相隔 350–380 天。"
        if row.get("change_in_gross_margin") is not None:
            counter = (
                f"同一段期间毛利率变化 {100 * row['change_in_gross_margin']:+.2f} 个百分点。"
                + rule["challenge"]
            )
        else:
            counter = rule["challenge"]
    target = base + sign * rule["target_step"]
    claim_id = _id(VERSION, row["id"], mode)
    return {
        "id": claim_id,
        "signal_id": row["id"],
        "rule_version": VERSION,
        "symbol": row["symbol"],
        "cik": row.get("cik"),
        "kind": kind,
        "title": rule["name"],
        "claim": claim,
        "mechanism": rule["mechanism"],
        "counterevidence": [counter],
        "indicator": rule["target_name"],
        "target": target,
        "baseline": base,
        "target_unit": rule["target_unit"],
        "direction": "up" if sign == 1 else "down",
        "deadline": str(deadline),
        "eligible_after": str(earliest),
        "formed_at": _iso(formed),
        "origin_period_end": str(end),
        "reference": reference,
        "origin_revenue": row["sources"][-1].get("raw", {}).get("revenue", {}).get("value")
        if row.get("sources") and kind == "research_intensity"
        else None,
        "invalidation": "下期实际值未达到所记方向与幅度即判为反驳。缺项不作成败判断。",
        "verification": "待下一不重叠期间复核",
        "decision_effect": "shadow",
        "mode": mode,
        "source_url": row.get("source_url"),
        "available_at": row["available_at"],
        "observed_at": row["observed_at"],
    }


def _check(h, actual, observed, period_end, source_url, extra=None):
    if not _finite(actual):
        return None
    if h["direction"] == "up":
        sign = 1
    else:
        sign = -1
    correct = sign * (actual - h["target"]) >= -1e-12
    base = abs(actual - h["baseline"])
    test = abs(actual - h["target"])
    delta = base - test
    return {
        "id": _id(h["id"], "check"),
        "hypothesis_id": h["id"],
        "signal_id": h["signal_id"],
        "symbol": h["symbol"],
        "kind": h["kind"],
        "claim": h["claim"],
        "state": "confirmed" if correct else "refuted",
        "actual": actual,
        "baseline": h["baseline"],
        "target": h["target"],
        "unit": h["target_unit"],
        "indicator": h["indicator"],
        "baseline_error": base,
        "signal_error": test,
        "error_reduction": delta,
        "incremental": "improved" if delta > 1e-12 else "worse" if delta < -1e-12 else "equal",
        "period_end": period_end,
        "observed_at": _iso(observed),
        "source_url": source_url,
        "mode": h["mode"],
        "decision_effect": "shadow",
        **(extra or {}),
    }


def annual_check(h, periods, when):
    end = _day(h["origin_period_end"])
    formed_at = _time(h["formed_at"])
    choices = []
    for p in periods:
        if not _valid_period(p, h["symbol"], h.get("cik")):
            continue
        period_end = _day(p.get("end"))
        available_at = _time(p.get("available_at"))
        observed_at = _time(p.get("observed_at"))
        amended_at = _time(p.get("amended_at"))
        # A new filing must be available strictly after formation and by the cutoff.
        # Forward checks also require the filing to have been observed by that cutoff.
        if (
            not period_end
            or not available_at
            or not 350 <= (period_end - end).days <= 380
            or not formed_at < available_at <= when
        ):
            continue
        if h["mode"] == "forward" and (not observed_at or observed_at > when):
            continue
        if amended_at and amended_at <= when:
            continue
        choices.append(p)
    if len(choices) != 1:
        return None
    p = choices[0]
    m = measures(p)
    actual = m["gross_margin"]
    if h["kind"] == "research_intensity":
        rv = h.get("origin_revenue")
        if _finite(rv) and rv > 0 and _finite(m["revenue"]):
            actual = m["revenue"] / rv - 1
        else:
            actual = None
    return _check(
        h,
        actual,
        when,
        p["end"],
        p["source_url"],
        {"available_at": p["available_at"], "outcome_source": _period_ref(p)},
    )


def price_check(h, data, when):
    prices, bench, ref, bref = data
    formed = _time(h["formed_at"])
    days = sorted(bench)
    offset = bisect.bisect_left(days, str(formed.astimezone(NY).date()))
    if (
        offset < len(days)
        and dt.datetime.combine(_day(days[offset]), dt.time(9, 30), NY).astimezone(UTC) <= formed
    ):
        offset += 1
    segment = days[offset : offset + 22]
    if (
        len(segment) != 22
        or not ref
        or not bref
        or not _complete(segment[-1], when)
        or any(d not in prices for d in segment)
    ):
        return None
    if h["mode"] == "forward" and max(_time(ref["observed_at"]), _time(bref["observed_at"])) > when:
        return None
    if (_day(segment[0]) - formed.astimezone(NY).date()).days > 8:
        return None
    first, last = segment[0], segment[-1]
    actual = (prices[last] / prices[first]) / (bench[last] / bench[first]) - 1
    return _check(
        h,
        actual,
        when,
        last,
        ref["source_url"],
        {
            "entry_day": first,
            "benchmark_url": bref["source_url"],
            "stock_start": prices[first],
            "stock_end": prices[last],
            "benchmark_start": bench[first],
            "benchmark_end": bench[last],
        },
    )


def retrospective(seed):
    """Apply the declared rules to original fiscal filings and chronological non-overlapping market outcomes."""
    bounds = _time(seed["observed_at"])
    examples = {k: {} for k in RULES}
    outcomes = {k: [] for k in RULES}
    observed = {k: 0 for k in RULES}
    missing = {k: 0 for k in RULES}
    pending = {k: 0 for k in RULES}

    def evaluate(row, h, checked):
        kind = row["kind"]
        observed[kind] += 1
        if row["status"] != "observed":
            missing[kind] += 1
            case = {
                "symbol": row["symbol"],
                "period_end": row["period_end"],
                "previous_period_end": row.get("previous_period_end"),
                "reason": row["reason"],
                "source_url": row["source_url"],
                "missing_inputs": row["sources"][-1].get("gaps", {}) if row.get("sources") else {},
            }
            old = examples[kind].get("insufficient")
            if not old or (not old.get("previous_period_end") and case["previous_period_end"]):
                examples[kind]["insufficient"] = case
            return
        if not h:
            return
        if not checked:
            pending[kind] += 1
            return
        outcomes[kind].append(checked)
        case = {
            "symbol": row["symbol"],
            "period_start": row["period_start"],
            "period_end": row["period_end"],
            "previous": row["previous"],
            "current": row["current"],
            "delta": row["delta"],
            "unit": row["unit"],
            "source_url": row["source_url"],
            "origin_sources": [r.get("source_url") for r in row["sources"]],
            "hypothesis": {
                k: h[k]
                for k in (
                    "id",
                    "claim",
                    "target",
                    "baseline",
                    "direction",
                    "formed_at",
                    "indicator",
                    "deadline",
                    "reference",
                )
            },
            "check": {k: v for k, v in checked.items() if k not in ("outcome_source", "claim")},
        }
        key = checked["state"]
        old = examples[kind].get(key)
        if not old or (case["period_end"], case["symbol"]) < (old["period_end"], old["symbol"]):
            examples[kind][key] = case

    for symbol, facts in sorted(seed["members"].items()):
        periods = facts["periods"]
        for p in periods:
            formed = _time(p["available_at"]) + dt.timedelta(seconds=1)
            rows = [r for r in annual_rows(facts, formed) if r["period_end"] == p["end"]]
            for row in rows:
                h = hypothesis(row, formed, "historical_reconstruction")
                if h:
                    check = annual_check(h, periods, bounds)
                else:
                    check = None
                evaluate(row, h, check)
        market = seed.get("market", {})
        data = _market_inputs(market.get(symbol, {}), market.get("SPY", {}), symbol)
        days = sorted(data[1])
        for day in days[63::22]:
            formed = dt.datetime.combine(_day(day), dt.time(16, 40), NY).astimezone(UTC)
            row = price_row(symbol, data, day, formed)
            h = hypothesis(row, formed, "historical_reconstruction")
            if h:
                check = price_check(h, data, bounds)
            else:
                check = None
            evaluate(row, h, check)
    groups = []
    for k, checks in outcomes.items():
        n = len(checks)
        groups.append(
            {
                "kind": k,
                "title": RULES[k]["name"],
                "observed_cases": observed[k],
                "insufficient": missing[k],
                "matured": n,
                "pending_or_unavailable": pending[k],
                "confirmed": sum(c["state"] == "confirmed" for c in checks),
                "refuted": sum(c["state"] == "refuted" for c in checks),
                "improved": sum(c["incremental"] == "improved" for c in checks),
                "baseline_mae": math.fsum(c["baseline_error"] for c in checks) / n if n else None,
                "signal_mae": math.fsum(c["signal_error"] for c in checks) / n if n else None,
                "target_unit": RULES[k]["target_unit"],
                "examples": examples[k],
            }
        )
    return {
        "mode": "historical_reconstruction",
        "rule_version": VERSION,
        "as_of": seed["observed_at"],
        "members": sorted(seed["members"]),
        "groups": groups,
        "selection": "相邻原始年报逐期回放。价格在第 64 个基准收盘起每 22 个交易日观察一次，21 日未来区间不重叠。正反例按最早日期和代码选取。",
        "limitations": [
            "规则于 2026-12-02 登记，本档用于历史机制核对。成员来自当期覆盖，各企业共同暴露及样本选择会影响结果。",
            "基线为毛利率或收入增速维持原值、未来相对价格变化为零。绝对误差改善只描述这组可核对记录。",
            "历史根据原始公开时间重建，行情使用现取历史拆股基准。没有模拟手续费、股息或证券交易。",
        ],
    }


def load_seed():
    if not SEED.is_file():
        return {
            "rule_version": VERSION,
            "members": {},
            "market": {},
            "retrospective": None,
            "observed_at": None,
        }
    with SEED.open(encoding="utf-8") as f:
        seed = json.load(f)
    if seed.get("rule_version") != VERSION:
        raise ValueError("世界信号归档规则版本不匹配。")
    return seed


def initialize(db):
    for sql in (
        "CREATE TABLE IF NOT EXISTS world_observations(id TEXT PRIMARY KEY,kind TEXT NOT NULL,symbol TEXT NOT NULL,period TEXT,created TEXT NOT NULL,payload TEXT NOT NULL)",
        "CREATE INDEX IF NOT EXISTS world_observations_series ON world_observations(symbol,kind,period,created)",
        "CREATE TABLE IF NOT EXISTS world_hypotheses(id TEXT PRIMARY KEY,observation TEXT NOT NULL REFERENCES world_observations(id),symbol TEXT NOT NULL,due TEXT NOT NULL,deadline TEXT NOT NULL,created TEXT NOT NULL,payload TEXT NOT NULL)",
        "CREATE INDEX IF NOT EXISTS world_hypotheses_dates ON world_hypotheses(due,symbol)",
        "CREATE TABLE IF NOT EXISTS world_checks(hypothesis TEXT PRIMARY KEY REFERENCES world_hypotheses(id),created TEXT NOT NULL,payload TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS world_attempts(symbol TEXT NOT NULL,day TEXT NOT NULL,PRIMARY KEY(symbol,day))",
        "CREATE TABLE IF NOT EXISTS world_editions(id TEXT PRIMARY KEY,checked TEXT NOT NULL,payload TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS world_coverage(symbol TEXT PRIMARY KEY,checked TEXT NOT NULL,payload TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS world_current(symbol TEXT NOT NULL,kind TEXT NOT NULL,observation TEXT NOT NULL REFERENCES world_observations(id),checked TEXT NOT NULL,PRIMARY KEY(symbol,kind))",
        "CREATE TABLE IF NOT EXISTS world_conflicts(symbol TEXT NOT NULL,kind TEXT NOT NULL,period TEXT NOT NULL,created TEXT NOT NULL,first_observation TEXT NOT NULL,second_observation TEXT NOT NULL,PRIMARY KEY(symbol,kind,period))",
    ):
        db.execute(sql)
    for table in (
        "world_observations",
        "world_hypotheses",
        "world_checks",
        "world_editions",
        "world_conflicts",
    ):
        for op in ("UPDATE", "DELETE"):
            db.execute(
                f"CREATE TRIGGER IF NOT EXISTS freeze_{table}_{op} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable study'); END"
            )


def _insert_row(db, row, formed):
    db.execute(
        "INSERT OR IGNORE INTO world_observations VALUES(?,?,?,?,?,?)",
        (row["id"], row["kind"], row["symbol"], row.get("period_end"), _iso(formed), _dump(row)),
    )
    db.execute(
        "INSERT INTO world_current VALUES(?,?,?,?) ON CONFLICT(symbol,kind) DO UPDATE SET observation=excluded.observation,checked=excluded.checked WHERE excluded.checked>=world_current.checked",
        (row["symbol"], row["kind"], row["id"], _iso(formed)),
    )
    if row["status"] != "observed":
        return
    others = db.execute(
        "SELECT payload FROM world_observations WHERE symbol=? AND kind=? AND period=? AND id!=?",
        (row["symbol"], row["kind"], row["period_end"], row["id"]),
    )
    for raw in others:
        other = json.loads(raw[0])
        if (
            other["status"] == "observed"
            and other.get("cik") == row.get("cik")
            and any(other.get(k) != row.get(k) for k in ("previous", "current", "target_baseline"))
        ):
            db.execute(
                "INSERT OR IGNORE INTO world_conflicts VALUES(?,?,?,?,?,?)",
                (
                    row["symbol"],
                    row["kind"],
                    row["period_end"],
                    _iso(formed),
                    other["id"],
                    row["id"],
                ),
            )
            return
    h = hypothesis(row, formed)
    if (
        h
        and row["kind"] == "relative_price"
        and db.execute(
            """SELECT 1 FROM world_hypotheses h JOIN world_observations o ON o.id=h.observation LEFT JOIN world_checks c ON c.hypothesis=h.id WHERE h.symbol=? AND o.kind='relative_price' AND c.hypothesis IS NULL AND h.deadline>=? LIMIT 1""",
            (row["symbol"], str(formed.astimezone(NY).date())),
        ).fetchone()
    ):
        return
    if h:
        db.execute(
            "INSERT OR IGNORE INTO world_hypotheses VALUES(?,?,?,?,?,?,?)",
            (
                h["id"],
                row["id"],
                h["symbol"],
                h["eligible_after"],
                h["deadline"],
                h["formed_at"],
                _dump(h),
            ),
        )


def _filing_context(asset, key, when):
    row = asset.get(key)
    if (
        not isinstance(row, dict)
        or row.get("symbol") != asset["symbol"]
        or row.get("cik") != asset.get("cik")
    ):
        return None
    url = row.get("source_url")
    available, observed = _time(row.get("available_at")), _time(row.get("observed_at"))
    if (
        not isinstance(url, str)
        or not url
        or _document_url(asset["cik"], row.get("accession"), url.rsplit("/", 1)[-1]) != url
        or not available
        or not observed
        or not available <= observed <= when
    ):
        return None
    notice = key == "recent_results_notice"
    if notice:
        if (
            row.get("form") != "8-K"
            or row.get("item") != "2.02"
            or row.get("verification") != "issuer_results_notice"
            or row.get("status") != "new_results_pending"
        ):
            return None
    elif row.get("form") not in ("10-Q", "10-K") or not _day(row.get("period_end")):
        return None
    end = _day(row.get("period_end"))
    if end and end > available.astimezone(NY).date():
        return None
    return {
        k: row.get(k)
        for k in ("form", "accession", "source_url", "available_at", "observed_at", "period_end")
    }


def _record(db, bundle, when, seed=None):
    when = _time(when)
    if not when:
        raise ValueError("需要含时区的观察时间。")
    stamp = _iso(when)
    last = bundle.get("collected_at")
    nowday = when.astimezone(NY).date()
    symbols = []
    details = {}
    count = 0
    if (
        bundle.get("observation_mode") == "historical_reconstruction"
        or bundle.get("demo")
        or not _time(last)
        or _time(last) > when
    ):
        return {"state": "insufficient", "reason": "前向研究需要当时已经取得的实际资料版。"}
    for s, asset in bundle.get("assets", {}).items():
        if not SYMBOL.fullmatch(str(s)) or asset.get("symbol") != s:
            continue
        symbols.append(s)
        facts = asset.get("world_facts")
        if facts:
            origin = "collected"
        elif "world_facts" in asset:
            origin = "unavailable"
        else:
            origin = "retained"
        seed_facts = (seed or {}).get("members", {}).get(s)
        if "world_facts" not in asset and seed_facts and seed_facts.get("cik") == asset.get("cik"):
            facts = seed_facts
            origin = "archived_receipt"
        if (
            not isinstance(facts, dict)
            or not _time(facts.get("observed_at"))
            or _time(facts["observed_at"]) > when
            or facts.get("symbol") != s
            or facts.get("cik") != asset.get("cik")
        ):
            facts = {}
            if origin != "retained":
                origin = "unavailable"
        if facts:
            facts = dict(
                facts,
                periods=[
                    p
                    for p in facts.get("periods", [])
                    if isinstance(p, dict)
                    and _time(p.get("observed_at"))
                    and _time(p["observed_at"]) <= when
                ],
            )
        annual = annual_rows(facts, when)
        if annual:
            latest = max(r["period_end"] for r in annual)
            rows = [r for r in annual if r["period_end"] == latest]
        else:
            rows = []
            for kind in ("inventory_days", "research_intensity"):
                retained = db.execute(
                    "SELECT o.payload FROM world_current n JOIN world_observations o ON o.id=n.observation WHERE n.symbol=? AND n.kind=?",
                    (s, kind),
                ).fetchone()
                if retained and "world_facts" not in asset:
                    earlier = json.loads(retained[0])
                else:
                    earlier = None
                rows.append(
                    earlier
                    if earlier and earlier.get("cik") == asset.get("cik")
                    else _blank_row(s, kind, stamp, "尚无匹配当前发行人与时点的可比原始年报。")
                )
        market = _market_inputs(asset, bundle.get("benchmark", {}), s)
        pdate = max((d for d in market[1] if _complete(d, when)), default=None)
        ref_times = [_time(v["observed_at"]) for v in market[2:] if v]
        if pdate and len(ref_times) == 2 and max(ref_times) <= when:
            price = price_row(s, market, pdate, when)
            if (nowday - _day(pdate)).days > 5:
                price.update(
                    status="stale",
                    id=_id(price["id"], "stale"),
                    reason="最近共同收盘距当前超过五个自然日。",
                )
        else:
            price = _blank_row(
                s, "relative_price", stamp, "尚未取得可核对两端时点与来源的完整日线。"
            )
        price["cik"] = asset.get("cik")
        price["id"] = _id(price["id"], asset.get("cik"))
        rows.append(price)
        for r in rows:
            _insert_row(db, r, when)
        ids = [r["id"] for r in rows]
        saved = db.execute("SELECT payload FROM world_coverage WHERE symbol=?", (s,)).fetchone()
        if saved:
            previous = json.loads(saved[0])
        else:
            previous = {}
        if previous.get("cik") != asset.get("cik"):
            previous = {}
        periodic = max(
            (
                p
                for p in (
                    _filing_context(asset, "normalized_results_filing", when),
                    previous.get("latest_periodic"),
                )
                if p
            ),
            key=lambda p: (p["period_end"], p["available_at"]),
            default=None,
        )
        pending_notice = max(
            (
                notice
                for notice in (
                    _filing_context(asset, "recent_results_notice", when),
                    previous.get("pending_results"),
                )
                if notice
            ),
            key=lambda notice: notice["available_at"],
            default=None,
        )
        checked = _time(asset.get("results_notices_checked_at"))
        confirmed_coverage = (
            asset.get("results_notices_coverage") == "checked" and checked and checked <= when
        )
        if (
            pending_notice
            and periodic
            and periodic["available_at"] >= pending_notice["available_at"]
        ):
            known_period = pending_notice["period_end"]
            if (known_period and periodic["period_end"] >= known_period) or (
                not known_period
                and confirmed_coverage
                and checked >= _time(periodic["available_at"])
            ):
                pending_notice = None
        details[s] = {
            "observations": ids,
            "sources_checked_at": facts.get("observed_at"),
            "market_day": pdate,
            "cik": asset.get("cik"),
            "annual_source_status": origin,
            "latest_periodic": periodic,
            "pending_results": pending_notice,
        }
        db.execute(
            "INSERT INTO world_coverage VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET checked=excluded.checked,payload=excluded.payload WHERE excluded.checked>=world_coverage.checked",
            (s, stamp, _dump(details[s])),
        )
        count += len(rows)
        pending = db.execute(
            "SELECT h.payload FROM world_hypotheses h LEFT JOIN world_checks c ON c.hypothesis=h.id WHERE h.symbol=? AND c.hypothesis IS NULL AND h.created<?",
            (s, stamp),
        ).fetchall()
        for rec in pending:
            h = json.loads(rec[0])
            if h.get("cik") != asset.get("cik"):
                continue
            checked = (
                price_check(h, market, when)
                if h["kind"] == "relative_price"
                else annual_check(h, facts.get("periods", []), when)
            )
            clash = db.execute(
                "SELECT 1 FROM world_conflicts WHERE symbol=? AND kind=? AND period=?",
                (s, h["kind"], h["origin_period_end"]),
            ).fetchone()
            if checked and not clash:
                db.execute(
                    "INSERT OR IGNORE INTO world_checks VALUES(?,?,?)",
                    (h["id"], stamp, _dump(checked)),
                )
    if not symbols:
        return {"state": "empty", "symbols": [], "rows": 0}
    edition = _id(VERSION, last, [(s, details[s]) for s in sorted(symbols)])
    db.execute(
        "INSERT OR IGNORE INTO world_editions VALUES(?,?,?)",
        (
            edition,
            stamp,
            _dump({"symbols": sorted(symbols), "coverage": details, "source_edition_at": last}),
        ),
    )
    return {
        "state": "ready" if symbols else "empty",
        "edition": edition,
        "symbols": symbols,
        "rows": count,
    }


def record(db, bundle, when):
    first = not db.execute("SELECT 1 FROM world_current LIMIT 1").fetchone()
    seed = (
        load_seed()
        if first and any("world_facts" not in a for a in bundle.get("assets", {}).values())
        else None
    )
    return _record(db, bundle, when, seed)


def prime(db, bundle, when):
    return _record(db, bundle, when, load_seed())


def due_symbols(db, when, limit=3):
    when = _time(when)
    limit = max(0, min(10, int(limit)))
    if not when or not limit:
        return []
    current = when.astimezone(NY).date()
    rows = db.execute(
        """SELECT h.symbol,h.due,h.payload,(SELECT MAX(a.day) FROM world_attempts a WHERE a.symbol=h.symbol) AS attempted FROM world_hypotheses h LEFT JOIN world_checks c ON c.hypothesis=h.id WHERE c.hypothesis IS NULL AND h.due<=? ORDER BY attempted,h.due,h.symbol""",
        (str(current),),
    ).fetchall()
    candidates = []
    for symbol, due, payload, last in rows:
        h = json.loads(payload)
        if h["kind"] == "relative_price":
            poll = 3
        else:
            poll = 14
        if last and (current - _day(last)).days < poll:
            continue
        if current > _day(h["deadline"]) + dt.timedelta(days=180):
            continue
        if symbol not in candidates:
            candidates.append(symbol)
        if len(candidates) == limit:
            break
    return candidates


def mark_attempts(db, symbols, when):
    when = _time(when)
    if when:
        db.executemany(
            "INSERT OR IGNORE INTO world_attempts VALUES(?,?)",
            [
                (s, str(when.astimezone(NY).date()))
                for s in set(symbols)
                if SYMBOL.fullmatch(str(s))
            ],
        )


def _format_value(v, unit):
    if not _finite(v):
        return "缺少原始数值"
    if unit == "ratio":
        return f"{v * 100:,.2f}%"
    return f"{v:,.2f} {unit}"


def _observed_evidence(row):
    facts = []
    for source in row.get("sources", []):
        url = source.get("source_url")
        when = source.get("end")
        if not url or not when:
            continue
        if row["kind"] == "relative_price":
            family = "vendor:yahoo"
            start, end = (
                _format_value(source.get(k), "美元/股") for k in ("start_close", "end_close")
            )
            text = f"{source['symbol']}，{source['start']} 至 {when} 拆股可比收盘 {start} 至 {end}。证券和 SPY 均由 Yahoo Finance 提供。"
        else:
            family = f"issuer:{row['cik']}"
            value = _format_value(measures(source)[row["kind"]], row["unit"])
            text = f"{row['symbol']} 财年截至 {when}，由原始 10-K 计算的{row['title']}为{value}。"
        facts.append(
            dict(
                text=text,
                source_url=url,
                source_group=family,
                role="observed_input",
                period_end=when,
            )
        )
    return facts


def _evidence_note(kind):
    if kind == "relative_price":
        return "证券与 SPY 是两个价格序列，来源均为 Yahoo Finance。相对价格只用于核验市场假设。"
    return "同一家发行人的不同年度申报可以比较时序，同一份申报内的财务指标共享来源。"


def _graph(hypotheses, rows, frozen_sources=None, results=None):
    observations = dict(frozen_sources or {})
    observations.update((r["id"], r) for r in rows)
    results = results or {}
    nodes = {}
    edges = []
    issuer_docs = {}
    paths = list(hypotheses)
    registered = {h["signal_id"] for h in paths}
    for row in rows:
        if row["id"] in registered or row["status"] != "observed":
            continue
        kind = row["kind"]
        rule = RULES[kind]
        paths.append(
            {
                "id": "watch-" + row["id"],
                "kind": kind,
                "symbol": row["symbol"],
                "title": row["title"],
                "signal_id": row["id"],
                "claim": "当前为观察，未按本期数据新登记对应假设。",
                "mechanism": rule["mechanism"],
                "indicator": rule["target_name"],
                "counterevidence": [rule["challenge"]],
                "reference": "达到预登记条件后才冻结下期检验。",
                "invalidation": row.get("eligibility_reason"),
                "state": "watch_only",
            }
        )
    path_index = []
    for h in paths:
        row = observations.get(h["signal_id"], {})
        kind, symbol, prefix = h["kind"], h["symbol"], h["id"]
        state = h.get("state")
        path_index.append(
            dict(
                id=prefix,
                signal_id=h["signal_id"],
                symbol=symbol,
                kind=kind,
                label=h["title"],
                state=state,
                hypothesis_id=None if state == "watch_only" else prefix,
            )
        )
        proof = _observed_evidence(row)
        check = results.get(prefix)
        verification = []
        if check and check.get("source_url"):
            value = _format_value(check["actual"], check["unit"])
            verification = [
                dict(
                    text=f"截至 {check['period_end']}，{check['indicator']}实际为{value}。",
                    source_url=check["source_url"],
                    source_group="vendor:yahoo"
                    if kind == "relative_price"
                    else f"issuer:{row.get('cik')}",
                    role="later_observation",
                    period_end=check["period_end"],
                )
            ]
        evidence_note = _evidence_note(kind)
        signal_detail = " ".join(
            v for v in (row.get("reason"), row.get("freshness_note"), evidence_note) if v
        )
        if check:
            validation_detail = h["reference"]
        else:
            validation_detail = h["reference"] + " 当前没有用于核验下期结果的原件。"
        path = [
            ("signal", row.get("title") or h["title"], "变化", signal_detail, proof),
            (
                "mechanism",
                h["mechanism"],
                "机制",
                "研究假设。" + h["claim"] + " " + evidence_note,
                proof,
            ),
            (
                "issuer",
                symbol,
                "企业",
                f"{symbol} 的经营或价格资料。各条连线分别呈现所用指标及其反证。",
                [],
            ),
            ("validation", h["indicator"], "下期核验", validation_detail, verification),
        ]
        previous = None
        for type_, label, stage, description, evidence in path:
            if type_ == "issuer":
                key = "issuer-" + symbol
            else:
                key = prefix + "-" + type_
            if type_ == "issuer":
                docs = issuer_docs.setdefault(symbol, {})
                for item in proof:
                    url = item["source_url"]
                    if url not in docs:
                        description_ = (
                            f"截至 {item['period_end']} 的发行人原始 10-K。"
                            if kind != "relative_price"
                            else "拆股可比收盘记录，供应商为 Yahoo Finance。"
                        )
                        docs[url] = dict(item, text=description_, role="source_document")
                source_items = list(docs.values())
                nodes[key] = dict(
                    id=key,
                    type=type_,
                    stage=stage,
                    label=label,
                    symbol=symbol,
                    detail=description,
                    evidence=source_items,
                    source_url=source_items[0]["source_url"] if source_items else None,
                    counterevidence=["同一来源可用于多条关系，条数不能衡量独立证据数量。"],
                    condition="各条机制分别按冻结时登记的可观察指标与期限核验。",
                    decision_effect="shadow",
                )
            else:
                nodes[key] = dict(
                    id=key,
                    type=type_,
                    stage=stage,
                    label=label,
                    symbol=symbol,
                    detail=description,
                    source_url=evidence[0]["source_url"] if evidence else None,
                    evidence=evidence,
                    counterevidence=h["counterevidence"],
                    condition=h["invalidation"],
                    state=state,
                    hypothesis_id=None if state == "watch_only" else prefix,
                    decision_effect="shadow",
                )
            if previous:
                if type_ == "validation":
                    supplied = verification
                else:
                    supplied = proof
                edges.append(
                    dict(
                        id=prefix + "-" + type_,
                        **{"from": previous},
                        to=key,
                        label={
                            "mechanism": "可能解释",
                            "issuer": "待验证发行人关联",
                            "validation": "检验条件",
                        }[type_],
                        detail=validation_detail
                        if type_ == "validation"
                        else h["mechanism"] + " " + evidence_note,
                        evidence=supplied,
                        source_url=supplied[0]["source_url"] if supplied else None,
                        counterevidence=h["counterevidence"],
                        condition=h["invalidation"],
                        state=state,
                        path_id=prefix,
                        symbol=symbol,
                        kind=kind,
                        hypothesis_id=None if state == "watch_only" else prefix,
                        decision_effect="shadow",
                    )
                )
            previous = key
    return {"nodes": list(nodes.values()), "edges": edges, "paths": path_index}


def detail(db, identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{26}", identifier):
        return None
    rec = db.execute(
        """SELECT h.payload,o.payload,c.payload FROM world_hypotheses h JOIN world_observations o ON o.id=h.observation LEFT JOIN world_checks c ON c.hypothesis=h.id WHERE h.id=?""",
        (identifier,),
    ).fetchone()
    return (
        {
            "hypothesis": json.loads(rec[0]),
            "observation": json.loads(rec[1]),
            "check": json.loads(rec[2]) if rec[2] else None,
        }
        if rec
        else None
    )


def _explain_window(row, now, context=None):
    kind = row["kind"]
    rule = RULES[kind]
    delta = row.get("delta")
    end = _day(row.get("period_end"))
    today = now.astimezone(NY).date()
    row.update(
        threshold=rule["trigger"],
        decision_effect="shadow",
        method={
            "inventory_days": "（期初净存货＋期末净存货）÷2，除以同年主营成本，再乘该财年实际天数。主营成本缺失时只接受同年收入减已报告毛利。",
            "research_intensity": "同一份原始 10-K 的研发费用除以同年合并收入。同比变化以百分点计。",
            "relative_price": "证券期末／期初收盘价除以 SPY 期末／期初收盘价，再减 1。两者均为美元拆股可比收盘。",
        }[kind],
    )
    if row["status"] != "observed" or not _finite(delta):
        state, reason = "insufficient", row.get("reason")
    elif (kind == "research_intensity" and delta < rule["trigger"]) or abs(delta) < rule["trigger"]:
        state, reason = (
            "below_trigger",
            {
                "inventory_days": "周转变化未达到 10 天。",
                "research_intensity": "研发费用率未上升至少 1.5 个百分点。",
                "relative_price": "相对价格变化未达到 10%。",
            }[kind],
        )
    elif (
        not end
        or (kind != "relative_price" and today >= end + dt.timedelta(days=350))
        or (kind == "relative_price" and (today - end).days > 5)
    ):
        state, reason = "past_window", "形成新的前向预测的时间窗口已过，保留原始观察。"
    else:
        state, reason = "triggered", "达到预登记的研究阈值，检验结果仍待后续资料。"
    context = context or {}
    later = []
    notes = []
    if kind != "relative_price":
        if end:
            notes.append(f"此项只按完整年度计算，年度资料截止 {end}。")
        periodic = context.get("latest_periodic")
        if periodic and (not end or _day(periodic["period_end"]) > end):
            later.append(dict(periodic, role="newer_periodic_filing"))
            note = (
                "季度数值的期间与年度规则不同。"
                if periodic["form"] == "10-Q"
                else "该年度申报所需的原始字段尚未在本次对照中核齐。"
            )
            notes.append(f"已取得截至 {periodic['period_end']} 的 {periodic['form']}。{note}")
        notice = context.get("pending_results")
        if notice and (not row.get("available_at") or notice["available_at"] > row["available_at"]):
            later.append(dict(notice, role="newer_results_notice"))
            notice_period = (
                f"财务期末 {notice['period_end']}"
                if notice.get("period_end")
                else "财务期末尚未从原件确认"
            )
            notes.append(
                f"另有 {notice['available_at'][:10]} 受理的业绩公告（{notice_period}），此处没有该公告的已核验年度指标。"
            )
        if context.get("annual_source_status") == "retained":
            notes.append("本批未取得新的年度对照字段，保留上次实际观察及其取得时刻。")
    note = " ".join(notes)
    limits = list(row.get("limitations") or [])
    for item in [note, _evidence_note(kind)]:
        if item and item not in limits:
            limits.append(item)
    row.update(
        signal_state=state,
        eligibility_reason=reason,
        window_reason=reason,
        newer_sources=later,
        freshness_note=note,
        limitations=limits,
        source_status=context.get("annual_source_status") if kind != "relative_price" else None,
    )
    return row


def dashboard(db, symbol=None, when=None):
    symbol = (symbol or "").strip().upper()
    if symbol:
        clause = " WHERE symbol=?"
    else:
        clause = ""
    if symbol:
        args = (symbol,)
    else:
        args = ()
    edition = db.execute(
        "SELECT checked,payload FROM world_editions ORDER BY checked DESC,rowid DESC LIMIT 1"
    ).fetchone()
    if edition:
        updated = edition[0]
    else:
        updated = None
    current = _time(when) or dt.datetime.now(UTC)
    symbols = [
        r[0] for r in db.execute("SELECT DISTINCT symbol FROM world_observations ORDER BY symbol")
    ]
    sources = []
    for s in [symbol] if symbol else symbols:
        coverage_row = db.execute(
            "SELECT payload FROM world_coverage WHERE symbol=?", (s,)
        ).fetchone()
        if coverage_row:
            context = json.loads(coverage_row[0])
        else:
            context = {}
        for kind in RULES:
            record = db.execute(
                "SELECT o.payload,f.period FROM world_current n "
                "JOIN world_observations o ON o.id=n.observation "
                "LEFT JOIN world_conflicts f ON f.symbol=o.symbol AND f.kind=o.kind "
                "AND f.period=o.period WHERE n.symbol=? AND n.kind=?",
                (s, kind),
            ).fetchone()
            if record:
                row = json.loads(record[0])
                if record[1]:
                    row.update(
                        status="conflict", reason="同一期间的已记录来源存在不同数值，留待核对。"
                    )
                sources.append(_explain_window(row, current, context))
    join = (
        " FROM world_hypotheses h JOIN world_observations o ON o.id=h.observation "
        "LEFT JOIN world_checks c ON c.hypothesis=h.id "
        "LEFT JOIN world_conflicts f ON f.symbol=o.symbol AND f.kind=o.kind AND f.period=o.period"
    )
    if symbol:
        where = " WHERE h.symbol=?"
    else:
        where = ""
    ideas = []
    checks = []
    frozen = {}
    for payload, checked, disputed, original in db.execute(
        "SELECT h.payload,c.payload,f.created,o.payload"
        + join
        + where
        + " ORDER BY h.created DESC,h.id DESC LIMIT 100",
        args,
    ):
        hypothesis = json.loads(payload)
        if checked:
            check = json.loads(checked)
        else:
            check = None
        # Keep the same precedence in the aggregate counts below.
        if check:
            hypothesis["state"] = check["state"]
        elif disputed:
            hypothesis["state"] = "conflict"
        elif _day(hypothesis["deadline"]) < current.astimezone(NY).date():
            hypothesis["state"] = "overdue"
        else:
            hypothesis["state"] = "pending"
        hypothesis["source_disputed_at"] = disputed
        if check:
            checks.append(check)
        ideas.append(hypothesis)
        frozen[hypothesis["signal_id"]] = json.loads(original)
    total = db.execute("SELECT count(*) FROM world_hypotheses" + clause, args).fetchone()[0]
    counters = {
        k: 0 for k in ("confirmed", "refuted", "pending", "overdue", "conflict", "insufficient")
    }
    for state, n in db.execute(
        "SELECT CASE WHEN c.hypothesis IS NULL THEN "
        "CASE WHEN f.created IS NOT NULL THEN 'conflict' "
        "WHEN h.deadline<? THEN 'overdue' ELSE 'pending' END "
        "WHEN c.payload LIKE '%\"state\":\"confirmed\"%' THEN 'confirmed' "
        "ELSE 'refuted' END AS state,count(*)" + join + where + " GROUP BY state",
        (str(current.astimezone(NY).date()), *args),
    ):
        counters[state] = n
    counters.update(
        hypotheses=total,
        current_observations=len(sources),
        observations=db.execute(
            "SELECT count(*) FROM world_observations" + clause, args
        ).fetchone()[0],
        insufficient=sum(r["status"] != "observed" for r in sources),
        covered_symbols=len({r["symbol"] for r in sources}),
    )
    return {
        "state": (
            "partial"
            if any(r["status"] != "observed" for r in sources)
            else ("ready" if sources else "empty")
        ),
        "updated_at": updated,
        "mode": "forward",
        "decision_effect": "shadow",
        "policy_version": VERSION,
        "reason": "按真实原始披露和收盘观测冻结研究假设。下期结果与无变化基线同期比较。"
        if sources
        else "尚未取得该范围的原始资料。",
        "symbol": symbol or None,
        "symbols": symbols,
        "counters": counters,
        "rows": sources,
        "hypotheses": ideas,
        "checks": checks,
        "graph": _graph(
            ideas, sources, frozen, {check["hypothesis_id"]: check for check in checks}
        ),
        "retrospective": load_seed().get("retrospective"),
        "limitations": [
            "全部为研究影子，未经独立前瞻验证，不进入自动配置或交易。",
            "库存为账面价值，收入与研发费用可能受价格、汇率、收购及费用确认影响。",
            "同一份发行人年报中的指标共享原件。证券与 SPY 的价格由同一供应商提供；同一行业的观察窗口也可能重叠。",
            "查看每项指标可核对原始标签、期间、金额和接受时刻。市场价格结果不用于裁定经营假设。",
        ],
    }
