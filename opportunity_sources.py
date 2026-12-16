"""Bounded event discovery from SEC periodic filing metadata and original-accession XBRL facts."""

import datetime as dt
import math
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

from discovery import EXCHANGES, _document_url
from research_sources import SourceError

UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
INDEX = "https://efts.sec.gov/LATEST/search-index"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK"
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK"
LOOKBACK_DAYS = 7
FILING_LIMIT = 4
SYMBOL_LIMIT = 2
HISTORY_LIMIT = 360
LEAD_LIMIT = 100
REQUEST_LIMIT = 1 + 2 * FILING_LIMIT
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}\Z")
INDEX_PATTERN = re.compile(
    re.escape(INDEX) + r"\?forms=10-Q%2C10-K&startdt=(\d{4}-\d{2}-\d{2})&enddt=(\d{4}-\d{2}-\d{2})\Z"
)
TAGS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "operating_income": ("OperatingIncomeLoss",),
    "gross_profit": ("GrossProfit",),
    "research_spending": ("ResearchAndDevelopmentExpense",),
}
RULES = {
    "revenue": ("营业收入", 0.10, "revenue_growth", "revenue_decline"),
    "operating_margin": ("经营利润率", 0.03, "margin_expansion", "margin_compression"),
    "research_spending": (
        "研发费用",
        0.15,
        "research_expansion",
        "research_contraction",
    ),
}
LIMITATIONS = {
    "revenue": "同期收入变化还可能来自价格、收购、汇率或客户组合；销量及订单需另行核验。",
    "operating_margin": "经营利润率受一次性费用、会计口径及业务组合影响；同一来源的两个指标并非独立验证。",
    "research_spending": "研发费用反映支出，技术突破、产品性能、商业化和未来现金流尚需独立证据。",
}


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def timestamp(value):
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(UTC) if parsed.tzinfo is not None else None
    except (ValueError, AttributeError):
        return None


def utc(value):
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def index_url(now):
    last = timestamp(now).astimezone(NY).date()
    return f"{INDEX}?forms=10-Q%2C10-K&startdt={last - dt.timedelta(days=LOOKBACK_DAYS)}&enddt={last}"


def allowed_url(url):
    match = INDEX_PATTERN.fullmatch(url)
    if not match:
        return False
    start, end = map(day, match.groups())
    return bool(start and end and (end - start).days == LOOKBACK_DAYS)


def indexed_filings(raw, directory, now):
    by_cik = {row[1]: row for row in directory["rows"]}
    obj = raw["hits"]
    if not isinstance(obj["hits"], list) or raw.get("timed_out") or raw.get("_shards", {}).get("failed", 0):
        raise SourceError("SEC 跨发行人检索结果不完整。")
    end = timestamp(now).astimezone(NY).date()
    start = end - dt.timedelta(days=LOOKBACK_DAYS)
    unique = {}
    collisions = set()
    for hit in obj["hits"][:LEAD_LIMIT]:
        if not isinstance(hit, dict) or not isinstance(hit.get("_source"), dict):
            continue
        source = hit["_source"]
        form = source.get("form")
        ciks = source.get("ciks")
        if (
            form not in ("10-Q", "10-K")
            or source.get("file_type") != form
            or source.get("sequence") != 1
            or not isinstance(ciks, list)
            or len(ciks) != 1
            or not re.fullmatch(r"[0-9]{10}", str(ciks[0]))
        ):
            continue
        cik = int(ciks[0])
        issuer = by_cik.get(cik)
        accession = source.get("adsh", "")
        filed, period = day(source.get("file_date")), day(source.get("period_ending"))
        if (
            not issuer
            or not ACCESSION.fullmatch(str(accession))
            or not filed
            or not period
            or not start <= filed <= end
            or period > filed
        ):
            continue
        ident, delim, document = str(hit.get("_id", "")).partition(":")
        url = _document_url(cik, accession, document)
        if ident != accession or not delim or not url:
            continue
        filing = {
            "id": f"SEC:{cik}:{accession}",
            "symbol": issuer[0],
            "cik": cik,
            "form": form,
            "accession": accession,
            "period_end": str(period),
            "filed_at": str(filed),
            "source_url": url,
            "verification": "filing_lead",
            "discovery_origin": "cross_issuer_index",
            "observed_at": now,
            "published_at": None,
            "available_at": None,
            "valid_until": None,
            "review_status": "outside_batch_budget",
            "gaps": ["exact_acceptance_and_xbrl_pending"],
        }
        key = cik, accession
        if key in unique and unique[key] != filing:
            collisions.add(key)
        unique[key] = filing
    return [f for k, f in unique.items() if k not in collisions]


def _original(company, filing, meta, payload, observed):
    symbol, cik = company[:2]
    code = str(cik).zfill(10)
    registered = {
        t for t, e in zip(meta.get("tickers", []), meta.get("exchanges", [])) if str(e).upper() in EXCHANGES
    }
    if (
        str(meta.get("cik", "")).zfill(10) != code
        or str(payload.get("cik", "")).zfill(10) != code
        or str(filing.get("cik", "")).zfill(10) != code
        or symbol not in registered
    ):
        return None, "identity_mismatch"
    acc = filing.get("accession")
    form = filing.get("form")
    filed = day(filing.get("filed_at"))
    if not ACCESSION.fullmatch(str(acc)) or form not in ("10-Q", "10-K") or not filed:
        return None, "unsupported_filing"
    recent = meta.get("filings", {}).get("recent", {})
    indices = [i for i, v in enumerate(recent.get("accessionNumber", [])) if v == acc]
    keys = ("form", "reportDate", "filingDate", "primaryDocument")
    if len(indices) != 1 or any(
        not isinstance(recent.get(k), list) or len(recent[k]) <= indices[0] for k in keys
    ):
        return None, "filing_mismatch"
    i = indices[0]
    period = day(recent["reportDate"][i])
    primary = _document_url(cik, acc, recent["primaryDocument"][i])
    if (
        not period
        or period > filed
        or not primary
        or recent["form"][i] != form
        or recent["filingDate"][i] != str(filed)
        or filing.get("period_end") not in (None, str(period))
        or filing.get("source_url") not in (None, primary)
    ):
        return None, "filing_mismatch"
    dates = recent.get("acceptanceDateTime") or []
    accepted = timestamp(dates[i]) if i < len(dates) else None
    # A next-business-day filing date can follow an after-hours acceptance.
    if accepted and abs((filed - accepted.astimezone(NY).date()).days) > 7:
        return None, "filing_mismatch"
    available = accepted or dt.datetime.combine(filed + dt.timedelta(days=1), dt.time(), NY).astimezone(UTC)
    if available > observed or period > available.astimezone(NY).date():
        return None, "not_yet_public"
    for j, other in enumerate(recent.get("form", [])):
        if (
            other != form + "/A"
            or j >= len(recent["reportDate"])
            or j >= len(recent["filingDate"])
            or recent["reportDate"][j] != str(period)
        ):
            continue
        changed = day(recent["filingDate"][j])
        amendment = timestamp(dates[j]) if j < len(dates) else None
        if not amendment and changed:
            amendment = dt.datetime.combine(changed + dt.timedelta(days=1), dt.time(), NY).astimezone(UTC)
        if amendment and available <= amendment <= observed:
            return None, "amendment_requires_review"
    base = {
        "symbol": symbol,
        "cik": cik,
        "form": form,
        "accession": acc,
        "period_end": str(period),
        "filed_at": str(filed),
        "published_at": utc(accepted) if accepted else None,
        "available_at": utc(available),
        "source_url": primary,
        "facts_url": FACTS + code + ".json",
        "submissions_url": SUBMISSIONS + code + ".json",
        "availability_basis": "SEC 原件接受时刻" if accepted else "缺少接受时刻；保守取备案日后首个纽约零时",
        "observed_at": utc(observed),
        "valid_until": utc(
            min(
                available + dt.timedelta(days=125 if form == "10-Q" else 150),
                dt.datetime.combine(
                    period + dt.timedelta(days=185 if form == "10-Q" else 465), dt.time(23, 59, 59), NY
                ),
            )
        ),
        "discovery_origin": filing.get("discovery_origin", "issuer_submissions"),
    }
    return base, None


def _period_values(facts, tag, base):
    items = facts.get(tag, {}).get("units", {}).get("USD", [])
    end = day(base["period_end"])
    lower, upper = (76, 105) if base["form"] == "10-Q" else (350, 380)
    values = defaultdict(set)
    for row in items:
        if (
            not isinstance(row, dict)
            or row.get("accn") != base["accession"]
            or row.get("form") != base["form"]
            or row.get("filed") != base["filed_at"]
        ):
            continue
        a, b, number = day(row.get("start")), day(row.get("end")), row.get("val")
        if (
            not a
            or not b
            or b > end
            or not lower <= (b - a).days <= upper
            or type(number) not in (int, float)
            or not math.isfinite(number)
        ):
            continue
        if b == end or 350 <= (end - b).days <= 380:
            values[(a, b)].add(number)
    current = [period for period in values if period[1] == end]
    prior = [p for p in values if p[1] != end]
    if len(current) > 1 or len(prior) > 1 or any(len(x) != 1 for x in values.values()):
        return None, True
    if not current or not prior:
        return None, False
    cur, old = current[0], prior[0]
    if not 350 <= (cur[0] - old[0]).days <= 380 or abs((cur[1] - cur[0]).days - (old[1] - old[0]).days) > 8:
        return None, True
    return {
        "tag": "us-gaap:" + tag,
        "unit": "USD million",
        "current": next(iter(values[cur])) / 1e6,
        "previous": next(iter(values[old])) / 1e6,
        "period_start": str(cur[0]),
        "period_end": str(cur[1]),
        "prior_period_start": str(old[0]),
        "prior_period_end": str(old[1]),
    }, False


def _inputs(facts, base):
    pairs, issues = {}, []
    for metric, tags in TAGS.items():
        choices, conflict = [], False
        for tag in tags:
            pair, clash = _period_values(facts, tag, base)
            conflict |= clash
            if pair:
                choices.append(pair)
        if conflict or len({tuple(v for k, v in p.items() if k != "tag") for p in choices}) > 1:
            issues.append(metric + ":conflict")
        elif choices:
            pairs[metric] = choices[0]
        else:
            issues.append(metric + ":missing")
    return pairs, issues


def verify_filing(company, filing, meta, companyfacts, observed_at):
    """Return qualifying changes and an audit incl. all comparable below-threshold measurements."""
    observed = timestamp(observed_at)
    audit = {
        "accession": filing.get("accession"),
        "symbol": company[0],
        "status": "filing_lead",
        "gaps": [],
        "measurements": [],
    }
    if observed is None:
        audit["status"] = "invalid_observation_time"
        return [], audit
    base, issue = _original(company, filing, meta, companyfacts, observed)
    if issue:
        audit["status"] = issue
        return [], audit
    pairs, missing = _inputs(companyfacts.get("facts", {}).get("us-gaap", {}), base)
    audit.update(
        gaps=missing,
        available_at=base["available_at"],
        source_url=base["source_url"],
        published_at=base["published_at"],
        valid_until=base["valid_until"],
    )
    observations = []
    for key, (label, limit, up, down) in RULES.items():
        name = "revenue" if key == "operating_margin" else key
        pair = pairs.get(name)
        if not pair:
            continue
        period_keys = (
            "period_start",
            "prior_period_start",
            "period_end",
            "prior_period_end",
        )
        # Differently sized quarters are never combined into one margin or evidence set.
        inputs = {k: p for k, p in pairs.items() if all(p[x] == pair[x] for x in period_keys)}
        before, after = pair["previous"], pair["current"]
        if key == "operating_margin":
            profit = inputs.get("operating_income")
            if not profit or min(before, after) <= 0:
                continue
            before, after = profit["previous"] / before, profit["current"] / after
            change = after - before
        else:
            change = after / before - 1 if before > 0 and after >= 0 else None
        crossed = change is not None and abs(change) + 1e-12 >= limit
        amount = key != "operating_margin"
        event = dict(
            base,
            id=f"SEC:{base['cik']}:{base['accession']}:{key}",
            metric=key,
            metric_label=label,
            verification="verified",
            previous=before,
            current=after,
            unit="USD million" if amount else "ratio",
            inputs=inputs,
            **{k: pair[k] for k in period_keys},
            delta_ratio=change if amount else None,
            delta_points=None if amount else change,
            signal=(up if change > 0 else down) if crossed else "below_threshold",
            threshold=limit,
            threshold_crossed=crossed,
            gaps=missing[:],
            limitations=[LIMITATIONS[key]],
            evidence_basis="同一份原始 SEC 申报的 us-gaap 公司层面美元事实；单季匹配上年同季，年度匹配上年全年。",
        )
        observations.append(event)
    audit["status"] = (
        "verified"
        if observations
        else ("conflict" if any(x.endswith(":conflict") for x in missing) else "missing_comparables")
    )
    audit["measurements"] = observations
    return [
        x for x in observations if x["threshold_crossed"] and observed <= timestamp(x["valid_until"])
    ], audit


def latest_observation(company, meta, facts, observed_at):
    """Use the same latest original filing policy for every already scheduled issuer."""
    recent = meta.get("filings", {}).get("recent", {})
    observed = timestamp(observed_at)
    candidates = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in ("10-Q", "10-K"):
            continue
        try:
            end = day(recent["reportDate"][i])
            submitted = day(recent["filingDate"][i])
            accession = recent["accessionNumber"][i]
        except (IndexError, TypeError, KeyError):
            continue
        if not end or not submitted or end > submitted or not ACCESSION.fullmatch(str(accession)):
            continue
        filing = {
            "cik": company[1],
            "accession": accession,
            "form": form,
            "filed_at": str(submitted),
            "period_end": str(end),
            "discovery_origin": "tracked_issuer_submissions",
        }
        candidates.append(filing)
    for filing in sorted(candidates, key=lambda x: (x["period_end"], x["filed_at"]), reverse=True):
        _, audit = verify_filing(company, filing, meta, facts, utc(observed))
        if audit["status"] != "not_yet_public":
            return audit
    return {
        "symbol": company[0],
        "status": "no_public_periodic_filing",
        "measurements": [],
        "gaps": [],
    }


def _merge(prior, fresh):
    # IDs bind one issuer, accession and metric. Retain evidence of any conflicting reread.
    by_id = {
        e["id"]: dict(e)
        for e in prior
        if isinstance(e, dict) and e.get("id") and e.get("verification") in ("verified", "conflict")
    }
    for e in fresh:
        old = by_id.get(e["id"])
        if not old:
            by_id[e["id"]] = e
        elif old["verification"] != "conflict":
            fingerprint = (
                "current",
                "previous",
                "unit",
                "period_start",
                "prior_period_start",
                "period_end",
                "prior_period_end",
                "available_at",
                "source_url",
            )
            common = set(e["inputs"]) & set(old["inputs"])
            if any(e[k] != old.get(k) for k in fingerprint) or any(
                e["inputs"][k] != old["inputs"][k] for k in common
            ):
                by_id[e["id"]] = dict(
                    old,
                    verification="conflict",
                    threshold_crossed=False,
                    conflict_observed_at=e["observed_at"],
                    competing_values={
                        "current": e["current"],
                        "previous": e["previous"],
                        "inputs": e["inputs"],
                    },
                    gaps=list(dict.fromkeys(old.get("gaps", []) + ["accession_reread:conflict"])),
                )
            # Preserve the inputs actually witnessed on first observation. An enriched observation must not be backdated.
    return sorted(by_id.values(), key=lambda e: (e["available_at"], e["id"]), reverse=True)[:HISTORY_LIMIT]


def merge_observations(prior, findings, audits, stamp):
    cutoff = timestamp(stamp)

    def observed_by_cutoff(row):
        accepted = timestamp(row.get("available_at"))
        received = timestamp(row.get("observed_at"))
        return accepted is not None and received is not None and accepted <= received <= cutoff

    merged = _merge(
        [x for x in prior if observed_by_cutoff(x)], [x for x in findings if observed_by_cutoff(x)]
    )
    # A conflicting reread invalidates previously accepted inputs even when the
    # new response contains no measurable pair to pass through _merge.
    clashes = {
        row["accession"]: {g.split(":")[0] for g in row.get("gaps", []) if g.endswith(":conflict")}
        for row in audits
        if row.get("accession")
    }
    amendments = {
        r["accession"]
        for r in audits
        if r.get("accession") and r.get("status") == "amendment_requires_review"
    }
    for m in merged:
        fields = clashes.get(m["accession"], set()) & set(m["inputs"])
        amended = m["accession"] in amendments
        if (fields or amended) and m["verification"] == "verified":
            m.update(
                verification="conflict",
                threshold_crossed=False,
                conflict_observed_at=stamp,
                gaps=list(
                    dict.fromkeys(
                        m.get("gaps", [])
                        + [k + ":conflict" for k in sorted(fields)]
                        + (["amendment_requires_review"] if amended else [])
                    )
                ),
            )
    obs = timestamp(stamp)
    events = [
        e
        for e in merged
        if e["verification"] == "verified"
        and e["threshold_crossed"]
        and timestamp(e["available_at"]) <= obs <= timestamp(e["valid_until"])
    ]
    # Offer the newest relevant measurement per issuer/metric. A later below-threshold
    # quarter is valid evidence and retires the older signal instead of silently extending it.
    latest = {}
    for item in merged:
        key = item["cik"], item["metric"]
        if key not in latest or (item["period_end"], item["available_at"]) > (
            latest[key]["period_end"],
            latest[key]["available_at"],
        ):
            latest[key] = item
    events = [e for e in events if latest[e["cik"], e["metric"]]["id"] == e["id"]]
    return merged, events


def _choose_symbols(events, verified, lookup, tracked):
    candidates = {}
    for event in events:
        if event["accession"] not in verified or event["cik"] not in lookup:
            continue
        company = candidates.setdefault(event["symbol"], {})
        company[event["metric"]] = event

    def order(symbol):
        e = candidates[symbol]
        revenue = e.get("revenue", {}).get("delta_ratio")
        margin = e.get("operating_margin", {}).get("delta_points")
        confirmed = revenue is not None and margin is not None and revenue * margin > 0
        multiple_measures = len(e) > 1
        return (
            symbol not in tracked,
            not confirmed,
            not multiple_measures,
            -abs(revenue or 0),
            symbol,
        )

    ranking = sorted(candidates, key=order)
    if not ranking:
        return []
    pick = ranking[0]
    # Reserve a comparison slot where revenue and margin move in opposite directions.
    adverse = next(
        (
            s
            for s in ranking[1:]
            if (candidates[s].get("revenue", {}).get("delta_ratio") or 0)
            * (candidates[s].get("operating_margin", {}).get("delta_points") or 0)
            < 0
        ),
        None,
    )
    return list(dict.fromkeys([pick] + ([adverse] if adverse else []) + ranking))[:SYMBOL_LIMIT]


def collect(client, directory, prior, now, tracked=(), clock=None):
    """Rank recent SEC filing leads by disclosure time; verify at most four origins per batch."""
    url = index_url(now)
    lookup = {r[1]: r for r in directory["rows"]}
    tracked = set(tracked)
    historical = prior.get("universe", {}).get("event_coverage", {})
    seen = set(historical.get("reviewed_accessions", []))
    seen.update(
        r["accession"]
        for r in historical.get("inspected", [])
        if r.get("status") in ("verified", "missing_comparables")
    )
    coverage = {
        "source_url": url,
        "facts_source": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
        "observed_at": now,
        "lookback_days": LOOKBACK_DAYS,
        "index_limit": LEAD_LIMIT,
        "filing_limit": FILING_LIMIT,
        "symbol_limit": SYMBOL_LIMIT,
        "request_limit": REQUEST_LIMIT,
        "checked_filings": 0,
        "verified_filings": 0,
        "index_hits": None,
        "index_total": None,
        "matched_filings": None,
        "result_truncated": None,
        "inspected": [],
        "status": "available",
        "selection_basis": "先跟踪已有观察，再核对营收与经营利润率同向的经营变化，并预留对照给营收与利润率反向的披露。同类按营收同比绝对变动排序。本批排位仅决定研究资源。",
    }
    findings, leads, warnings = [], [], []
    start_count = client.requests
    try:
        raw = client.read(url)
        leads = indexed_filings(raw, directory, now)
        receipt = clock() if clock else now
        coverage["index_observed_at"] = receipt
        for lead in leads:
            lead["observed_at"] = receipt
        hits = raw["hits"]
        total = hits.get("total", {})
        exact = total.get("value") if isinstance(total, dict) else total
        coverage.update(
            index_hits=len(hits["hits"]),
            index_total=exact,
            matched_filings=len(leads),
            result_truncated=(
                (
                    len(hits["hits"]) < exact
                    or (isinstance(total, dict) and total.get("relation", "eq") != "eq")
                )
                if isinstance(exact, int)
                else None
            ),
        )
    except (SourceError, KeyError, TypeError, ValueError, IndexError) as exc:
        coverage["status"] = "unavailable"
        warnings.append("跨公司 SEC 申报索引暂未取得，保留已有观察。 " + str(exc)[:110])

    def priority(f):
        return (
            f["accession"] in seen,
            f["symbol"] not in tracked,
            -day(f["filed_at"]).toordinal(),
            # Fixed tie-break for a given batch; no return, notoriety or filing prose determines priority.
        )

    reviewed = set()
    for filing in sorted(leads, key=priority):
        cik = filing["cik"]
        if cik in reviewed:
            continue
        if len(reviewed) >= FILING_LIMIT:
            break
        reviewed.add(cik)
        code = str(cik).zfill(10)
        try:
            meta = client.read(SUBMISSIONS + code + ".json")
            facts = client.read(FACTS + code + ".json")
            _, audit = verify_filing(lookup[cik], filing, meta, facts, clock() if clock else now)
            findings.extend(audit.pop("measurements"))
            del meta, facts
        except (SourceError, KeyError, TypeError, ValueError, IndexError) as exc:
            audit = {
                "accession": filing["accession"],
                "symbol": filing["symbol"],
                "status": "source_unavailable",
                "gaps": [str(exc)[:115]],
            }
        coverage["inspected"].append(audit)
        if audit["status"] in ("verified", "missing_comparables"):
            seen.add(filing["accession"])
        filing["verification"] = audit["status"] if audit["status"] == "verified" else "filing_lead"
        filing["review_status"] = audit["status"]
        filing["gaps"] = (
            audit.get("gaps", [])
            if audit["status"] == "verified"
            else [audit["status"], *audit.get("gaps", [])]
        )
        for key in ("published_at", "available_at", "valid_until"):
            filing[key] = audit.get(key)
    coverage["checked_filings"] = len(reviewed)
    coverage["verified_filings"] = sum(x["status"] == "verified" for x in coverage["inspected"])
    coverage["request_count"] = client.requests - start_count
    coverage["reviewed_accessions"] = (
        [f["accession"] for f in leads if f["accession"] in seen][:LEAD_LIMIT]
        if leads
        else sorted(seen)[:LEAD_LIMIT]
    )
    if any(x["status"] == "source_unavailable" for x in coverage["inspected"]):
        coverage["status"] = "partial"
        warnings.append("部分新申报的受理记录或标准原始事实暂未取得，保留为待核验线索。")
    stamp = clock() if clock else now
    merged, events = merge_observations(prior.get("measurements", []), findings, coverage["inspected"], stamp)
    # A stale/outage index cannot sponsor a new issuer for a decision on its own.
    verified_now = {e["accession"] for e in findings}
    selected = _choose_symbols(events, verified_now, lookup, tracked)
    coverage.update(
        verified_events=len(events),
        current_batch_events=sum(e["accession"] in verified_now for e in events),
        measurement_count=len(merged),
        unverified_leads=sum(f["verification"] != "verified" for f in leads),
    )
    return {
        "events": events,
        "measurements": merged,
        "filing_leads": leads,
        "event_selected": selected,
        "event_coverage": coverage,
        "warnings": warnings,
    }


def market_context(assets, filings, observed_at):
    """Per-edition market and annual valuation coverage, separate from immutable disclosure observations."""
    result = {}
    for filing in filings:
        acc, symbol = filing["accession"], filing["symbol"]
        if acc in result and result[acc]["available_at"] is not None:
            continue
        asset = assets.get(symbol, {})
        bars = asset.get("bars", [])
        quote = bars[-1] if bars else None
        reference_day = day(quote[0]) if quote else None
        available = timestamp(filing.get("available_at"))
        cutoff = (
            dt.datetime.combine(reference_day, dt.time(9, 30), NY).astimezone(UTC) if reference_day else None
        )
        financials = asset.get("years", [])
        last = financials[-1] if financials else {}
        result[acc] = {
            "symbol": symbol,
            "observed_at": observed_at,
            "available_at": filing.get("available_at"),
            "status": "outside_market_batch"
            if not asset
            else "stale"
            if asset.get("stale")
            else "complete_close"
            if quote
            else "missing_close",
            "reference_price": quote[1] if quote else None,
            "reference_day": str(reference_day) if reference_day else None,
            "price_url": asset.get("price_url"),
            "price_checked_at": asset.get("prices_checked_at"),
            "available_by_reference_open": available <= cutoff if available and cutoff else None,
            "open_available": any(v[0] == str(reference_day) for v in asset.get("opens", []))
            if reference_day
            else None,
            "annual_period_end": last.get("end"),
            "annual_accession": last.get("accession"),
            "annual_missing_inputs": last.get("missing"),
            "annual_status": asset.get("financial_status"),
        }
    return result


# The SEC 8-K cover's reportDate is the date of the event, not the earnings period.
# This exact issuer/accession/primary document was matched to the issuer's dated release.
RESULT_PERIOD_SOURCES = {
    (1045810, "0001045810-26-000088", "nvda-20261117.htm"): (
        "2026-10-25",
        "https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Third-Quarter-Fiscal-2027/",
    ),
}


def results_notice_index(company, meta, observed_at):
    """Parse controlled SEC submissions metadata without fetching or interpreting filing prose."""
    symbol, cik = company[:2]
    observed = timestamp(observed_at)
    out = {
        "status": "unavailable",
        "observed_at": observed_at,
        "notices": [],
        "gaps": [],
        "index_start": None,
        "has_archived_filings": bool(meta.get("filings", {}).get("files")),
    }
    registered = {
        t for t, e in zip(meta.get("tickers", []), meta.get("exchanges", [])) if str(e).upper() in EXCHANGES
    }
    if not observed or str(meta.get("cik", "")).zfill(10) != str(cik).zfill(10) or symbol not in registered:
        return out
    source = meta.get("filings", {}).get("recent", {})
    forms = source.get("form")
    required = (
        "items",
        "accessionNumber",
        "filingDate",
        "reportDate",
        "primaryDocument",
        "acceptanceDateTime",
    )
    if (
        not isinstance(forms, list)
        or not forms
        or any(not isinstance(source.get(k), list) or len(source[k]) != len(forms) for k in required)
    ):
        return out
    file_days = [day(x) for x in source["filingDate"]]
    known = [x for x in file_days if x and x <= observed.astimezone(NY).date()]
    out["index_start"] = str(min(known)) if known else None
    collected = {}
    conflicts = set()
    for i, form in enumerate(forms):
        if form not in ("8-K", "8-K/A"):
            continue
        filed = file_days[i]
        accepted = timestamp(source["acceptanceDateTime"][i])
        accession = source["accessionNumber"][i]
        if not filed:
            out["gaps"].append(None)
            continue
        cutoff = accepted or dt.datetime.combine(filed + dt.timedelta(days=1), dt.time(), NY).astimezone(UTC)
        if cutoff > observed:
            continue
        text = source["items"][i]
        if not isinstance(text, str) or not re.fullmatch(
            r"\s*[0-9]{1,2}\.[0-9]{2}(?:[\s,;]+[0-9]{1,2}\.[0-9]{2})*\s*", text
        ):
            out["gaps"].append(utc(cutoff))
            continue
        items = re.split(r"[\s,;]+", text.strip())
        if "2.02" not in items:
            continue
        primary = source["primaryDocument"][i]
        url = _document_url(cik, accession, primary)
        event = day(source["reportDate"][i])
        if (
            not url
            or not event
            or event > filed
            or (accepted and abs((filed - accepted.astimezone(NY).date()).days) > 7)
        ):
            out["gaps"].append(utc(cutoff))
            continue
        proof = RESULT_PERIOD_SOURCES.get((cik, accession, primary))
        if proof and day(proof[0]) > event:
            proof = None
        notice = {
            "symbol": symbol,
            "cik": cik,
            "form": form,
            "item": "2.02",
            "accession": accession,
            "filed_at": str(filed),
            "event_date": str(event),
            "published_at": utc(accepted) if accepted else None,
            "available_at": utc(cutoff),
            "observed_at": utc(observed),
            "source_url": url,
            "submissions_url": SUBMISSIONS + str(cik).zfill(10) + ".json",
            "period_end": proof[0] if proof else None,
            "period_source_url": proof[1] if proof else None,
            "period_basis": "发行人原始业绩公告确认期末" if proof else "8-K 事项日期不代表财务期末",
            "availability_basis": "SEC 受理时刻" if accepted else "受理时刻缺失；保守取备案日后纽约零时",
            "verification": "issuer_results_notice",
            "supplies_normalized_numbers": False,
        }
        if accession in collected and collected[accession] != notice:
            conflicts.add(accession)
            out["gaps"].extend([collected[accession]["available_at"], notice["available_at"]])
            continue
        collected[accession] = notice
    out["notices"] = sorted(
        (n for a, n in collected.items() if a not in conflicts),
        key=lambda n: (n["available_at"], n["accession"]),
    )
    out["status"] = "partial" if out["gaps"] else "checked"
    return out


def issuer_results_notices(company, meta, observed_at):
    return results_notice_index(company, meta, observed_at)["notices"]


def pending_results_notice(notices, normalized, observed_at):
    """Compare exact acceptance times and independently identified fiscal periods at a stated cutoff."""
    when = timestamp(observed_at)
    if when is None:
        return None
    base = normalized or {}
    prior = timestamp(base.get("available_at"))
    prior_end = day(base.get("period_end"))
    received = timestamp(base.get("observed_at"))
    if not prior or not prior_end or prior > when or (received and received > when):
        base = {}
        prior = None
        prior_end = None
    candidates = []
    for n in notices:
        released = timestamp(n.get("available_at"))
        observed = timestamp(n.get("observed_at"))
        if not released or not observed or not released <= observed <= when:
            continue
        if base.get("symbol") and n.get("symbol") != base["symbol"]:
            continue
        if base.get("cik") and str(n.get("cik")).zfill(10) != str(base["cik"]).zfill(10):
            continue
        period = day(n.get("period_end"))
        amended = n.get("form") == "8-K/A"
        if not prior:
            reason = "no_normalized_period"
        elif period and period > prior_end:
            reason = "newer_fiscal_period"
        elif released <= prior:
            continue
        elif (
            period
            and period == prior_end
            and not amended
            and released.astimezone(NY).date() == prior.astimezone(NY).date()
        ):
            # Exact fiscal-period provenance and a same-session original report reconcile the paired publication.
            continue
        elif period and period <= prior_end:
            reason = "subsequent_update_to_reported_period"
        else:
            reason = (
                "same_day_period_unconfirmed"
                if released.astimezone(NY).date() == prior.astimezone(NY).date()
                else "newer_results_period_unconfirmed"
            )
        candidates.append(
            dict(
                n,
                status="new_results_pending",
                comparison=reason,
                prior_accession=base.get("accession"),
                prior_period_end=base.get("period_end"),
                prior_available_at=base.get("available_at"),
            )
        )
    return max(candidates, key=lambda n: (n["available_at"], n["accession"]), default=None)


def results_notice_coverage(index, normalized):
    """Unknown 8-K items after the normalized disclosure leave the fresh coverage unconfirmed."""
    if index["status"] == "unavailable":
        return "unavailable"
    start = timestamp((normalized or {}).get("available_at"))
    if index["has_archived_filings"] and (
        not start or not index["index_start"] or day(index["index_start"]) >= start.astimezone(NY).date()
    ):
        return "partial"
    if any(not start or not timestamp(gap) or timestamp(gap) > start for gap in index["gaps"]):
        return "partial"
    return "checked"
