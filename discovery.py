"""Discover public filing leads. Resolve issuer identity before building any SEC URL."""

import json
import re
import time
import unicodedata
from datetime import date, datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request

from research_sources import SourceError, Unavailable, _client


DIRECTORY_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data"
EXCHANGES = {"NASDAQ", "NYSE", "NYSE AMERICAN", "NYSE ARCA", "CBOE", "TXSE"}
# SEC exchange crosswalk checked on 2026-12-02. A fallback resolves only the
# issuer. Its current ticker and every filing date are rechecked with EDGAR.
FALLBACK = (
    (320193, "Apple Inc.", "AAPL", "Nasdaq"),
    (789019, "MICROSOFT CORP", "MSFT", "Nasdaq"),
    (1045810, "NVIDIA CORP", "NVDA", "Nasdaq"),
    (1652044, "Alphabet Inc.", "GOOGL", "Nasdaq"),
    (1652044, "Alphabet Inc.", "GOOG", "Nasdaq"),
    (1018724, "AMAZON COM INC", "AMZN", "Nasdaq"),
    (1326801, "Meta Platforms, Inc.", "META", "Nasdaq"),
    (1318605, "Tesla, Inc.", "TSLA", "Nasdaq"),
    (1067983, "BERKSHIRE HATHAWAY INC", "BRK-B", "NYSE"),
    (1067983, "BERKSHIRE HATHAWAY INC", "BRK-A", "NYSE"),
    (937966, "ASML HOLDING NV", "ASML", "Nasdaq"),
    (1046179, "TAIWAN SEMICONDUCTOR MANUFACTURING CO LTD", "TSM", "NYSE"),
)
# Ordered by filing date after each group gets room. High-frequency current
# reports will not crowd the latest annual or interim filing out of the list.
FORMS = {
    "10-K": ("年度报告", "annual"),
    "20-F": ("境外发行人年度报告", "annual"),
    "40-F": ("加拿大发行人年度报告", "annual"),
    "10-Q": ("季度报告", "quarter"),
    "8-K": ("重大事项公告", "current"),
    "6-K": ("境外发行人公告", "current"),
}
LIMITS = {"annual": 2, "quarter": 2, "current": 2}
ITEM_LABELS = {
    "1.01": "重大合同",
    "2.01": "资产收购或处置",
    "2.02": "经营业绩与财务状况",
    "2.03": "债务义务",
    "2.05": "退出或处置成本",
    "2.06": "重大减值",
    "4.01": "会计师变更",
    "4.02": "此前财报的可靠性",
    "5.02": "董事或高管变动及薪酬",
    "5.07": "股东表决",
    "7.01": "公平披露",
    "8.01": "其他事项",
    "9.01": "财务报表与附件",
}
_cached_directory = None


def _json_source(url):
    if url != DIRECTORY_URL and not re.fullmatch(re.escape(SUBMISSIONS) + r"\d{10}\.json", url, flags=re.ASCII):
        raise ValueError("此地址不在公告来源范围内。")
    request = Request(
        url,
        headers={
            "User-Agent": "Investment Research (investment.zhongjiehuang.com)",
            "Accept-Encoding": "identity",
        },
    )
    try:
        with _client().open(request, timeout=8) as response:
            if response.status != 200 or response.url != url:
                raise Unavailable("SEC 未按预期返回备案目录。")
            payload = response.read(4_000_001)
    except HTTPError as exc:
        raise Unavailable("SEC 备案服务返回 HTTP " + str(exc.code) + "。", exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise Unavailable("SEC 备案服务暂时无法连接。") from exc
    if not payload or len(payload) > 4_000_000:
        raise Unavailable("SEC 备案文件超过限制或为空。")
    try:
        return json.loads(payload)
    except (UnicodeDecodeError, ValueError) as exc:
        raise Unavailable("SEC 备案服务未返回有效的公开数据。") from exc


def _directory():
    global _cached_directory
    now = time.monotonic()
    if _cached_directory and now < _cached_directory[0]:
        return _cached_directory[1]
    raw = _json_source(DIRECTORY_URL)
    try:
        indexes = [raw["fields"].index(k) for k in ("cik", "name", "ticker", "exchange")]
        result = []
        for row in raw["data"]:
            cik, name, ticker, exchange = (row[i] for i in indexes)
            if (
                str(exchange).upper() in EXCHANGES
                and re.fullmatch(r"[1-9][0-9]{0,9}", str(cik))
                and isinstance(name, str)
                and isinstance(ticker, str)
                and re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,20}", ticker)
            ):
                result.append((int(cik), name, ticker, exchange))
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise SourceError("SEC 公司与证券代码目录的格式发生变更。") from exc
    if not result:
        raise SourceError("SEC 公司目录缺少可核验的交易所上市记录。")
    _cached_directory = (now + 6 * 3600, result)
    return result


def _name(text):
    # Keep whole words and fold only conventional corporate suffixes. A theme
    # containing an issuer name never counts as a company-name match.
    words = re.findall(r"[a-z0-9]+", text.casefold())
    while words and words[-1] in {
        "inc",
        "incorporated",
        "corporation",
        "corp",
        "limited",
        "ltd",
        "company",
        "co",
        "plc",
        "nv",
        "sa",
        "de",
        "new",
    }:
        words.pop()
    return " ".join(words)


def _resolve(query, rows, allow_prefix=True):
    ticker = query.upper().lstrip("$").replace(".", "-")
    by_symbol = [row for row in rows if row[2].upper().replace(".", "-") == ticker]
    key = _name(query)
    matches = by_symbol
    if not matches and key:
        matches = [row for row in rows if _name(row[1]) == key]
        if not matches and allow_prefix and len(key) >= 4:
            matches = [row for row in rows if _name(row[1]).startswith(key + " ")]
    unique = {(row[0], row[2]): row for row in matches}
    if len(unique) == 1:
        return next(iter(unique.values())), ""
    if unique:
        options = "、".join(sorted({row[2] for row in unique.values()})[:5])
        return None, "名称对应多个证券代码，如 " + options + "。请用确切代码重新查询。"
    return None, "未找到唯一的美国交易所上市发行人。请核对证券代码或使用英文公司全名；主题研究可手动补充来源。"


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _document_url(cik, accession, filename):
    if (
        not isinstance(cik, int)
        or not 0 < cik < 10**10
        or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", str(accession))
        or not re.fullmatch(r"[a-zA-Z0-9][A-Za-z0-9._-]{0,180}\.(?:html?|pdf)", str(filename), re.I)
        or ".." in filename
    ):
        return None
    return f"{ARCHIVE}/{cik}/{accession.replace('-', '')}/{filename}"


def _items(data, cik, symbol):
    recent = data.get("filings", {}).get("recent")
    if not isinstance(recent, dict):
        raise SourceError("SEC 回应中缺少备案记录。")
    required = ["form", "accessionNumber", "filingDate", "reportDate", "primaryDocument"]
    if any(not isinstance(recent.get(key), list) for key in required):
        raise SourceError("SEC 备案清单格式发生变化。")
    size = len(recent["form"])
    topics = recent.get("items", [""] * size)
    if any(len(recent[key]) != size for key in required) or len(topics) != size:
        raise SourceError("SEC 备案字段长度不一致。")
    today = datetime.now(timezone.utc).date()
    candidates = []
    for form, accession, submitted, period, filename, topics_text in zip(
        *(recent[k] for k in required), topics
    ):
        original = form[:-2] if isinstance(form, str) and form.endswith("/A") else form
        if original not in FORMS:
            continue
        filed = _date(submitted)
        if not filed or filed > today:
            continue
        url = _document_url(cik, accession, filename)
        if not url:
            continue
        label, category = FORMS[original]
        if form != original:
            label += "修订"
        when = _date(period)
        description = ["待人工核验"]
        if when and when <= filed:
            description.append(("报告期末 " if category != "current" else "报告事项日期 ") + when.isoformat())
        if original == "8-K":
            topic_codes = re.findall(r"(?<!\d)[1-9]\.\d{2}(?!\d)", str(topics_text))
            if topic_codes:
                description.append("申报事项 " + "、".join(ITEM_LABELS.get(t, t) for t in topic_codes[:6]))
        description.append("SEC 备案号 " + accession)
        if category == "annual":
            description.append("可核对业务模式、风险因素及合并报表")
        elif category == "quarter":
            description.append("可与上年同期核对业绩变化及管理层解释")
        else:
            description.append("打开正文查阅事项与附件")
        item = {
            "title": symbol + " · " + str(form) + " " + label,
            "date": submitted,
            "detail": " · ".join(description),
            "url": url,
        }
        candidates.append((submitted, accession, category, item))
    seen = set()
    counts = dict.fromkeys(LIMITS, 0)
    selected = []
    for _, accession, category, item in sorted(candidates, key=lambda row: row[:2], reverse=True):
        if counts[category] == LIMITS[category] or accession in seen:
            continue
        counts[category] += 1
        seen.add(accession)
        selected.append(item)
    return selected


def discover(query):
    """Resolve a ticker or conservative name and return SEC filing leads, without making an investment judgment."""
    empty = {"symbol": "", "name": "", "message": "", "items": []}
    if not isinstance(query, str):
        return dict(empty, message="请输入证券代码或英文公司名。")
    query = unicodedata.normalize("NFKC", query).strip()
    if (
        not 1 <= len(query) <= 100
        or not re.fullmatch(r"[A-Za-z0-9$ &'.,/()-]+", query)
        or "//" in query
        or len(query.split()) > 16
        or not _name(query)
    ):
        return dict(
            empty, message="公告检索支持美国交易所股票代码或英文公司名，例如 MSFT；主题可手动补充来源。"
        )
    try:
        directory = _directory()
    except Unavailable:
        company, issue = _resolve(query, FALLBACK, allow_prefix=False)
        if company is None:
            raise
    else:
        company, issue = _resolve(query, directory)
    if company is None:
        return dict(empty, message=issue)
    cik, name, symbol, _exchange = company
    data = _json_source(SUBMISSIONS + str(cik).zfill(10) + ".json")
    if str(data.get("cik", "")).zfill(10) != str(cik).zfill(10):
        raise SourceError("SEC 回应的发行人编号与上市公司目录不一致。")
    active = {
        ticker
        for ticker, exchange in zip(data.get("tickers", []), data.get("exchanges", []))
        if str(exchange).upper() in EXCHANGES
    }
    if symbol not in active:
        return dict(empty, message="该公司目录与当前申报的证券代码不一致。请核对现用代码后重新查询。")
    items = _items(data, cik, symbol)
    message = (
        "已取得 SEC 备案线索。请打开原文核对期间、口径和反证，再形成判断。"
        if items
        else "最近备案清单中没有匹配的财报或事项公告。可在公司投资者关系页面核对。"
    )
    return {"symbol": symbol, "name": data.get("name") or name, "message": message, "items": items}
