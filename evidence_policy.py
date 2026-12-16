"""Preregistered, point-in-time operating hypotheses. All source amounts are USD millions."""

import datetime as dt
import math
import re
from urllib.parse import urlsplit

import storage as st
from strategy_engine import date_utc, iso, valid

RULE = "reported-demand-margin-v1"
GATES = dict(revenue_growth=0.10, operating_margin_change=0.015, margin_event=0.03)
INPUTS = {
    "revenue": {"RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "Revenues"},
    "operating_income": {"OperatingIncomeLoss"},
}


def original(url, accession, cik):
    if (
        not isinstance(url, str)
        or not isinstance(accession, str)
        or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
    ):
        return False
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == "www.sec.gov"
        and not parts.query
        and not parts.fragment
        and re.fullmatch(
            r"/Archives/edgar/data/"
            + re.escape(str(cik).lstrip("0"))
            + "/"
            + accession.replace("-", "")
            + r"/[a-zA-Z0-9_.-]+\.html?",
            parts.path,
        )
        is not None
    )


def metrics(inputs):
    pairs = {}
    for key, allowed in INPUTS.items():
        point = inputs.get(key) or {}
        if point.get("unit") != "USD million" or point.get("tag", "") not in {
            "us-gaap:" + x for x in allowed
        }:
            return None
        a, b = point.get("previous"), point.get("current")
        if not valid(a) or not valid(b) or (key == "revenue" and min(a, b) <= 0):
            return None
        pairs[key] = (a, b)
    revenue, income = pairs["revenue"], pairs["operating_income"]
    m0, m1 = (x / y for x, y in zip(income, revenue))
    return dict(
        revenue_growth=revenue[1] / revenue[0] - 1,
        margin_change=m1 - m0,
        prior_margin=m0,
        margin=m1,
        revenue=revenue[1],
        prior_revenue=revenue[0],
    )


def periods(inputs):
    def dates(k):
        p = inputs[k]
        return tuple(
            dt.date.fromisoformat(p[x])
            for x in ("prior_period_start", "prior_period_end", "period_start", "period_end")
        )

    a, b, c, d = dates("revenue")
    if (a, b, c, d) != dates("operating_income") or not a <= b < c <= d:
        return None
    length = (d - c).days + 1
    if not 345 <= (d - b).days <= 385 or abs(length - ((b - a).days + 1)) > 15:
        return None
    return "annual" if 345 <= length <= 385 else "quarter" if 75 <= length <= 105 else None


def verified(row, asset, when):
    """Accept only comparable facts in a controlled SEC adapter's immutable edition."""
    if row.get("verification") != "verified" or row.get("symbol") != asset.get("symbol"):
        return None
    disclosure, received = date_utc(row.get("available_at")), date_utc(row.get("observed_at"))
    if not disclosure or not received or not disclosure <= received <= when:
        return None
    if not original(row.get("source_url"), row.get("accession"), asset.get("cik")):
        return None
    inputs = row.get("inputs") or {}
    m = metrics(inputs)
    if not m:
        return None
    try:
        frequency = periods(inputs)
        end = dt.date.fromisoformat(row["period_end"])
        if (
            not frequency
            or inputs["revenue"]["period_end"] != row["period_end"]
            or inputs["revenue"]["prior_period_end"] != row["prior_period_end"]
            or end >= disclosure.date()
        ):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    metric = row.get("metric")
    expected = {
        "operating_margin": (m["prior_margin"], m["margin"]),
        "revenue": (m["prior_revenue"], m["revenue"]),
    }
    if metric in expected and any(
        not valid(v) or not math.isclose(v, w, rel_tol=1e-7, abs_tol=1e-8)
        for v, w in zip((row.get("previous"), row.get("current")), expected[metric])
    ):
        return None
    expiry = disclosure + dt.timedelta(days=125 if frequency == "quarter" else 180)
    if row.get("valid_until"):
        stamp = row["valid_until"]
        published_expiry = date_utc(stamp) or date_utc(str(stamp) + "T23:59:59Z")
        if not published_expiry:
            return None
        expiry = min(expiry, published_expiry)
    return dict(
        symbol=row["symbol"],
        accession=row["accession"],
        source_url=row["source_url"],
        inputs=inputs,
        period_end=str(end),
        available_at=iso(disclosure),
        observed_at=iso(received),
        valid_until=iso(expiry),
        frequency=frequency,
        actual=m,
        event_id=row.get("id"),
        supporting_sources=row.get("supporting_sources", []),
    )


def annual_measurements(asset, received):
    rows = sorted(asset.get("years", []), key=lambda r: r["end"])
    for prev, cur in zip(rows, rows[1:]):
        if cur.get("year", 0) != prev.get("year", -2) + 1 or not original(
            prev.get("url"), prev.get("accession"), asset.get("cik")
        ):
            continue
        inputs = {}
        for key, alias in (("revenue", "revenue"), ("operating_income", "ebit")):
            # Separate original annual disclosures, with comparable GAAP concepts.
            ct = (cur.get("definitions") or {}).get(alias)
            pt = (prev.get("definitions") or {}).get(alias)
            if ct != pt:
                break
            inputs[key] = dict(
                tag=ct or "",
                unit="USD million",
                current=cur.get(alias),
                previous=prev.get(alias),
                period_start=cur.get("start"),
                period_end=cur["end"],
                prior_period_start=prev.get("start"),
                prior_period_end=prev["end"],
            )
        if len(inputs) == 2:
            yield dict(
                id=cur["accession"] + "-annual-comparison",
                symbol=asset.get("symbol"),
                metric="revenue",
                previous=prev.get("revenue"),
                current=cur.get("revenue"),
                inputs=inputs,
                verification="verified",
                source_url=cur["url"],
                accession=cur["accession"],
                available_at=cur["available_at"],
                observed_at=received,
                period_end=cur["end"],
                prior_period_end=prev["end"],
                supporting_sources=[
                    dict(accession=prev["accession"], url=prev["url"], available_at=prev["available_at"])
                ],
            )


def observations(bundle, symbol, when):
    a = bundle["assets"][symbol]
    rows = [
        x for group in ("events", "measurements") for x in bundle.get(group, []) if x.get("symbol") == symbol
    ]
    rows.extend(annual_measurements(a, a.get("financials_checked_at") or bundle.get("collected_at")))
    out = {}
    for row in rows:
        conflicted = row.get("verification") == "conflict"
        v = verified({**row, "verification": "verified"} if conflicted else row, a, when)
        if v is None or any(
            not date_utc(x.get("available_at")) or date_utc(x["available_at"]) > when
            for x in v["supporting_sources"]
        ):
            continue
        if conflicted:
            at = date_utc(row.get("conflict_observed_at"))
            v["conflict"] = bool(at and at <= when)
        key = (
            v["period_end"],
            v["frequency"],
            v["accession"],
            tuple(v["actual"].values()),
            bool(v.get("conflict")),
        )
        out.setdefault(key, v)
    return sorted(
        out.values(), key=lambda v: (v["period_end"], v["available_at"], v["accession"]), reverse=True
    )


def thesis(rows, when):
    base = dict(
        rule=RULE,
        state="insufficient",
        growth_shift=0.0,
        margin_shift=0.0,
        proof=None,
        hypothesis=None,
        invalidation=None,
        observable=None,
        deadline=None,
        target=None,
        severity=None,
    )
    if not rows:
        return dict(base, reason="缺少可复算的同口径收入与经营利润。")
    proof = rows[0]
    base["proof"] = proof
    overlaps = [
        r for r in rows if r["period_end"] == proof["period_end"] and r["frequency"] == proof["frequency"]
    ]
    if any(r.get("conflict") for r in overlaps) or any(
        any(
            not math.isclose(r["actual"][k], proof["actual"][k], rel_tol=1e-7, abs_tol=1e-8)
            for k in ("revenue_growth", "margin_change")
        )
        for r in overlaps
    ):
        return dict(base, state="conflict", reason="同一期间的原始证据指向不同数值，需复核申报。")
    if date_utc(proof["valid_until"]) < when:
        return dict(base, state="expired", reason="上次证据已超过采用期限，等待更新披露。")
    m = proof["actual"]
    rev, margin = m["revenue_growth"], m["margin_change"]
    direction = 1 if rev >= 0 else -1
    if direction * margin < GATES["operating_margin_change"] or (
        abs(rev) < GATES["revenue_growth"] and abs(margin) < GATES["margin_event"]
    ):
        return dict(base, state="neutral", reason="收入变化与利润率未共同越过登记阈值。")
    frequency = proof["frequency"]
    due = dt.date.fromisoformat(proof["period_end"]) + dt.timedelta(
        days=185 if frequency == "quarter" else 465
    )
    growth = direction * min(0.03, abs(rev) * 0.12)
    margin_shift = direction * min(0.015, abs(margin) * 0.25)
    return dict(
        base,
        state="applied",
        direction=direction,
        growth_shift=growth,
        margin_shift=margin_shift,
        reason="同口径收入与经营利润率同向变化，触发有限的经营延续假设。",
        hypothesis=("需求扩张且经营杠杆改善" if direction > 0 else "需求走弱且利润承压")
        + "，将在下一可比报告期继续体现。",
        observable="下一同频报告期相对上年同期的营收增速与经营利润率变化",
        target=dict(
            revenue_growth=round(rev * 0.5, 8), margin_change=round(margin * 0.5, 8), direction=direction
        ),
        deadline=due.isoformat(),
        invalidation="下一同频报告期两项指标中任一未达到本次同向幅度的一半。",
        severity="invalidation" if rev <= -0.10 and margin <= -0.03 else "regular",
    )


def initialize(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS operating_attempts(symbol TEXT PRIMARY KEY, attempted_at TEXT NOT NULL)"""
    )
    db.execute("""CREATE TABLE IF NOT EXISTS operating_hypotheses(
      id TEXT PRIMARY KEY, symbol TEXT NOT NULL, created TEXT NOT NULL, decision_id TEXT NOT NULL
      REFERENCES strategy_decisions(id), payload TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS operating_checks(
      hypothesis_id TEXT PRIMARY KEY REFERENCES operating_hypotheses(id), observed_at TEXT NOT NULL, payload TEXT NOT NULL)""")
    for table in ("operating_hypotheses", "operating_checks"):
        for op in ("UPDATE", "DELETE"):
            db.execute(
                f"CREATE TRIGGER IF NOT EXISTS freeze_{table}_{op} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'immutable operating record'); END"
            )


def freeze(db, ident, candidates, when):
    for c in candidates:
        h = c.get("chain") or {}
        if h.get("state") in ("applied", "quarantined"):
            key = st.stamp_id(
                [RULE, c["symbol"], h["proof"]["accession"], h["proof"]["frequency"], h["target"]]
            )
            db.execute(
                "INSERT OR IGNORE INTO operating_hypotheses VALUES(?,?,?,?,?)",
                (key, c["symbol"], iso(when), ident, st.dump(h)),
            )


def check(db, bundle, when):
    for rec in db.execute(
        """SELECT h.* FROM operating_hypotheses h LEFT JOIN operating_checks c ON c.hypothesis_id=h.id
            WHERE c.hypothesis_id IS NULL AND h.created < ?""",
        (iso(when),),
    ).fetchall():
        if rec["symbol"] not in bundle["assets"]:
            continue
        h = st.load(rec["payload"])
        origin = h["proof"]
        recent = bundle["assets"][rec["symbol"]].get("recent_results_notice") or {}
        accepted = date_utc(recent.get("available_at"))
        received = date_utc(recent.get("observed_at"))
        if (
            recent.get("item") == "2.02"
            and recent.get("status") == "new_results_pending"
            and recent.get("symbol") == rec["symbol"]
            and accepted
            and received
            and received <= when
            and original(
                recent.get("source_url"), recent.get("accession"), bundle["assets"][rec["symbol"]].get("cik")
            )
            and accepted <= date_utc(rec["created"])
            and (
                date_utc(origin["available_at"]) < accepted
                or (
                    recent.get("comparison") == "newer_fiscal_period"
                    and (recent.get("period_end") or "") > origin["period_end"]
                )
            )
        ):
            db.execute(
                "INSERT INTO operating_checks VALUES(?,?,?)",
                (
                    rec["id"],
                    iso(when),
                    st.dump(
                        dict(
                            result="unscorable",
                            reason="首发前已有后续业绩公告，不能作为前瞻经营验证。",
                            proof=recent,
                            target=h["target"],
                            within_deadline=None,
                        )
                    ),
                ),
            )
            continue
        values = observations(bundle, rec["symbol"], when)
        for v in reversed(values):
            if v["available_at"] <= rec["created"] or v["frequency"] != origin["frequency"]:
                continue
            gap = (dt.date.fromisoformat(v["period_end"]) - dt.date.fromisoformat(origin["period_end"])).days
            if not ((75 <= gap <= 105) if v["frequency"] == "quarter" else (345 <= gap <= 385)):
                continue
            same = [
                row
                for row in values
                if row["frequency"] == v["frequency"] and row["period_end"] == v["period_end"]
            ]
            if thesis(same, when)["state"] == "conflict":
                break
            target = h["target"]
            ok = all(
                target["direction"] * (v["actual"][k] - target[k]) >= 0
                for k in ("revenue_growth", "margin_change")
            )
            result = dict(
                result="confirmed" if ok else "contradicted",
                proof=v,
                target=target,
                within_deadline=v["available_at"][:10] <= h["deadline"],
            )
            db.execute("INSERT INTO operating_checks VALUES(?,?,?)", (rec["id"], iso(when), st.dump(result)))
            break


def stats(db, when):
    outcomes = [
        st.load(r[0])["result"]
        for r in db.execute("SELECT payload FROM operating_checks WHERE observed_at<=?", (iso(when),))
    ]
    pending = [
        st.load(r[0])["deadline"]
        for r in db.execute(
            """SELECT h.payload FROM operating_hypotheses h
            WHERE h.created<=? AND NOT EXISTS (SELECT 1 FROM operating_checks c WHERE c.hypothesis_id=h.id AND c.observed_at<=?)""",
            (iso(when), iso(when)),
        )
    ]
    return dict(
        confirmed=outcomes.count("confirmed"),
        unscorable=outcomes.count("unscorable"),
        contradicted=outcomes.count("contradicted"),
        pending=len(pending),
        overdue=sum(day < iso(when)[:10] for day in pending),
    )


def operating_control(db, when):
    records = db.execute(
        """SELECT h.symbol,h.payload,c.payload,c.observed_at FROM operating_checks c
        JOIN operating_hypotheses h ON h.id=c.hypothesis_id WHERE c.observed_at<=? ORDER BY c.observed_at,c.hypothesis_id""",
        (iso(when),),
    )
    periods = {}
    for symbol, hyp, result, known in records:
        h, r = st.load(hyp), st.load(result)
        if r["result"] not in ("confirmed", "contradicted"):
            continue
        key = "|".join((symbol, h["rule"], h["proof"]["frequency"], str(h["direction"])))
        end = r["proof"]["period_end"]
        facts = periods.setdefault(key, {})
        if end not in facts or r["result"] == "contradicted":
            facts[end] = (r["result"], known, r["proof"]["source_url"])
    states = {}
    for key, facts in periods.items():
        misses = [d for d, obs in facts.items() if obs[0] == "contradicted"]
        if misses:
            last = max(misses)
            subsequent = sum(d > last and obs[0] == "confirmed" for d, obs in facts.items())
            if subsequent < 2:
                states[key] = dict(
                    failed_period=last,
                    observed_at=facts[last][1],
                    source_url=facts[last][2],
                    later_confirmations=subsequent,
                )
    return states


def governed(h, controls):
    if h["state"] != "applied":
        return h
    p = h["proof"]
    key = "|".join((p["symbol"], h["rule"], p["frequency"], str(h["direction"])))
    if key not in controls:
        return h
    return dict(
        h,
        state="quarantined",
        growth_shift=0.0,
        margin_shift=0.0,
        prior_failure=controls[key],
        reason="该经营假设曾被后续原始披露推翻，暂停影响仓位；继续记录两期独立同向检验。",
    )


def decision_chain(bundle, symbol, when, controls):
    """Stop an older fundamental thesis when a later earnings release awaits reconciliation."""
    asset = bundle["assets"][symbol]
    h = governed(thesis(observations(bundle, symbol, when), when), controls)
    checked = date_utc(asset.get("results_notices_checked_at"))
    if checked is None or checked > when or when - checked > dt.timedelta(days=5):
        return dict(
            h,
            state="notice_coverage_missing",
            growth_shift=0.0,
            margin_shift=0.0,
            hypothesis=None,
            target=None,
            reason="近期业绩公告的索引覆盖待核验，暂停形成可交易预测。",
        )
    h = dict(h, coverage_valid_until=iso(checked + dt.timedelta(days=5)))
    notice = asset.get("recent_results_notice") or {}
    accepted = date_utc(notice.get("available_at"))
    seen = date_utc(notice.get("observed_at"))
    original_known = date_utc((h.get("proof") or {}).get("available_at"))
    if (
        notice.get("item") == "2.02"
        and notice.get("symbol") == symbol
        and notice.get("status") == "new_results_pending"
        and original(notice.get("source_url"), notice.get("accession"), asset.get("cik"))
        and accepted
        and seen
        and accepted <= seen <= when
        and (
            not original_known
            or accepted >= original_known
            or (
                notice.get("comparison") == "newer_fiscal_period"
                and (notice.get("period_end") or "") > (h.get("proof") or {}).get("period_end", "")
            )
        )
    ):
        return dict(
            h,
            state="awaiting_filing",
            growth_shift=0.0,
            margin_shift=0.0,
            hypothesis=None,
            target=None,
            notice=notice,
            reason="公司已发布后续业绩，新期数据尚未完成同口径核验，暂停使用旧经营假设。",
        )
    return h


def due_symbols(db, when, limit=3):
    pending = db.execute(
        """SELECT h.symbol,h.payload,a.attempted_at FROM operating_hypotheses h LEFT JOIN operating_attempts a
           ON a.symbol=h.symbol WHERE h.created<=? AND NOT EXISTS
           (SELECT 1 FROM operating_checks c WHERE c.hypothesis_id=h.id) ORDER BY a.attempted_at,h.created,h.symbol""",
        (iso(when),),
    )
    selected = []
    for s, payload, attempt in pending:
        h = st.load(payload)
        proof = h["proof"]
        opens = dt.date.fromisoformat(proof["period_end"]) + dt.timedelta(
            days=95 if proof["frequency"] == "quarter" else 378
        )
        if (
            opens <= when.date()
            and (not attempt or when - date_utc(attempt) >= dt.timedelta(days=7))
            and s not in selected
        ):
            selected.append(s)
        if len(selected) >= limit:
            break
    return selected


def mark_attempts(db, symbols, when):
    db.executemany(
        """INSERT INTO operating_attempts VALUES(?,?) ON CONFLICT(symbol) DO UPDATE SET attempted_at=excluded.attempted_at""",
        ((s, iso(when)) for s in symbols),
    )
