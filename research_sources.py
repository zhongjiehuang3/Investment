"""Apple annual financials from SEC EDGAR. No user-provided URLs or external libraries."""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from io import BytesIO
from zipfile import BadZipFile, ZipFile
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener


DATA_DIR = Path(__file__).resolve().parent / "data"
CIK = "0000320193"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
FILINGS_URL = "https://data.sec.gov/submissions/CIK0000320193.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/320193/"
ARCHIVE_PATH = re.compile(r"0000320193\d{8}/aapl-\d{8}\.htm\Z")
IR_DETAIL = "https://investor.apple.com/sec-filings/sec-filings-details/default.aspx?FilingId="
IR_FILES = "https://d18rn0p25nwr6d.cloudfront.net/CIK-0000320193/"
# The Apple IR filing detail pages link each package. The SHA-256 is of
# the corresponding SEC Archives *_htm.xml with normalized line endings.
# Unrecognized future filings must use SEC directly or report partial data.
IR_MIRRORS = {
    "0000320193-22-000108": (
        "16157374",
        "c7685fbb-659e-4f17-b3ab-45567a68679e",
        "dac9e831be896ba463f7884303b6fb7dda0d1711b1f3dd3a9ebfbff6d5c6c0c4",
    ),
    "0000320193-23-000106": (
        "17028298",
        "2dc74fb5-5855-4ae5-b597-05cc283b78bd",
        "81b746e2fd1a3ad20e194238836bfdf51af201c029d12fb7b5571641f1482cd7",
    ),
    "0000320193-24-000123": (
        "17933082",
        "53c56576-cfea-40d7-a051-e56c227a8e8e",
        "3a92292b828de4752583203da7268ede2789fefa8a05a60de3479d55bec4f964",
    ),
    "0000320193-25-000079": (
        "18880179",
        "0453c202-7e60-443d-b451-d785ee48e1f9",
        "f62cf015796d08b1988d935e448df096f9d5058045804fc4cc2566d91eb309fc",
    ),
    "0000320193-26-000026": (
        "19895604",
        "b3e6a945-e2e9-419e-9012-5176611f9d37",
        "37f94433c26fd431ccc4e8b7186b8dd8c22ad2820beb87a920c6e72255bfe26e",
    ),
}
IR_URLS = frozenset(IR_FILES + package + ".zip" for _, package, _ in IR_MIRRORS.values())
PERIOD_FLOW = "财年累计"
PERIOD_END = "财年末"
MONEY = "百万美元"
SHARES = "百万股"
MILLION = Decimal(1_000_000)
PRODUCT_AXIS = "srt:ProductOrServiceAxis"
SEC_NS = "{http://www.xbrl.org/2003/instance}"
DIM_NS = "{http://xbrl.org/2006/xbrldi}"
IX_NS = "{http://www.xbrl.org/2013/inlineXBRL}"
NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


class SourceError(RuntimeError):
    """The previous verified revision should be retained when extraction fails."""


class Unavailable(SourceError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


# key, financial-statement label, taxonomy concept, timing. Segment facts are
# matched on the exact axis AND member in the original inline XBRL filing.
FIELDS = {
    "revenue": ("营业收入", "RevenueFromContractWithCustomerExcludingAssessedTax", PERIOD_FLOW),
    "operating_income": ("经营利润", "OperatingIncomeLoss", PERIOD_FLOW),
    "operating_cashflow": (
        "经营活动现金流",
        "NetCashProvidedByUsedInOperatingActivities",
        PERIOD_FLOW,
    ),
    "capex": ("购建固定资产支出", "PaymentsToAcquirePropertyPlantAndEquipment", PERIOD_FLOW),
    "net_income": ("净利润", "NetIncomeLoss", PERIOD_FLOW),
    "cash": ("现金及现金等价物", "CashAndCashEquivalentsAtCarryingValue", PERIOD_END),
    "current_securities": ("流动有价证券", "MarketableSecuritiesCurrent", PERIOD_END),
    "noncurrent_securities": ("非流动有价证券", "MarketableSecuritiesNoncurrent", PERIOD_END),
    "commercial_paper": ("商业票据", "CommercialPaper", PERIOD_END),
    "current_term_debt": ("流动定期债务", "LongTermDebtCurrent", PERIOD_END),
    "noncurrent_term_debt": ("非流动定期债务", "LongTermDebtNoncurrent", PERIOD_END),
    "shares": ("期末在外普通股", "CommonStockSharesOutstanding", PERIOD_END),
    "diluted_average_shares": (
        "稀释加权平均股数",
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        PERIOD_FLOW,
    ),
    "tax_expense": ("所得税费用", "IncomeTaxExpenseBenefit", PERIOD_FLOW),
    "pretax_income": (
        "税前利润",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        PERIOD_FLOW,
    ),
    "research_expense": ("研发费用", "ResearchAndDevelopmentExpense", PERIOD_FLOW),
    "services_revenue": (
        "服务收入",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        PERIOD_FLOW,
    ),
    "services_cost": ("服务销售成本", "CostOfGoodsAndServicesSold", PERIOD_FLOW),
    "products_revenue": (
        "产品收入",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        PERIOD_FLOW,
    ),
    "products_cost": ("产品销售成本", "CostOfGoodsAndServicesSold", PERIOD_FLOW),
}
SEGMENTS = {
    "services_revenue": "us-gaap:ServiceMember",
    "services_cost": "us-gaap:ServiceMember",
    "products_revenue": "us-gaap:ProductMember",
    "products_cost": "us-gaap:ProductMember",
}
SHARE_KEYS = {"shares", "diluted_average_shares"}
NOTES = {
    "capex": "现金流量表中购建不动产、厂房及设备的付款，按现金支出额正数展示。",
    "cash": "资产负债表日的现金及现金等价物，另列有价证券。",
    "shares": "资产负债表日实际在外普通股，按百万股展示。估值分母使用此值。",
    "diluted_average_shares": "整个财年计算稀释每股收益用的加权平均股数。",
    "services_revenue": "按服务类别披露的净收入，含部分产品售价中分配给服务的递延价值摊销。",
    "services_cost": "与服务净收入相对应的销售成本，来自服务类别维度。",
    "products_revenue": "按产品类别披露的净收入，剔除列为服务的部分。",
    "products_cost": "与产品净收入相对应的销售成本，来自产品类别维度。",
}
# operation, operands, label, method, unit, timing
CALCULATIONS = {
    "fcf": (
        "difference",
        ("operating_cashflow", "capex"),
        "自由现金流观察值",
        "经营活动现金流减购建固定资产支出。该观察值含融资项目影响，估值另建企业自由现金流。",
        MONEY,
        PERIOD_FLOW,
    ),
    "marketable_securities": (
        "sum",
        ("current_securities", "noncurrent_securities"),
        "有价证券",
        "流动与非流动有价证券之和，按资产负债表账面值。",
        MONEY,
        PERIOD_END,
    ),
    "debt": (
        "sum",
        ("commercial_paper", "current_term_debt", "noncurrent_term_debt"),
        "有息债务",
        "商业票据、流动定期债务及非流动定期债务的账面价值合计。租赁、经营负债另计。",
        MONEY,
        PERIOD_END,
    ),
    "operating_margin": (
        "ratio",
        ("operating_income", "revenue"),
        "经营利润率",
        "经营利润除以营业收入，再乘以 100。",
        "%",
        PERIOD_FLOW,
    ),
    "services_gross_profit": (
        "difference",
        ("services_revenue", "services_cost"),
        "服务毛利",
        "服务净收入减服务销售成本。",
        MONEY,
        PERIOD_FLOW,
    ),
    "products_gross_profit": (
        "difference",
        ("products_revenue", "products_cost"),
        "产品毛利",
        "产品净收入减产品销售成本。",
        MONEY,
        PERIOD_FLOW,
    ),
    "services_gross_margin": (
        "ratio",
        ("services_gross_profit", "services_revenue"),
        "服务毛利率",
        "服务毛利除以服务收入，再乘以 100。",
        "%",
        PERIOD_FLOW,
    ),
    "products_gross_margin": (
        "ratio",
        ("products_gross_profit", "products_revenue"),
        "产品毛利率",
        "产品毛利除以产品收入，再乘以 100。",
        "%",
        PERIOD_FLOW,
    ),
    "effective_tax_rate": (
        "ratio",
        ("tax_expense", "pretax_income"),
        "历史有效税率",
        "财年所得税费用除以税前利润，再乘以 100。估值中的长期税率为独立假设。",
        "%",
        PERIOD_FLOW,
    ),
}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_apple():
    """Load the last bundled verified edition, without network access."""
    with (DATA_DIR / "apple.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def definitions():
    result = {}
    for key, (label, tag, timing) in FIELDS.items():
        result[key] = {
            "label": label,
            "unit": SHARES if key in SHARE_KEYS else MONEY,
            "period_type": timing,
            "method": NOTES.get(key, "Apple 合并财务报表列报的" + label + "，换算为百万美元。"),
            "kind": "披露事实",
            "xbrl": "us-gaap:" + tag,
        }
    for key, (_, components, label, method, unit, timing) in CALCULATIONS.items():
        result[key] = {
            "label": label,
            "unit": unit,
            "method": method,
            "period_type": timing,
            "kind": "确定性计算",
            "components": list(components),
        }
    return result


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Unavailable("SEC 来源发生重定向，已停止连接。", code)


def _client():
    tls = ssl.create_default_context()
    # Python.org macOS builds can lack their own CA symlink. Use the system
    # trust bundle and keep both certificate and hostname checks enabled.
    if sys.platform == "darwin" and not tls.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        tls.load_verify_locations(cafile="/etc/ssl/cert.pem")
    return build_opener(ProxyHandler({}), _NoRedirect(), HTTPSHandler(context=tls))


def _fetch(client, url):
    if (
        url not in (FACTS_URL, FILINGS_URL)
        and url not in IR_URLS
        and not (url.startswith(ARCHIVE) and ARCHIVE_PATH.fullmatch(url[len(ARCHIVE) :]))
    ):
        raise ValueError("仅可连接指定的 Apple SEC 资料。")
    req = Request(
        url,
        headers={
            "User-Agent": "Investment Research (investment.zhongjiehuang.com)",
            "Accept-Encoding": "identity",
        },
    )
    try:
        with client.open(req, timeout=9) as response:
            if response.status != 200 or response.url != url:
                raise Unavailable("SEC 来源未按预期返回。")
            raw = response.read(12_000_001)
    except HTTPError as exc:
        raise Unavailable("SEC 来源返回 HTTP " + str(exc.code) + "。", exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise Unavailable("SEC 来源暂时无法连接。") from exc
    if not raw or len(raw) > 12_000_000:
        raise Unavailable("SEC 来源为空或超过大小限制。")
    return raw


def _filings(data, today):
    if str(data.get("cik", "")).zfill(10) != CIK:
        raise SourceError("SEC 发行人标识与 Apple 不符。")
    recent = data["filings"]["recent"]
    selected = {}
    for form, filed, end, accession, doc in zip(
        *(
            recent[k]
            for k in ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument")
        )
    ):
        if form != "10-K" or filed > today or end in selected:
            continue
        if not re.fullmatch(r"0000320193-\d{2}-\d{6}", accession):
            raise SourceError("SEC 备案号格式变更。")
        if doc != "aapl-" + end.replace("-", "") + ".htm":
            raise SourceError("SEC 主文档名称发生变更。")
        selected[end] = {
            "end": end,
            "filed": filed,
            "accession": accession,
            "url": ARCHIVE + accession.replace("-", "") + "/" + doc,
        }
        if len(selected) == 5:
            break
    if not selected:
        raise SourceError("未找到 Apple 年度 10-K。")
    return sorted(selected.values(), key=lambda item: item["end"])


def _facts_for(facts, filing):
    reported = {}
    start = None
    for key, (_, tag, timing) in FIELDS.items():
        if key in SEGMENTS:
            continue
        unit = "shares" if key in SHARE_KEYS else "USD"
        items = facts.get(tag, {}).get("units", {}).get(unit, [])
        matches = {}
        for item in items:
            if (
                item.get("accn") != filing["accession"]
                or item.get("end") != filing["end"]
                or item.get("form") != "10-K"
                or item.get("filed") != filing["filed"]
            ):
                continue
            if timing == PERIOD_FLOW:
                if not item.get("start"):
                    continue
                span = (date.fromisoformat(item["end"]) - date.fromisoformat(item["start"])).days
                if not 350 <= span <= 380:
                    continue
            elif "start" in item:
                continue
            matches[(item.get("start"), item["val"])] = item
        if len(matches) > 1:
            raise SourceError("同一财年的 SEC 事实存在冲突：" + tag)
        if matches:
            fact = next(iter(matches.values()))
            reported[key] = Decimal(str(fact["val"])) / MILLION
            if fact.get("start"):
                if start and start != fact["start"]:
                    raise SourceError("SEC 年度流量项目的起始日期不一致。")
                start = fact["start"]
    if not start or "revenue" not in reported:
        raise SourceError("SEC Companyfacts 尚缺完整财年营业收入。")
    return start, reported


def _inline_number(node):
    if node.get(NIL) in ("true", "1"):
        return None
    raw = "".join(node.itertext()).strip()
    form = node.get("format", "").split(":")[-1].lower()
    if form in {"fixed-zero", "zerodash", "numdash"} and raw in {"-", "–", "—", "−"}:
        return Decimal(0)
    # Accept only ordinary US numeric presentation and XBRL scale/sign.
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", raw):
        return None
    try:
        scale = int(node.get("scale", "0"))
        if not -12 <= scale <= 12:
            return None
        number = Decimal(raw.replace(",", "")) * Decimal(10) ** scale
    except (ValueError, InvalidOperation):
        return None
    return -number if node.get("sign") == "-" else number


def _inline_facts(raw, start, end):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise SourceError("无法读取带外部文档声明的 SEC 资料。")
    # EDGAR occasionally appends an HTML-only traffic script with a raw & in
    # its URL. Strip inert script / noscript elements before parsing XBRL.
    raw = re.sub(rb"<(script|noscript)\b[^>]*>.*?</\1\s*>", b"", raw, flags=re.I | re.S)
    return _target_facts(ET.fromstring(raw), start, end, inline=True)


def _target_facts(tree, start, end, inline):
    contexts = {}
    for context in tree.iter(SEC_NS + "context"):
        if context.findtext(".//" + SEC_NS + "identifier") != CIK:
            continue
        instant = context.findtext(".//" + SEC_NS + "instant")
        if instant == end:
            timing = PERIOD_END
        elif (
            context.findtext(".//" + SEC_NS + "startDate") == start
            and context.findtext(".//" + SEC_NS + "endDate") == end
        ):
            timing = PERIOD_FLOW
        else:
            continue
        if context.find(".//" + DIM_NS + "typedMember") is not None:
            continue
        members = [(m.get("dimension"), m.text) for m in context.iter(DIM_NS + "explicitMember")]
        if not members:
            dim = None
        elif len(members) == 1 and members[0][0] == PRODUCT_AXIS:
            dim = members[0][1]
        else:
            continue
        contexts[context.get("id")] = (timing, dim)
    units = {
        unit.get("id"): unit.findtext(SEC_NS + "measure") for unit in tree.iter(SEC_NS + "unit")
    }
    by_concept = {("us-gaap:" + spec[1], spec[2], SEGMENTS.get(k)): k for k, spec in FIELDS.items()}
    found = {}
    nodes = tree.iter(IX_NS + "nonFraction") if inline else tree
    for node in nodes:
        ctx = contexts.get(node.get("contextRef"))
        if not ctx:
            continue
        if inline:
            name = node.get("name")
        elif node.tag.startswith("{http://fasb.org/us-gaap/"):
            name = "us-gaap:" + node.tag.split("}", 1)[1]
        else:
            continue
        key = by_concept.get((name, *ctx))
        if not key or units.get(node.get("unitRef")) != (
            "xbrli:shares" if key in SHARE_KEYS else "iso4217:USD"
        ):
            continue
        if inline:
            value = _inline_number(node)
        else:
            token = (node.text or "").strip()
            value = Decimal(token) if re.fullmatch(r"-?\d+(?:\.\d+)?", token, re.ASCII) else None
        if value is None:
            continue
        anchor = node.get("id", "")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9._:/+=-]{0,1023}", anchor):
            anchor = ""
        candidate = (value / MILLION, anchor)
        if key in found and found[key][0] != candidate[0]:
            raise SourceError("年报同口径数值冲突：" + FIELDS[key][0])
        found.setdefault(key, candidate)
    return found


def _ir_instance(client, filing, start):
    page, package, expected_hash = IR_MIRRORS[filing["accession"]]
    url = IR_FILES + package + ".zip"
    filename = "aapl-" + filing["end"].replace("-", "") + "_htm.xml"
    try:
        # Read exactly one known member into bounded memory, without extracting
        # any path, schema, executable, or linked file supplied by a document.
        with ZipFile(BytesIO(_fetch(client, url))) as archive:
            entry = archive.getinfo(filename)
            if archive.namelist().count(filename) != 1 or not 0 < entry.file_size <= 4_000_000:
                raise SourceError("苹果 IR 实例大小或成员标识不符。")
            raw = archive.read(entry).replace(b"\r\n", b"\n").strip()
    except (BadZipFile, KeyError) as exc:
        raise SourceError("苹果 IR 的备案 XBRL 包格式已变化。") from exc
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_hash:
        raise SourceError("苹果 IR 实例与此 SEC 备案的已核验指纹不一致。")
    tree = ET.fromstring(raw)
    expected = {
        "DocumentType": "10-K",
        "DocumentPeriodEndDate": filing["end"],
        "EntityCentralIndexKey": CIK,
    }
    for tag, value in expected.items():
        found = {
            node.text
            for node in tree.findall("{*}" + tag)
            if node.tag.startswith("{http://xbrl.sec.gov/dei/")
        }
        if found != {value}:
            raise SourceError("苹果 IR 实例的发行人、文档类型或期间不一致。")
    facts = _target_facts(tree, start, filing["end"], inline=False)
    if "revenue" not in facts:
        raise SourceError("苹果 IR 实例缺少同期间的营业收入。")
    return facts, {"ir_url": IR_DETAIL + page, "ir_package_url": url, "instance_sha256": digest}


def _num(value):
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else float(value)


def _calculated_values(values, origins, source_id, url):
    for key, (op, components, _label, method, _unit, _timing) in CALCULATIONS.items():
        numbers = [values[c] for c in components]
        value = None
        if all(x is not None for x in numbers):
            if op == "sum":
                value = sum(numbers, Decimal(0))
            elif op == "difference":
                value = numbers[0] - numbers[1]
            elif numbers[1] != 0:
                value = (numbers[0] * 100 / numbers[1]).quantize(Decimal("0.000001"))
        values[key] = value
        origins[key] = {
            "source_id": source_id,
            "url": url,
            "locator": method,
            "components": list(components),
            "verification": "由披露项目计算" if value is not None else "缺少输入",
        }


def _build_year(
    filing, start, reported, inline, cached_row, cached_source, checked_at, mirror=None
):
    end = filing["end"]
    source_id = "apple-10k-" + end[:4]
    url = filing["url"]
    values, origins = {}, {}
    for key, (label, tag, timing) in FIELDS.items():
        value = reported.get(key)
        locator = (
            ("合并资产负债表" if timing == PERIOD_END else "合并财务报表") + " · us-gaap:" + tag
        )
        origin = {
            "source_id": source_id,
            "url": url,
            "locator": locator,
            "verification": "SEC Companyfacts",
            "retrieved_at": checked_at,
        }
        if key in inline:
            detailed, anchor = inline[key]
            if value is not None and value != detailed:
                raise SourceError("年报原文与 Companyfacts 不一致：" + label)
            value = detailed
            origin["url"] = url + (("#" + quote(anchor, safe="")) if anchor else "")
            origin["verification"] = (
                "年报原文与 Companyfacts 交叉核验" if key in reported else "年报分类项目"
            )
            if mirror:
                origin["verification"] = (
                    "苹果 IR 同备案 XBRL 与 SEC Companyfacts 交叉核验"
                    if key in reported
                    else "苹果 IR 同备案 XBRL 分类项目"
                )
                origin["via_url"] = mirror["ir_url"]
            if key in SEGMENTS:
                origin["locator"] += " · " + PRODUCT_AXIS + " / " + SEGMENTS[key]
        elif (
            key in SEGMENTS
            and cached_row
            and cached_source
            and cached_source.get("accession") == filing["accession"]
        ):
            old = cached_row["values"].get(key)
            if old is not None:
                value = Decimal(str(old))
                origin = dict(cached_row["provenance"][key])
                origin["verification"] = "沿用同一备案的已核验分类数据"
        if value is None:
            origin["verification"] = "未取得同口径数据"
        values[key] = value
        origins[key] = origin
    _calculated_values(values, origins, source_id, url)
    if None not in (values["services_revenue"], values["products_revenue"]) and (
        values["services_revenue"] + values["products_revenue"] != values["revenue"]
    ):
        raise SourceError("产品和服务收入分项与合并收入不符。")
    return {
        "year": int(end[:4]),
        "start": start,
        "end": end,
        "filed_at": filing["filed"],
        "source_id": source_id,
        "values": {k: _num(v) for k, v in values.items()},
        "provenance": origins,
    }


def refresh_apple(progress=None, prior=None):
    """Return a fresh data edition. Never writes research history. Optional callback (done,total,detail)."""
    client = _client()
    checked_at = utc_now()
    total = 7
    if progress:
        progress(0, total, "核对 Apple SEC 备案清单")
    try:
        filings = _filings(json.loads(_fetch(client, FILINGS_URL)), checked_at[:10])
        if progress:
            progress(1, len(filings) + 2, "读取 SEC Companyfacts")
        time.sleep(0.18)
        facts_data = json.loads(_fetch(client, FACTS_URL))
    except (KeyError, ValueError, TypeError) as exc:
        raise SourceError("SEC 数据格式已变化。") from exc
    if str(facts_data.get("cik", "")).zfill(10) != CIK:
        raise SourceError("SEC Companyfacts 发行人与 Apple 不符。")
    if prior is None and (DATA_DIR / "apple.json").exists():
        prior = load_apple()
    prior = prior or {}
    cached_by_end = {x["end"]: x for x in prior.get("years", [])}
    with (DATA_DIR / "apple_research.json").open(encoding="utf-8") as data:
        research = json.load(data)
    years, warnings = [], []
    sources = dict(research["sources"])
    skip_archive = False
    for index, filing in enumerate(filings):
        if progress:
            progress(
                index + 2, len(filings) + 2, "核对 " + filing["end"][:4] + " 财年原文与 XBRL 项目"
            )
        start, reported = _facts_for(facts_data["facts"]["us-gaap"], filing)
        source_id = "apple-10k-" + filing["end"][:4]
        prior_source = prior.get("sources", {}).get(source_id)
        inline, filing_digest, mirror = {}, None, None
        reason = "SEC 原文入口暂不可用。"
        if not skip_archive:
            time.sleep(0.18)
            try:
                raw = _fetch(client, filing["url"])
                inline = _inline_facts(raw, start, filing["end"])
                if "revenue" not in inline:
                    raise SourceError("SEC 主文档未识别到完整收入项目。")
                filing_digest = hashlib.sha256(raw).hexdigest()
            except Unavailable as exc:
                reason = str(exc)
                skip_archive = exc.status in {401, 403, 429} or exc.status is None
            except ET.ParseError:
                reason = "SEC 原文格式暂不支持。"
        if not inline and filing["accession"] in IR_MIRRORS:
            try:
                inline, mirror = _ir_instance(client, filing, start)
            except Unavailable:
                reason += " 苹果 IR 备援也未能连接。"
        if not inline:
            warnings.append(
                filing["end"][:4]
                + " 年："
                + reason
                + " 合并项目取自 SEC Companyfacts，分类项目沿用已核验值或标为缺失。"
            )
        row = _build_year(
            filing,
            start,
            reported,
            inline,
            cached_by_end.get(filing["end"]),
            prior_source,
            checked_at,
            mirror,
        )
        years.append(row)
        cached_match = (
            prior_source
            if prior_source and prior_source.get("accession") == filing["accession"]
            else {}
        )
        sources[source_id] = {
            "id": source_id,
            "title": "Apple FY" + str(row["year"]) + " Form 10-K",
            "publisher": "Apple · SEC EDGAR",
            "url": filing["url"],
            "filed_at": filing["filed"],
            "period": row["start"] + " — " + row["end"],
            "accession": filing["accession"],
            "sha256": filing_digest or cached_match.get("sha256"),
            "retrieved_at": checked_at if filing_digest else cached_match.get("retrieved_at"),
            "kind": "经审计年度申报",
            "facts_url": FACTS_URL,
            "document_provider": "Apple 投资者关系 XBRL"
            if mirror
            else ("SEC EDGAR" if inline else "同备案已有分类资料"),
            "facts_checked_at": checked_at,
        }
        if mirror:
            sources[source_id].update(mirror)
            sources[source_id]["ir_checked_at"] = checked_at
    if progress:
        progress(len(filings) + 2, len(filings) + 2, "已校验年度事实、分类收入和口径")
    fingerprint = [
        [r["start"], r["end"], sources[r["source_id"]]["accession"], r["values"]] for r in years
    ]
    fingerprint.append(research)
    return {
        "schema_version": 1,
        "ticker": "AAPL",
        "name": "Apple 苹果",
        "currency": "USD",
        "market": "NASDAQ",
        "data_mode": "真实资料",
        "as_of": years[-1]["end"],
        "retrieved_at": checked_at,
        "source_fingerprint": hashlib.sha256(
            json.dumps(fingerprint, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "definitions": definitions(),
        "sources": sources,
        "years": years,
        "hypotheses": research["hypotheses"],
        "graph": research["graph"],
        "business": research["business"],
        "research_as_of": research["research_as_of"],
        "warnings": list(dict.fromkeys(warnings)),
        "scope": "最近五份原始年度 10-K，各财年按当期提交数值；季度、后续修订及重述需另行核对。",
    }


if __name__ == "__main__":
    # Deliberately print to stdout by default. Runtime refresh callers control
    # persistence and can atomically bind a specific edition to their snapshots.
    json.dump(refresh_apple(), sys.stdout, ensure_ascii=False, indent=2)
    print()
