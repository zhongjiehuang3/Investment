"""Bounded US-issuer research batches for a private paper portfolio.

All returned monetary amounts are millions of USD, share counts millions of
actual period-end shares. Requests never use a user-supplied URL.
"""

import datetime as dt
import hashlib
import json
import math
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request
from zoneinfo import ZoneInfo

from discovery import DIRECTORY_URL, EXCHANGES, _document_url
import opportunity_sources as opportunities
import world_signals
from research_sources import SourceError, Unavailable, _client

DATA = Path(__file__).resolve().parent / "data"
UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
CORE = ("AAPL", "MSFT", "GOOGL", "NVDA", "COST")
PIN_LIMIT = 10
ROTATION_SIZE = 2
YEAR_LIMIT = 7
PRICE_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
PRICE_OPTIONS = "?range=5y&interval=1d&events=splits"
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK"
SUBMISSIONS = "https://data.sec.gov/submissions/"
TICKER = re.compile(r"[A-Z]{1,5}(?:-[AB])?\Z")
SEC_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}\Z")
SIC_GROUPS = {
    "20": "食品", "23": "服装制造", "26": "纸业", "27": "印刷出版", "28": "化学与制药",
    "29": "炼油", "30": "橡塑制品", "33": "基本金属", "35": "工业设备与计算机", "36": "电子设备",
    "37": "运输设备", "38": "仪器设备", "48": "通信", "49": "公用事业", "50": "耐用品批发",
    "51": "非耐用品批发", "53": "综合零售", "54": "食品零售", "56": "服装零售", "58": "餐饮",
    "59": "其他零售", "60": "存款机构", "61": "信用机构", "62": "证券", "63": "保险",
    "65": "房地产", "67": "控股投资", "73": "商业与软件服务", "80": "医疗服务",
}
# These explicitly reviewed balance-sheet / debt-note items belong only to
# the named original filing. An absent value in any new filing stays absent.
VERIFIED = {
    ("0001835632-26-000011", "debt"): (4470.6, "MRVL FY2026 Note 7（Summary of Borrowings and Outstanding Debt）：期末计息债务账面额 499.8 流动 + 3,970.8 非流动，未摊销折价与发行费用已扣除。"),
    ("0001835632-26-000011", "securities"): (21.7, "MRVL FY2026 Note 6（Fair Value Measurements）：可上市股权投资 21.7。现金等价物已含定存 72.7；排除员工递延薪酬计划资产 3.9、离职基金 0.7 与非上市股权。"),
    ("0000950170-24-087843", "debt"): (51630, "MSFT FY2024 合并资产负债表，6,693 短期债务 + 2,249 流动长期债务 + 42,688 长期债务。"),
    ("0000950170-25-100235", "debt"): (43151, "MSFT FY2025 合并资产负债表与 Note 10，明确短期零余额 + 2,999 + 40,152。"),
    ("0001193125-26-323660", "debt"): (40294, "MSFT FY2026 Note 10 · Total debt，含流动与非流动部分，剔除租赁。"),
    ("0000909832-26-000093", "debt"): (6162, "COST FY2026 资产负债表及流动性说明，公司披露期末无短期借款余额，2,248 + 3,914。"),
    ("0001045810-20-000010", "securities"): (1, "NVDA FY2020 合并资产负债表 · Marketable securities。"),
    ("0001045810-21-000010", "securities"): (10714, "NVDA FY2021 合并资产负债表 · Marketable securities。"),
    ("0001045810-22-000036", "securities"): (19218, "NVDA FY2022 合并资产负债表 · Marketable securities。"),
    ("0001045810-23-000017", "securities"): (9907, "NVDA FY2023 合并资产负债表 · Marketable securities。"),
    ("0001045810-24-000029", "securities"): (18704, "NVDA FY2024 合并资产负债表 · Marketable securities。"),
    ("0001045810-25-000023", "securities"): (34621, "NVDA FY2025 合并资产负债表 · Marketable securities。"),
    ("0001045810-20-000010", "capex"): (489, "NVDA FY2020 原始现金流量表，购置固定资产及无形资产。"),
    ("0001045810-21-000010", "capex"): (1128, "NVDA FY2021 原始现金流量表，购置固定资产及无形资产。"),
    ("0001045810-22-000036", "capex"): (976, "NVDA FY2022 原始现金流量表，购置固定资产及无形资产。"),
    ("0001045810-23-000017", "capex"): (1833, "NVDA FY2023 原始现金流量表，购置固定资产及无形资产。"),
    ("0001045810-26-000021", "securities"): (51951, "NVDA FY2026 合并资产负债表 · Marketable securities（含部分短期转售受限投资）。"),
}
FLOW_TAGS = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "ebit": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
}
BALANCE = {
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "shares": ("CommonStockSharesOutstanding",),
}
DATA_KEYS = tuple(FLOW_TAGS) + tuple(BALANCE) + ("securities", "debt")
SYMBOL_HELP = "SEC 交易所证券目录经代码、名称及同一 CIK 去重后的发行人；非 ETF/基金意图筛除仍受目录名称口径限制。"
PRICE_POLICY = "纽约完整交易日；美元日收盘。第 2 列为按成交当日股本单位还原的收盘价，第 3 列仅按拆股调整，第 4 列还原当日股数的成交量，第 5 列为当天拆股比率。价格回报不计股息。"
OPEN_POLICY = "独立 opens 表记录纽约完整交易日的美元开盘价，采用与日线第 3 列相同的最新拆股基准，无股息调整；缺少开盘报价的日期不列入。"


def _utc():
    return dt.datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _load(filename):
    with (DATA / filename).open(encoding="utf-8") as handle:
        return json.load(handle)


def load_seed():
    return _load("decision_seed.json")


class SourceClient:
    def __init__(self):
        self.client = _client()
        self.requests = 0
        self.limit = 2 + 4 * (len(CORE) + PIN_LIMIT + ROTATION_SIZE + opportunities.SYMBOL_LIMIT) + opportunities.REQUEST_LIMIT
        self.last_sec = 0.0

    def read(self, url):
        allowed_sec = re.fullmatch(
            r"https://data\.sec\.gov/(?:api/xbrl/companyfacts/CIK[0-9]{10}\.json|submissions/CIK[0-9]{10}(?:-submissions-[0-9]{3})?\.json)", url)
        allowed_price = re.fullmatch(re.escape(PRICE_BASE) + r"[A-Z]{1,5}(?:-[AB])?" + re.escape(PRICE_OPTIONS), url)
        if url != DIRECTORY_URL and not (allowed_sec or allowed_price or opportunities.allowed_url(url)):
            raise ValueError("不支持的固定来源地址。")
        if self.requests >= self.limit:
            raise Unavailable("达到本批对外资料请求预算。")
        if not allowed_price:
            time.sleep(max(0, 0.14 - (time.monotonic() - self.last_sec)))
            self.last_sec = time.monotonic()
        self.requests += 1
        req = Request(url, headers={"User-Agent": "Investment Research (investment.zhongjiehuang.com)",
                                    "Accept-Encoding": "identity"})
        try:
            with self.client.open(req, timeout=8) as r:
                if r.status != 200 or r.url != url:
                    raise Unavailable("来源返回地址或状态不符。")
                raw = r.read(16_000_001)
        except HTTPError as exc:
            raise Unavailable("来源返回 HTTP " + str(exc.code) + "。", exc.code) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise Unavailable("来源连接暂不可用。") from exc
        if len(raw) > 16_000_000 or not raw:
            raise Unavailable("来源为空或过大。")
        try:
            return json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise Unavailable("来源未返回有效 JSON。") from exc


def _parse_universe(raw, now):
    columns = [raw["fields"].index(s) for s in ("cik", "name", "ticker", "exchange")]
    by_cik = {}
    listed = 0
    for line in raw["data"]:
        cik, name, symbol, exchange = (line[i] for i in columns)
        if str(exchange).upper() not in EXCHANGES:
            continue
        listed += 1
        if (not isinstance(symbol, str) or not TICKER.fullmatch(symbol) or not isinstance(name, str)
                or not re.fullmatch(r"[1-9][0-9]{0,9}", str(cik))
                or re.search(r"\b(?:ETF|ETN|FUND|WARRANTS?|ACQUISITION CORP(?:ORATION)?|SPAC|FINANCIAL TRUST)\b", name, re.I)):
            continue
        cik = int(cik)
        item = [symbol, cik, name, exchange]
        if cik not in by_cik or symbol in CORE or (by_cik[cik][0] not in CORE and symbol < by_cik[cik][0]):
            by_cik[cik] = item
    rows = sorted(by_cik.values())
    if len(rows) < 1000 or not set(CORE).issubset({r[0] for r in rows}):
        raise SourceError("官方证券目录不足或核心公司未全部匹配。")
    return {"as_of": now[:10], "retrieved_at": now, "url": DIRECTORY_URL, "raw_rows": len(raw["data"]),
            "listed_securities": listed, "rows": rows}


def _watchlist(directory, prior, pins):
    members = {r[0]: r for r in directory["rows"]}
    requested = list(dict.fromkeys(str(p).strip().upper() for p in pins))
    valid_pins = [s for s in requested if s in members and s not in CORE]
    omitted = [s for s in requested if s not in members] + valid_pins[PIN_LIMIT:]
    pins = valid_pins[:PIN_LIMIT]
    pool = [s for s in members if s not in CORE and s not in pins]
    # The stable sorted listing is traversed between runs, independent of the
    # returns of the sampled securities. Store a symbol rather than a fragile index.
    after = prior.get("universe", {}).get("rotation_after", "")
    first = next((i for i, sym in enumerate(pool) if sym > after), 0)
    rotate = (pool[first:] + pool[:first])[:ROTATION_SIZE]
    selected = list(CORE) + pins + rotate
    return [members[s] for s in selected], rotate, pins, omitted


def _valid_date(raw):
    try:
        return dt.date.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def _filings_from(table, cik, now):
    if not isinstance(table.get("form"), list):
        raise SourceError("SEC 备案目录缺少表单列表。")
    output = []
    for i, form in enumerate(table["form"]):
        if form != "10-K":
            continue
        accession = table["accessionNumber"][i]
        end, filed = table["reportDate"][i], table["filingDate"][i]
        if not (SEC_ACCESSION.fullmatch(accession) and _valid_date(end) and _valid_date(filed) and end < filed):
            continue
        url = _document_url(cik, accession, table["primaryDocument"][i])
        if not url:
            continue
        times = table.get("acceptanceDateTime", [])
        stamp = times[i] if i < len(times) else ""
        try:
            actual = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if actual.tzinfo is None:
                raise ValueError
            known = actual.astimezone(UTC)
            timing = "SEC 接受时间"
        except (TypeError, AttributeError, ValueError):
            # Do not put a same-day close ahead of an undated after-hours filing.
            known = dt.datetime.combine(_valid_date(filed) + dt.timedelta(days=1), dt.time(0), tzinfo=NY).astimezone(UTC)
            timing = "接受时刻缺失；保守取备案日次日纽约零时"
        at = known.isoformat(timespec="seconds").replace("+00:00", "Z")
        if at <= now:
            output.append({"end": end, "filed_at": filed, "available_at": at, "availability_basis": timing,
                           "url": url, "accession": accession})
    return output


def _filing_list(client, meta, cik, now):
    recent = _filings_from(meta["filings"]["recent"], cik, now)
    archives = meta["filings"].get("files", [])
    if len({r["end"] for r in recent}) < YEAR_LIMIT and archives:
        newest = max(archives, key=lambda a: a.get("filingTo", ""))
        filename = newest.get("name", "")
        if re.fullmatch("CIK" + str(cik).zfill(10) + r"-submissions-[0-9]{3}\.json", filename):
            recent.extend(_filings_from(client.read(SUBMISSIONS + filename), cik, now))
    ordered = sorted(recent, key=lambda r: (r["end"], r["available_at"]))
    original = {}
    for row in ordered:
        original.setdefault(row["end"], row)
    return list(original.values())[-YEAR_LIMIT:]


def _fact_values(facts, filing, tag, unit="USD", flow=False):
    raw = facts.get(tag, {}).get("units", {}).get(unit, [])
    distinct = set()
    for item in raw:
        if (item.get("accn") != filing["accession"] or item.get("filed") != filing["filed_at"]
                or item.get("form") != "10-K" or item.get("end") != filing["end"]):
            continue
        start = _valid_date(item.get("start"))
        if flow:
            if not start or not 350 <= (_valid_date(filing["end"]) - start).days <= 380:
                continue
        elif item.get("start"):
            continue
        value = item.get("val")
        if type(value) in (int, float) and math.isfinite(value):
            distinct.add((item.get("start"), value))
    if len(distinct) != 1:
        return None
    start, value = next(iter(distinct))
    return value / 1_000_000, start


def _year(facts, filing, symbol):
    row = dict(filing, year=int(filing["end"][:4]), definitions={})
    notes = row["definitions"]
    def measure(tag, *, unit="USD", flow=False):
        result = _fact_values(facts, filing, tag, unit, flow)
        return result[0] if result is not None else None
    for key, tags in {**FLOW_TAGS, **BALANCE}.items():
        row[key] = None
        for tag in tags:
            hit = _fact_values(facts, filing, tag, "shares" if key == "shares" else "USD", key in FLOW_TAGS)
            if hit is not None:
                row[key] = hit[0]
                notes[key] = "us-gaap:" + tag
                if key == "revenue":
                    row["start"] = hit[1]
                break
    short = measure("MarketableSecuritiesCurrent")
    long_sec = measure("MarketableSecuritiesNoncurrent")
    if short is None:
        short = measure("ShortTermInvestments")
    row["securities"] = None
    if short is not None and long_sec is not None:
        row["securities"] = short + long_sec
        notes["securities"] = "报表列示流动与非流动有价证券之和，剔除现金等价物。"
    elif short is not None and symbol in {"MSFT", "GOOGL", "COST"}:
        row["securities"] = short
        notes["securities"] = "只加回可识别的流动可交易证券或短期投资。长期股权及其他投资另计，未假设为零。"
    current = measure("DebtCurrent")
    current_long = measure("LongTermDebtCurrent")
    long_debt = measure("LongTermDebtNoncurrent")
    borrow = measure("ShortTermBorrowings")
    paper = measure("CommercialPaper")
    row["debt"] = None
    if current is not None and long_debt is not None:
        row["debt"] = current + long_debt
        notes["debt"] = "流动有息债务整体（DebtCurrent）加非流动长期债务账面值，剔除经营租赁。"
    elif current_long is not None and long_debt is not None:
        if borrow is not None:
            row["debt"] = borrow + current_long + long_debt
            notes["debt"] = "短期借款加一年内到期及非流动长期债务，商业票据若已计入短期借款则不重复相加。"
        elif paper is not None and symbol in {"AAPL", "GOOGL"}:
            row["debt"] = paper + current_long + long_debt
            notes["debt"] = "商业票据加一年内到期及非流动长期债务，按报表账面值。"
    for field in ("debt", "securities", "capex"):
        manual = VERIFIED.get((filing["accession"], field))
        if manual and row[field] is None:
            row[field], notes[field] = manual
    row["missing"] = [key for key in DATA_KEYS if row[key] is None]
    return row


def _financials(client, company, now, notice_receiver=None):
    symbol, cik, _name, _exchange = company
    padded = str(cik).zfill(10)
    meta = client.read(SUBMISSIONS + "CIK" + padded + ".json")
    if str(meta.get("cik", "")).zfill(10) != padded:
        raise SourceError("SEC 发行人身份不匹配。")
    current = {t for t, e in zip(meta.get("tickers", []), meta.get("exchanges", [])) if str(e).upper() in EXCHANGES}
    if symbol not in current:
        raise SourceError("SEC 当期申报与证券代码不一致。")
    clock = getattr(client, "observation_clock", None)
    if notice_receiver:
        notice_receiver(opportunities.results_notice_index(company, meta, clock() if clock else now))
    forms = _filing_list(client, meta, cik, now)
    group = str(meta.get("sic", ""))[:2]
    sector = ("SIC " + group + " · " + SIC_GROUPS.get(group, "行业组 " + group)) if re.fullmatch(r"[0-9]{2}", group) else "行业未识别"
    info = {"name": meta.get("name") or company[2], "sic": str(meta.get("sic", "")), "sector": sector,
            "industry": meta.get("sicDescription") or "", "sector_code": group, "financials_checked_at": now}
    if not forms and "10-Q" not in meta["filings"]["recent"].get("form", []):
        return dict(info, years=[], financial_status="未取得美国原始年度 10-K（境外 20-F 暂不比较）。")
    payload = client.read(FACTS + padded + ".json")
    if str(payload.get("cik", "")).zfill(10) != padded:
        raise SourceError("SEC 财务发行人标识不匹配。")
    facts = payload.get("facts", {}).get("us-gaap", {})
    if not facts:
        return dict(info, years=[], financial_status="缺少可比的美国 GAAP 标准事实。")
    received = clock() if clock else now
    info["world_facts"] = world_signals.extract_facts(company, meta, payload, received, filings=forms)
    observation = opportunities.latest_observation(company, meta, payload, received)
    return dict(info, years=[_year(facts, f, symbol) for f in forms],
                financial_status="已按原始 10-K 备案与期间筛选。" if forms else "仅取得季度申报；年度估值基础待补充。",
                periodic_observation=observation)


def _market_data(client, symbol, now):
    if symbol != "SPY" and not TICKER.fullmatch(symbol):
        raise SourceError("未知行情代码。")
    raw = client.read(PRICE_BASE + symbol + PRICE_OPTIONS)
    result = (raw.get("chart", {}).get("result") or [None])[0]
    if not result:
        raise Unavailable("无有效行情资料。")
    meta = result["meta"]
    if (meta.get("symbol") != symbol or meta.get("currency") != "USD"
            or meta.get("exchangeTimezoneName") != "America/New_York"):
        raise SourceError("行情的代码、币种或交易所时区不匹配。")
    now_ny = dt.datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(NY)
    complete = now_ny.date().isoformat()
    include_today = now_ny.time() >= dt.time(16, 20)
    quotes = result["indicators"]["quote"][0]
    times = result.get("timestamp", [])
    closes = quotes.get("close", [])
    volumes = quotes.get("volume", [None] * len(times))
    opens = quotes.get("open")
    if not isinstance(opens, list) or len(opens) != len(times):
        opens = [None] * len(times)
    if not times or len(times) != len(closes) or len(times) != len(volumes):
        raise SourceError("日线字段缺失或长度不一致。")
    splits = {}
    for event in result.get("events", {}).get("splits", {}).values():
        day = dt.datetime.fromtimestamp(event["date"], NY).date().isoformat()
        numerator, denominator = event["numerator"], event["denominator"]
        if not (numerator > 0 and denominator > 0):
            raise SourceError("拆股比率无效。")
        ratio = numerator / denominator
        if day in splits and splits[day] != ratio:
            raise SourceError("同日拆股记录冲突。")
        splits[day] = ratio
    hint = meta.get("priceHint", 2)
    hint = hint if type(hint) is int and 2 <= hint <= 6 else 2
    pending = sorted(splits, reverse=True)
    cursor, factor = 0, 1.0
    entries, opening = [], []
    for stamp, close, volume, open_value in reversed(list(zip(times, closes, volumes, opens))):
        day = dt.datetime.fromtimestamp(stamp, NY).date().isoformat()
        while cursor < len(pending) and pending[cursor] > day:
            factor *= splits[pending[cursor]]
            cursor += 1
        if day > complete or (day == complete and not include_today):
            continue
        if type(open_value) in (int,float) and math.isfinite(open_value) and open_value>0:
            raw_open = open_value * factor
            traded_open = round(raw_open, max(hint, 4 if raw_open < 1 else 2))
            if traded_open > 0:
                opening.append([day, round(traded_open / factor, 6)])
        if not isinstance(close, (int, float)) or not math.isfinite(close) or close <= 0:
            continue
        v = round(volume / factor) if isinstance(volume, (int, float)) and math.isfinite(volume) and volume >= 0 else None
        raw_close = close * factor
        # Respect vendor display precision on the original historical share
        # basis. Retain fractional split-comparable prices for older sessions.
        traded_close = round(raw_close, max(hint, 4 if raw_close < 1 else 2))
        entries.append([day, traded_close, round(traded_close / factor, 6), v, splits.get(day, 1)])
    entries.reverse()
    opening.reverse()
    if not entries or any(a[0] >= b[0] for rows in (entries,opening) for a,b in zip(rows, rows[1:])):
        raise SourceError("可用收盘不足或日期重复。")
    return entries, opening


def _market(client, symbol, now):
    return _market_data(client, symbol, now)[0]


def _asset(client, company, previous, now):
    symbol, cik, name, exchange = company
    result = dict(previous, symbol=symbol, cik=cik, name=name, exchange=exchange, stale=False, warnings=[],
                  source_url=f"https://www.sec.gov/edgar/browse/?CIK={cik}", price_url=f"https://finance.yahoo.com/quote/{symbol}/history/")
    result.setdefault("sector", "行业未识别")
    notice_index = None
    normalized = previous.get("normalized_results_filing")
    def receive_index(index):
        nonlocal notice_index
        notice_index = index
    try:
        fresh = _financials(client, company, now, receive_index)
        audit = fresh.get("periodic_observation", {})
        observations = audit.get("measurements", [])
        report = next((m for m in observations if m.get("metric")=="operating_margin" and m.get("verification")=="verified"),None)
        if report and (not normalized or (report["period_end"],report["available_at"]) >=
                       (normalized["period_end"],normalized["available_at"])):
            normalized={key:report[key] for key in ("symbol","cik","accession","period_end","form","available_at","observed_at","source_url","filed_at")}
        old_years = previous.get("years", [])
        new_years = fresh["years"]
        if old_years and (not new_years or old_years[-1]["end"] > new_years[-1]["end"]):
            raise Unavailable("新回应缺少已核验的最近财报。")
        # Keep contemporaneous observations only for the exact same filing.
        # Tag previously known values if a transient source omission occurs.
        prior_years = {y["accession"]: y for y in old_years}
        for y in new_years:
            old = prior_years.get(y["accession"], {})
            reused = [k for k in y["missing"] if old.get(k) is not None]
            for k in reused:
                y[k] = old[k]
                y["definitions"][k] = old["definitions"][k]
            if reused:
                y["retained_fields"] = reused
                y["missing"] = [k for k in DATA_KEYS if y[k] is None]
                result["stale"] = True
                result["warnings"].append(str(y["year"]) + " 同备案沿用原核验项目：" + "、".join(reused))
        result.update(fresh)
    except (SourceError, KeyError, ValueError, TypeError, IndexError) as exc:
        result["years"] = previous.get("years", [])
        result["stale"] = True
        result["warnings"].append("财报更新失败，沿用既有可用记录。 " + str(exc)[:130])
    result["normalized_results_filing"] = normalized
    result["results_notices_coverage"] = opportunities.results_notice_coverage(notice_index, normalized) if notice_index else "unavailable"
    result["results_notices_checked_at"] = notice_index["observed_at"] if result["results_notices_coverage"]=="checked" else None
    result["results_notices_read_at"] = notice_index["observed_at"] if notice_index else None
    result["results_notices_count"] = len(notice_index["notices"]) if notice_index else None
    result.setdefault("recent_results_notice",None)
    if notice_index:
        clock=getattr(client,"observation_clock",None)
        resolved_at=clock() if clock else now
        # Merge an earlier frozen notice if a transient/truncated response omitted it;
        # only a reconciled newer periodic filing can clear the earlier warning.
        known=list(notice_index["notices"])
        old=previous.get("recent_results_notice")
        if old and all(n["accession"]!=old["accession"] for n in known): known.append(old)
        result["recent_results_notice"]=opportunities.pending_results_notice(known,normalized,resolved_at)
    try:
        bars, opens = _market_data(client, symbol, now)
        old_bars = previous.get("bars", [])
        if old_bars and (bars[-1][0] < old_bars[-1][0] or len(bars) < len(old_bars) * 0.9):
            raise Unavailable("新报价历史短于既有覆盖。")
        result.update(bars=bars, opens=opens, prices_checked_at=now)
    except (SourceError, KeyError, ValueError, TypeError, IndexError) as exc:
        result["bars"] = previous.get("bars", [])
        result["opens"] = previous.get("opens", [])
        result["stale"] = True
        result["warnings"].append("行情更新失败，沿用既有可用记录。 " + str(exc)[:130])
    return result


def refresh(prior=None, progress=None, pinned_symbols=()):
    """Refresh bounded core, rotating, tracked and cross-issuer event candidates."""
    if prior is None:
        prior = load_seed() if (DATA / "decision_seed.json").exists() else {}
    client, now = SourceClient(), _utc()
    client.observation_clock = _utc
    warnings = []
    directory_stale = False
    if progress:
        progress(0, 2 + len(CORE) + ROTATION_SIZE, "读取 SEC 证券目录")
    try:
        directory = _parse_universe(client.read(DIRECTORY_URL), now)
    except (SourceError, TypeError, KeyError, ValueError, IndexError):
        directory = _load("decision_universe.json")
        directory_stale = True
        warnings.append("实时证券目录不可用，使用 " + directory["as_of"] + " 的 SEC 目录快照。")
    if progress:
        progress(1, 3 + len(CORE) + ROTATION_SIZE, "在 SEC 全市场定期申报中寻找经营变化")
    batch = opportunities.collect(client, directory, prior, now, pinned_symbols or (), clock=_utc)
    selected, rotation, pinned, omitted = _watchlist(directory, prior, pinned_symbols or ())
    selected_symbols = {r[0] for r in selected}
    event_candidates = set(batch["event_selected"]) - selected_symbols
    selected.extend(r for r in directory["rows"] if r[0] in event_candidates)
    warnings.extend(batch["warnings"])
    total = len(selected) + 3
    client.limit = 2 + 4 * len(selected) + opportunities.REQUEST_LIMIT
    if omitted:
        warnings.append("持仓或待成交标的超出跟踪容量或不在已核验目录：" + "、".join(omitted))
    bench = dict(prior.get("benchmark", {}), symbol="SPY", price_url="https://finance.yahoo.com/quote/SPY/history/", stale=False)
    if progress:
        progress(2, total, "取得 SPY 完整日线")
    try:
        new_bars, new_opens = _market_data(client, "SPY", now)
        old_bars = bench.get("bars", [])
        if old_bars and (new_bars[-1][0] < old_bars[-1][0] or len(new_bars) < len(old_bars) * 0.9):
            raise Unavailable("基准历史报价覆盖异常缩短。")
        bench.update(bars=new_bars, opens=new_opens, prices_checked_at=now)
    except (SourceError, TypeError, KeyError, ValueError, IndexError) as exc:
        bench["bars"] = bench.get("bars", [])
        bench["opens"] = bench.get("opens", [])
        bench["stale"] = True
        warnings.append("SPY 行情更新失败，沿用既有记录。 " + str(exc)[:130])
    latest_bench = bench["bars"][-1][0] if bench["bars"] else None
    if latest_bench and (_valid_date(now[:10]) - _valid_date(latest_bench)).days > 6:
        bench["stale"] = True
        warnings.append("SPY 最新收盘距本次收集超过六个自然日。")
    assets = {}
    tracked_audits, tracked_values = [], []
    for i, company in enumerate(selected):
        symbol = company[0]
        if progress:
            progress(3+i, total, "核对 " + symbol + " 的当时备案与日线")
        previous = prior.get("assets", {}).get(symbol, {})
        if previous and previous.get("cik") != company[1]:
            previous = {}
        entry = _asset(client, company, previous, now)
        observed = entry.pop("periodic_observation", None)
        if observed:
            tracked_values.extend(observed.pop("measurements"))
            tracked_audits.append(observed)
        else:
            tracked_audits.append({"symbol":symbol,"status":"source_unavailable" if entry["stale"] else "no_public_periodic_filing"})
        if latest_bench and entry["bars"] and entry["bars"][-1][0] != latest_bench:
            entry["stale"] = True
            entry["warnings"].append("最新完整收盘与 SPY 交易日不同。")
        if entry["bars"] and (_valid_date(now[:10]) - _valid_date(entry["bars"][-1][0])).days > 6:
            entry["stale"] = True
            entry["warnings"].append("证券最新收盘距本次收集超过六个自然日。")
        if entry["years"] and (_valid_date(now[:10]) - _valid_date(entry["years"][-1]["end"])).days > 550:
            entry["stale"] = True
            entry["warnings"].append("最近年度财务期间距今超过 550 天。")
        assets[symbol] = entry
        warnings.extend(symbol + " " + w for w in entry["warnings"])
    if progress:
        progress(total, total, "完成本批覆盖与缺项核对")
    completed_at = _utc()
    measurements, events = opportunities.merge_observations(batch["measurements"],tracked_values,tracked_audits,completed_at)
    coverage = batch["event_coverage"]
    coverage.update(tracked_inspected=tracked_audits,tracked_verified=sum(r["status"]=="verified" for r in tracked_audits),
                    total_active_events=len(events),total_measurements=len(measurements))
    all_symbols = [r[0] for r in directory["rows"]]
    return {
        "collected_at": completed_at, "currency": "USD", "units": "百万美元 / 百万股", "bar_policy": PRICE_POLICY,
        "open_policy": OPEN_POLICY, "events": events, "measurements": measurements, "filing_leads": batch["filing_leads"],
        "event_market_context": opportunities.market_context(assets, [*batch["filing_leads"],*measurements], completed_at),
        "universe": {
            "total": len(all_symbols), "raw_rows": directory["raw_rows"], "listed_securities": directory["listed_securities"],
            "scope": SYMBOL_HELP, "url": DIRECTORY_URL, "as_of": directory["as_of"], "directory_stale": directory_stale,
            "screened": list(assets), "core": list(CORE), "rotated": rotation, "pinned": pinned,
            "uncovered_pins": omitted, "pin_limit": PIN_LIMIT, "rotation_after": rotation[-1] if rotation else "",
            "eligible_directory_sha256": hashlib.sha256("|".join(all_symbols).encode()).hexdigest(),
            "request_count": client.requests, "request_cap": client.limit,
            "event_selected": batch["event_selected"], "event_coverage": batch["event_coverage"],
            "detail": "在 SEC 跨发行人 10-Q/10-K 中筛出可比经营变化，每批最多核验四份原始披露并加入两家公司；另覆盖五家核心、两家轮换及最多十家持仓或待交易发行人。年度估值适用非金融美国 GAAP；存在覆盖及存续偏差。",
        },
        "assets": assets, "benchmark": bench, "warnings": warnings,
    }


def observe_prices(prior, symbols, progress=None):
    """Price-only maintenance when the operator has paused new research."""
    client, now = SourceClient(), _utc()
    watch = [s for s in dict.fromkeys(symbols) if TICKER.fullmatch(s) and s != "SPY"][:PIN_LIMIT]
    result = {"benchmark": {}, "assets": {}, "collected_at":now, "warnings":[]}
    for index,symbol in enumerate(["SPY",*watch]):
        if progress:
            progress(index,len(watch)+1,"仅核验 " + symbol + " 的观察日线")
        try:
            bars,opens=_market_data(client,symbol,now)
        except (SourceError,ValueError,KeyError,TypeError,IndexError):
            result["warnings"].append(symbol+" 当前日线不可用，保留此前资料")
            continue
        if symbol=="SPY": result["benchmark"]={"bars":bars,"opens":opens}
        else: result["assets"][symbol]={"bars":bars,"opens":opens}
    return result
