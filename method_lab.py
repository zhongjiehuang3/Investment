"""A prospective research-only method contest. No order, portfolio or production-model writes."""

import datetime as dt
import hashlib
import json
import math
from decimal import Decimal
from statistics import mean, median

from market import NY
from storage import stamp_id
from strategy_engine import date_utc, session_at, valid
from strategy_learning import SYMBOL, _atomic, _closed_through, _rows, _time

VERSION = "shadow-methods-1"
COST = 0.0013
HORIZON, TRAIN, VALIDATE, GRACE = 63, 8, 8, 10
MIN_COVERAGE, MIN_IMPROVEMENT = 0.75, 0.0025
MAX_BIAS_BP = 500
SPY_PRIOR = 1.06**0.25 - 1
BASE = "evidence"
BASES = {
    BASE: ("经营证据估值", "已通过披露时点检查的经营修订估值分数"),
    "plain": ("财务估值", "未加入经营修订的现金流估值分数"),
    "trend": (
        "相对价格趋势",
        "过去第 126 至第 21 个交易日的相对涨幅，分别按 63/105 复利换算后相减，截断在正负 30%",
    ),
    "parity": ("与 SPY 持平", "发行人毛价格回报等于 SPY，预测毛超额为零"),
}
# Registered comparators. The additional offset family fits at most one coefficient per training window.
GRAMMAR = [
    ("shrink", BASE, 0.50),
    ("shrink", BASE, 0.75),
    ("shrink", "plain", 0.50),
    ("blend", BASE, "trend", 0.25),
    ("blend", BASE, "trend", 0.50),
    ("blend", BASE, "trend", 0.75),
    ("blend", "plain", "trend", 0.50),
    ("blend", BASE, "plain", 0.50),
]


def _dump(x):
    return json.dumps(
        x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _method(expr):
    return "rule-" + hashlib.sha256(_dump([VERSION, expr]).encode()).hexdigest()[:12]


EXPRESSIONS = {_method(e): e for e in GRAMMAR}


def _expression(key):
    if key in EXPRESSIONS:
        return EXPRESSIONS[key]
    prefix, separator, raw = key.partition("/")
    digits = raw.removeprefix("-")
    if (
        prefix == "bias"
        and separator
        and len(raw) <= 4
        and digits.isascii()
        and digits.isdigit()
    ):
        bp = int(raw)
        if 0 < abs(bp) <= MAX_BIAS_BP and raw == str(bp):
            return ("offset", BASE, bp)
    raise KeyError(key)


def _describe(key):
    if key in BASES:
        return BASES[key]
    expr = _expression(key)
    if expr[0] == "offset":
        bp = expr[2]
        return (
            f"经营估值偏差修正 {bp:+d} bp",
            f"原经营证据估值分数加 {bp / 100:+.2f} 个百分点。修正量按提议当时已到期的预测误差冻结。",
        )
    if expr[0] == "shrink":
        _, a, w = expr
        return f"{BASES[a][0]} × {w:g}", f"把{BASES[a][0]}的毛超额分数乘以 {w:g}。"
    _, a, b, w = expr
    return (
        f"{BASES[a][0]}与{BASES[b][0]}",
        f"{BASES[a][0]}权重 {w:.0%}，{BASES[b][0]}权重 {1 - w:.0%}。",
    )


def _score(key, features):
    if key in BASES:
        return features.get(key)
    expr = _expression(key)
    if expr[0] == "offset":
        value = features.get(BASE)
        return value + expr[2] / 10000 if valid(value) else None
    if expr[0] == "shrink":
        _, a, w = expr
        return features[a] * w if valid(features.get(a)) else None
    _, a, b, w = expr
    return (
        features[a] * w + features[b] * (1 - w)
        if all(valid(features.get(k)) for k in (a, b))
        else None
    )


def initialize(db):
    schema = (
        """CREATE TABLE IF NOT EXISTS method_decisions(id TEXT PRIMARY KEY,issued TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS method_cohorts(id INTEGER PRIMARY KEY,decision_id TEXT NOT NULL UNIQUE,
           issued TEXT NOT NULL,closed TEXT,status TEXT NOT NULL DEFAULT 'open',end_day TEXT)""",
        """CREATE TABLE IF NOT EXISTS method_cases(id TEXT PRIMARY KEY,symbol TEXT NOT NULL,ref TEXT,ref_key TEXT NOT NULL,
           issued TEXT NOT NULL,decision_id TEXT NOT NULL,cohort INTEGER,eligible INTEGER NOT NULL,
           features TEXT NOT NULL,source TEXT NOT NULL,missing TEXT NOT NULL,operating TEXT,champion TEXT,contest TEXT,
           UNIQUE(symbol,ref_key))""",
        """CREATE TABLE IF NOT EXISTS method_views(case_id TEXT NOT NULL,method TEXT NOT NULL,gross REAL,reason TEXT,
           PRIMARY KEY(case_id,method),FOREIGN KEY(case_id) REFERENCES method_cases(id))""",
        """CREATE TABLE IF NOT EXISTS method_prices(symbol TEXT NOT NULL,day TEXT NOT NULL,known TEXT NOT NULL,
           opening REAL,closing REAL NOT NULL,split REAL NOT NULL,PRIMARY KEY(symbol,day,known)) WITHOUT ROWID""",
        """CREATE TABLE IF NOT EXISTS method_windows(case_id TEXT PRIMARY KEY,entry TEXT NOT NULL,exit TEXT)""",
        """CREATE TABLE IF NOT EXISTS method_actual(case_id TEXT PRIMARY KEY,entry TEXT NOT NULL,exit TEXT NOT NULL,
           known TEXT NOT NULL,stock_open REAL NOT NULL,stock_close REAL NOT NULL,spy_open REAL NOT NULL,spy_close REAL NOT NULL,
           stock_return REAL NOT NULL,spy_return REAL NOT NULL,excess REAL NOT NULL,net REAL NOT NULL,label INTEGER NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS method_trials(id TEXT PRIMARY KEY,method TEXT NOT NULL UNIQUE,reference TEXT NOT NULL,
           created TEXT NOT NULL,fit TEXT NOT NULL,grammar TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS method_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,trial TEXT NOT NULL,
           kind TEXT NOT NULL,reason TEXT NOT NULL,detail TEXT NOT NULL,UNIQUE(trial,kind))""",
        "CREATE TABLE IF NOT EXISTS method_attempts(symbol TEXT NOT NULL,at TEXT NOT NULL,PRIMARY KEY(symbol,at))",
        "CREATE INDEX IF NOT EXISTS method_cohort_members ON method_cases(cohort)",
    )
    with _atomic(db):
        for sql in schema:
            db.execute(sql)
        for table in (
            "method_cases",
            "method_views",
            "method_actual",
            "method_trials",
            "method_events",
            "method_prices",
        ):
            for action in ("UPDATE", "DELETE"):
                db.execute(
                    f"CREATE TRIGGER IF NOT EXISTS {table}_freeze_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable shadow record'); END"
                )


def _positive(x):
    return valid(x) and x > 0


def _rows_known(asset, day):
    return {
        v[0]: v[2]
        for v in asset.get("bars", [])
        if len(v) >= 5 and v[0] <= day and _positive(v[2])
    }


def _features(candidate, asset, bench, bundle, when):
    raw = candidate.get("as_of") or (candidate.get("dates") or {}).get("quote_date")
    try:
        day = dt.date.fromisoformat(raw).isoformat()
    except (ValueError, TypeError):
        day = None
    f = {k: None for k in BASES}
    why = {}
    dates = candidate.get("dates") or {}
    source = {
        "reference": day,
        "collected_at": bundle.get("collected_at"),
        "filing": candidate.get("source_url"),
        "price": asset.get("price_url"),
        "benchmark_price": bench.get("price_url"),
        "dates": dates,
        "policy": candidate.get("policy_version"),
        "candidate_status": candidate.get("status"),
        "benchmark_prior": SPY_PRIOR,
    }
    collected = date_utc(bundle.get("collected_at"))
    if (
        not day
        or not collected
        or collected > when
        or session_at(day, 16, 20) > collected
    ):
        return None, f, source, {k: "参考收盘或采集可用时间未核验" for k in BASES}
    if (
        (when.astimezone(NY).date() - dt.date.fromisoformat(day)).days > 5
        or asset.get("stale")
        or bench.get("stale")
        or asset.get("price_stale")
        or bench.get("price_stale")
    ):
        return day, f, source, {k: "行情已过期" for k in BASES}
    prices, spy = _rows_known(asset, day), _rows_known(bench, day)
    if day not in prices or day not in spy:
        return day, f, source, {k: "缺少发行人和 SPY 的同日价格" for k in BASES}
    f["parity"] = 0.0
    source["reference_prices"] = {"stock": prices[day], "SPY": spy[day]}
    state = (candidate.get("chain") or {}).get("state")
    temporal = all(
        date_utc(v) is not None and date_utc(v) <= when
        for k, v in dates.items()
        if k in ("published_at", "valuation_at", "research_at") and v is not None
    )
    gated = state in (
        "conflict",
        "insufficient",
        "expired",
        "quarantined",
        "awaiting_filing",
        "notice_coverage_missing",
    )
    for k, field in ((BASE, "forecast63"), ("plain", "baseline_score63")):
        if temporal and not gated and valid(candidate.get(field)):
            f[k] = candidate[field]
        else:
            why[k] = (
                f"披露或证据状态 {state} 限制发布"
                if gated
                else "缺少当时可用的估值输入"
            )
    sessions = sorted(spy)
    if len(sessions) >= 127:
        start, finish = sessions[-127], sessions[-22]
        if start in prices and finish in prices:
            trend = (prices[finish] / prices[start]) ** (63 / 105) - (
                spy[finish] / spy[start]
            ) ** (63 / 105)
            if valid(trend):
                f["trend"] = max(-0.30, min(0.30, trend))
                source["trend"] = {
                    "start": start,
                    "end": finish,
                    "stock": [prices[start], prices[finish]],
                    "SPY": [spy[start], spy[finish]],
                }
    if f["trend"] is None:
        why["trend"] = "缺少第 126 与第 21 个历史交易日的共同报价"
    return day, f, source, why


def _operating_key(c):
    h = c.get("chain") or {}
    p = h.get("proof") or {}
    if h.get("rule") and h.get("target") and p.get("accession") and p.get("frequency"):
        return stamp_id(
            [h["rule"], c["symbol"], p["accession"], p["frequency"], h["target"]]
        )
    return None


def _state(db, stamp):
    trials = {
        r["id"]: r
        for r in _rows(
            db,
            "SELECT * FROM method_trials WHERE created<=? ORDER BY created,id",
            (stamp,),
        )
    }
    events = list(
        _rows(db, "SELECT * FROM method_events WHERE at<=? ORDER BY at,id", (stamp,))
    )
    champion = challenger = None
    for e in events:
        trial = trials.get(e["trial"])
        if not trial:
            continue
        trial["status"] = e["kind"]
        if e["kind"] == "proposed":
            challenger = trial
        elif e["kind"] == "won":
            champion, challenger = trial, None
        elif e["kind"] == "rejected":
            challenger = None
        elif e["kind"] == "withdrawn" and champion and champion["id"] == trial["id"]:
            champion = None
    return trials, events, champion, challenger


def freeze(db, decision_id, candidates, bundle, when):
    stamp = _time(when)
    added = issued = missing = 0
    if decision_id is None or not str(decision_id).strip():
        raise ValueError("缺少决策编号")
    with _atomic(db):
        if not db.execute(
            "INSERT OR IGNORE INTO method_decisions VALUES(?,?)",
            (str(decision_id), stamp),
        ).rowcount:
            return {"cases": 0, "predictions": 0, "missing": 0}
        _, _, champ, chall = _state(db, stamp)
        keys = list(BASES)
        for trial in (champ, chall):
            if trial:
                control = (
                    json.loads(trial["fit"]).get("synthesis", {}).get("fixed_control")
                )
                for key in (trial["method"], control):
                    if key and key not in keys:
                        keys.append(key)
        prev = db.execute(
            "SELECT closed FROM method_cohorts ORDER BY id DESC LIMIT 1"
        ).fetchone()
        take = prev is None or prev[0] is not None and prev[0] <= stamp
        cohort = None
        for c in candidates:
            symbol = c.get("symbol")
            if (
                not isinstance(symbol, str)
                or not SYMBOL.fullmatch(symbol)
                or symbol == "SPY"
            ):
                continue
            a = bundle.get("assets", {}).get(symbol, {})
            day, feats, source, reasons = _features(
                c, a, bundle.get("benchmark", {}), bundle, when
            )
            ref = day or ("unavailable-" + when.astimezone(NY).date().isoformat())
            ident = stamp_id([VERSION, symbol, ref])
            if db.execute(
                "SELECT 1 FROM method_cases WHERE symbol=? AND ref_key=?", (symbol, ref)
            ).fetchone():
                continue
            allowed = feats["parity"] is not None
            if allowed and take and cohort is None:
                cohort = db.execute(
                    "INSERT INTO method_cohorts(decision_id,issued) VALUES(?,?)",
                    (str(decision_id), stamp),
                ).lastrowid
            db.execute(
                "INSERT INTO method_cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ident,
                    symbol,
                    day,
                    ref,
                    stamp,
                    str(decision_id),
                    cohort if allowed else None,
                    int(allowed),
                    _dump(feats),
                    _dump(source),
                    _dump(reasons),
                    _operating_key(c),
                    champ["method"] if champ else None,
                    chall["id"] if chall else None,
                ),
            )
            added += 1
            for k in keys:
                score = _score(k, feats)
                reason = (
                    reasons.get(k, "组合方法缺少一个或多个必需输入")
                    if score is None
                    else None
                )
                db.execute(
                    "INSERT INTO method_views VALUES(?,?,?,?)",
                    (ident, k, score, reason),
                )
                issued += int(score is not None)
                missing += int(score is None)
    return {"cases": added, "predictions": issued, "missing": missing}


def _prices(db, symbol, stamp, floor, end):
    rows = db.execute(
        """SELECT p.day,p.opening,p.closing,p.split FROM method_prices p JOIN
            (SELECT day,MAX(known) t FROM method_prices WHERE symbol=? AND known<=? AND day BETWEEN ? AND ? GROUP BY day) a
            ON(p.day,p.known)=(a.day,a.t) WHERE p.symbol=? ORDER BY p.day""",
        (symbol, stamp, floor, end, symbol),
    )
    return {d: (op, cl, split) for d, op, cl, split in rows}


def _collect(db, bundle, when):
    received = date_utc(bundle.get("collected_at"))
    if not received or received > when:
        return
    stamp, end = _time(when), min(_closed_through(when), _closed_through(received))
    first = db.execute(
        """SELECT MIN(c.issued) FROM method_cases c LEFT JOIN method_actual a ON c.id=a.case_id
                     WHERE c.eligible=1 AND a.case_id IS NULL AND c.issued<=?""",
        (stamp,),
    ).fetchone()[0]
    floor = (
        (date_utc(first) if first else when).astimezone(NY).date()
        - dt.timedelta(days=7)
    ).isoformat()
    for symbol, a in {
        **bundle.get("assets", {}),
        "SPY": bundle.get("benchmark", {}),
    }.items():
        if a.get("stale") or a.get("price_stale"):
            continue
        bars = a.get("bars", [])
        opens = {
            x[0]: x[1]
            for x in (a.get("opens") or [])
            if len(x) >= 2 and _positive(x[1])
        }
        prior = _prices(db, symbol, stamp, floor, end)
        change = []
        for v in bars:
            if (
                len(v) < 5
                or not floor <= v[0] <= end
                or not all(_positive(v[j]) for j in (1, 2, 4))
            ):
                continue
            day = v[0]
            # Convert to the share basis traded on the day using the SAME edition's raw and adjusted close.
            opening = opens[day] * (v[1] / v[2]) if day in opens else None
            levels = (opening, v[1], v[4])
            if levels != prior.get(day):
                change.append((symbol, day, stamp, *levels))
        db.executemany(
            "INSERT OR IGNORE INTO method_prices VALUES(?,?,?,?,?,?)", change
        )


def _after_open(days, stamp):
    origin = date_utc(stamp)
    return [
        d
        for d in days
        if d >= origin.astimezone(NY).date().isoformat()
        and session_at(d, 9, 30) > origin
    ]


def _pending(db, stamp):
    return list(
        _rows(
            db,
            """SELECT c.*,w.entry,w.exit FROM method_cases c
           LEFT JOIN method_windows w ON c.id=w.case_id LEFT JOIN method_actual a ON a.case_id=c.id
           WHERE c.eligible=1 AND a.case_id IS NULL AND c.issued<=? ORDER BY c.issued,c.symbol""",
            (stamp,),
        )
    )


def _basis(q, entry, end):
    op = q[entry][0]
    if not _positive(op):
        return None
    factor = math.prod(
        Decimal(str(v[2])) for d, v in q.items() if entry < d <= end and v[2] != 1
    )
    return Decimal(str(op)) / factor, Decimal(str(q[end][1]))


def _observe_prices(db, when):
    stamp, end = _time(when), _closed_through(when)
    pending = _pending(db, stamp)
    if not pending:
        return 0
    floor = min(
        date_utc(r["issued"]).astimezone(NY).date().isoformat() for r in pending
    )
    spy = _prices(db, "SPY", stamp, floor, end)
    assets = {}
    added = 0
    for c in pending:
        symbol = c["symbol"]
        if symbol not in assets:
            assets[symbol] = _prices(db, symbol, stamp, floor, end)
        stock = assets[symbol]
        market = _after_open(spy, c["issued"])
        if (
            not market
            or (
                dt.date.fromisoformat(market[0])
                - date_utc(c["issued"]).astimezone(NY).date()
            ).days
            > 7
        ):
            continue
        common = [d for d in market if d in stock]
        if not common:
            continue
        entry = c["entry"] or common[0]
        if not c["entry"]:
            db.execute(
                "INSERT INTO method_windows(case_id,entry) VALUES(?,?)",
                (c["id"], entry),
            )
        future = [d for d in common if d >= entry]
        if entry not in stock or len(future) < HORIZON:
            continue
        exit_day = c["exit"] or future[HORIZON - 1]
        if c["exit"] is None:
            db.execute(
                "UPDATE method_windows SET exit=? WHERE case_id=? AND exit IS NULL",
                (exit_day, c["id"]),
            )
        if exit_day not in stock or exit_day not in spy:
            continue
        stock_levels, spy_levels = (
            _basis(stock, entry, exit_day),
            _basis(spy, entry, exit_day),
        )
        if stock_levels is None or spy_levels is None:
            continue
        a, b = stock_levels
        x, y = spy_levels
        r, s = b / a - 1, y / x - 1
        gross = r - s
        # Cross multiplication gives a strict boundary, including an exact 13 basis point tie.
        beats = (b * x - y * a) * 10000 > 13 * a * x
        db.execute(
            "INSERT INTO method_actual VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                c["id"],
                entry,
                exit_day,
                stamp,
                *map(float, (a, b, x, y, r, s, gross, gross - Decimal("0.0013"))),
                int(beats),
            ),
        )
        added += 1
    return added


def _close(db, when):
    stamp = _time(when)
    closed = 0
    for g in _rows(
        db,
        "SELECT * FROM method_cohorts WHERE closed IS NULL AND issued<=? ORDER BY id",
        (stamp,),
    ):
        labels = list(
            db.execute(
                """SELECT a.exit FROM method_cases c LEFT JOIN method_actual a ON a.case_id=c.id AND a.known<=?
                                   WHERE c.cohort=?""",
                (stamp, g["id"]),
            )
        )
        if labels and all(r[0] for r in labels):
            end, status = max(r[0] for r in labels), "complete"
        else:
            days = [
                r[0]
                for r in db.execute(
                    """SELECT DISTINCT day FROM method_prices WHERE symbol='SPY' AND day>=? AND
                                               day<=? AND known<=? ORDER BY day""",
                    (g["issued"][:10], _closed_through(when), stamp),
                )
            ]
            market = _after_open(days, g["issued"])
            if len(market) < HORIZON + GRACE:
                continue
            end, status = market[HORIZON + GRACE - 1], "censored"
        db.execute(
            "UPDATE method_cohorts SET closed=?,end_day=?,status=? WHERE id=?",
            (stamp, end, status, g["id"]),
        )
        closed += 1
    return closed


def _members(db, g, stamp):
    # Late backfills may enrich the descriptive record. Each primary cohort locks its evaluation at closure.
    return list(
        _rows(
            db,
            """SELECT c.*,a.net,a.label,a.known FROM method_cases c LEFT JOIN method_actual a ON c.id=a.case_id
                    AND a.known<=? WHERE c.cohort=? ORDER BY c.symbol""",
            (min(stamp, g["closed"]), g["id"]),
        )
    )


def _pair(db, g, stamp, method, reference, *, training=False, require=None):
    rows = _members(db, g, stamp)
    comparable = []
    for c in rows:
        if c["net"] is None:
            continue
        if training:
            features = json.loads(c["features"])
            a, b = _score(method, features), _score(reference, features)
        else:
            found = dict(
                db.execute(
                    "SELECT method,gross FROM method_views WHERE case_id=? AND method IN (?,?,?)",
                    (c["id"], method, reference, require),
                )
            )
            a, b = found.get(method), found.get(reference)
            if require and not valid(found.get(require)):
                continue
        if valid(a) and valid(b):
            actual = c["net"]
            comparable.append(
                (
                    abs(a - COST - actual),
                    abs(b - COST - actual),
                    int((a > COST) == bool(c["label"])),
                    int((b > COST) == bool(c["label"])),
                    abs(-COST - actual),
                    int(c["label"] == 0),
                )
            )
    n = len(comparable)
    result = {
        "period": g["id"],
        "covered": n,
        "total": len(rows),
        "usable": g["status"] == "complete"
        and n >= 2
        and n >= MIN_COVERAGE * len(rows),
    }
    if n:
        a, b, ca, cb, parity, parity_hit = (mean(v) for v in zip(*comparable))
        result.update(
            mae=a,
            reference_mae=b,
            gain=b - a,
            accuracy=ca,
            reference_accuracy=cb,
            parity_mae=parity,
            parity_gain=parity - a,
            parity_accuracy=parity_hit,
        )
    return result


def _summary_periods(rows):
    ok = [r for r in rows if r["usable"]]
    return {
        "periods": len(rows),
        "usable_periods": len(ok),
        "period_ids": [r["period"] for r in rows],
        "count": sum(r["covered"] for r in rows),
        "total": sum(r["total"] for r in rows),
        "mae": mean(r["mae"] for r in ok) if ok else None,
        "reference_mae": mean(r["reference_mae"] for r in ok) if ok else None,
        "gain": mean(r["gain"] for r in ok) if ok else None,
        "wins": sum(r["gain"] > 1e-12 for r in ok),
        "parity_mae": mean(r["parity_mae"] for r in ok) if ok else None,
        "parity_gain": mean(r["parity_gain"] for r in ok) if ok else None,
        "parity_wins": sum(r["parity_gain"] > 1e-12 for r in ok),
        "direction_rate": mean(r["accuracy"] for r in ok) if ok else None,
        "reference_direction_rate": mean(r["reference_accuracy"] for r in ok)
        if ok
        else None,
        "parity_direction_rate": mean(r["parity_accuracy"] for r in ok) if ok else None,
    }


def _bias_proposal(db, groups, stamp):
    """Derive a bounded correction from frozen, matured errors. Each period gets one vote."""
    if len(groups) != TRAIN:
        return None
    history = []
    for group in groups:
        if (
            group["status"] != "complete"
            or not group["closed"]
            or group["closed"] > stamp
        ):
            return None
        members = _members(db, group, stamp)
        errors = []
        for case in members:
            prediction = json.loads(case["features"]).get(BASE)
            if valid(case["net"]) and valid(prediction):
                # Both sides use the same 13 bp standardized round-trip cost.
                errors.append(case["net"] - (prediction - COST))
        if len(errors) < 2 or len(errors) < MIN_COVERAGE * len(members):
            return None
        history.append(
            {
                "period": group["id"],
                "covered": len(errors),
                "median_error": median(errors),
            }
        )
    bias = median(row["median_error"] for row in history)
    consistent = sum(row["median_error"] * bias > 0 for row in history)
    if consistent < 6 or abs(bias) < MIN_IMPROVEMENT:
        return None
    bp = max(-MAX_BIAS_BP, min(MAX_BIAS_BP, round(10000 * bias)))
    return f"bias/{bp}", {
        "family": "signed_residual",
        "offset_bp": bp,
        "raw_median": bias,
        "same_direction_periods": consistent,
        "periods": history,
    }


def _round_groups(db, stamp, trial, role):
    column = "contest" if role == "challenger" else "champion"
    identifier = trial["id"] if role == "challenger" else trial["method"]
    return list(
        _rows(
            db,
            f"""SELECT g.* FROM method_cohorts g WHERE g.closed<=? AND EXISTS
                      (SELECT 1 FROM method_cases c WHERE c.cohort=g.id AND c.{column}=?) ORDER BY g.id""",
            (stamp, identifier),
        )
    )


def _event(db, stamp, trial, kind, reason, detail):
    db.execute(
        "INSERT INTO method_events(at,trial,kind,reason,detail) VALUES(?,?,?,?,?)",
        (stamp, trial, kind, reason, _dump(detail)),
    )


def _heldout(db, groups, stamp, trial):
    method, reference = trial["method"], trial["reference"]
    control = json.loads(trial["fit"]).get("synthesis", {}).get("fixed_control")
    metrics = _summary_periods(
        [_pair(db, g, stamp, method, reference, require=control) for g in groups]
    )
    if control and control != reference:
        metrics["fixed_control"] = _summary_periods(
            [_pair(db, g, stamp, method, control, require=reference) for g in groups]
        )
    return metrics


def _passed(metrics):
    return (
        metrics["usable_periods"] == VALIDATE
        and min(metrics["wins"], metrics["parity_wins"]) == VALIDATE
        and min(metrics["gain"], metrics["parity_gain"]) >= MIN_IMPROVEMENT
        and metrics["direction_rate"]
        >= max(metrics["reference_direction_rate"], metrics["parity_direction_rate"])
        - 0.02
    )


def _monitor(db, groups, stamp, champ):
    control = json.loads(champ["fit"]).get("synthesis", {}).get("fixed_control")
    comparisons = [(BASE, control)]
    if control and control != BASE:
        comparisons.append((control, BASE))
    failed = False
    summaries = []
    for reference, required in comparisons:
        rows = [
            _pair(db, g, stamp, champ["method"], reference, require=required)
            for g in groups
        ]
        score = _summary_periods(rows)
        failed |= (
            score["usable_periods"] < 3
            or sum(r["usable"] and r["gain"] < 0 for r in rows) >= 3
            and score["gain"] < -MIN_IMPROVEMENT
            or sum(r["usable"] and r["parity_gain"] < 0 for r in rows) >= 3
            and score["parity_gain"] < -MIN_IMPROVEMENT
        )
        summaries.append(score)
    if len(summaries) == 2:
        summaries[0]["fixed_control"] = summaries[1]
    return failed, summaries[0]


def _compete(db, when):
    stamp = _time(when)
    trials, events, champ, chall = _state(db, stamp)
    if champ:
        monitored = _round_groups(db, stamp, champ, "champion")[-4:]
        if len(monitored) == 4:
            drift, details = _monitor(db, monitored, stamp, champ)
            if drift:
                _event(
                    db,
                    stamp,
                    champ["id"],
                    "withdrawn",
                    "最近四个独立期间覆盖不足或持续落后于固定估值对照。",
                    details,
                )
                if chall:
                    _event(
                        db,
                        stamp,
                        chall["id"],
                        "rejected",
                        "原对手已撤回，本轮停止以免更换对照。",
                        {"reference": chall["reference"]},
                    )
                return True
    if chall:
        held = _round_groups(db, stamp, chall, "challenger")[:VALIDATE]
        if len(held) < VALIDATE:
            return False
        details = _heldout(db, held, stamp, chall)
        won = _passed(details) and (
            "fixed_control" not in details or _passed(details["fixed_control"])
        )
        if won:
            if champ:
                _event(
                    db,
                    stamp,
                    champ["id"],
                    "retired",
                    "新的挑战方法在八个未来独立期间通过预登记门槛。",
                    {"successor": chall["method"]},
                )
            _event(
                db,
                stamp,
                chall["id"],
                "won",
                "八期同样本误差逐期改善，方向判断也通过预登记门槛。",
                details,
            )
        else:
            _event(
                db,
                stamp,
                chall["id"],
                "rejected",
                "八个锁定的独立观察期未通过覆盖、方向或误差门槛。",
                details,
            )
        return True
    cohort = list(
        _rows(
            db,
            "SELECT * FROM method_cohorts WHERE closed<=? ORDER BY id DESC LIMIT ?",
            (stamp, TRAIN),
        )
    )[::-1]
    if len(cohort) < TRAIN or any(g["status"] != "complete" for g in cohort):
        return False
    reference = champ["method"] if champ else BASE
    used = {t["method"] for t in trials.values()}
    last = events[-1]["at"] if events else None
    if last and sum(g["closed"] > last for g in cohort) < 2:
        return False
    choices = []
    comparators = []
    generated = _bias_proposal(db, cohort, stamp)
    candidates = list(EXPRESSIONS)
    if generated:
        candidates.append(generated[0])
    for key in candidates:
        if key == reference:
            continue
        fit = _summary_periods(
            [_pair(db, g, stamp, key, reference, training=True) for g in cohort]
        )
        if key in EXPRESSIONS and fit["usable_periods"] == TRAIN and fit["gain"] > 0:
            comparators.append((key, fit["gain"]))
        if key in used:
            continue
        if (
            fit["usable_periods"] == TRAIN
            and min(fit["gain"], fit["parity_gain"]) >= MIN_IMPROVEMENT
        ):
            if generated and key == generated[0]:
                fit["synthesis"] = generated[1]
            choices.append((key, fit))
    if not choices:
        return False
    key, fit = min(
        choices, key=lambda v: (-round(v[1]["gain"], 10), v[0] not in EXPRESSIONS, v[0])
    )
    if "synthesis" in fit:
        fit["synthesis"]["fixed_control"] = (
            min(comparators, key=lambda v: (-round(v[1], 10), v[0]))[0]
            if comparators
            else BASE
        )
    ident = stamp_id([VERSION, key, reference, fit["period_ids"]])
    db.execute(
        "INSERT INTO method_trials VALUES(?,?,?,?,?,?)",
        (ident, key, reference, stamp, _dump(fit), _dump(_expression(key))),
    )
    _event(
        db,
        stamp,
        ident,
        "proposed",
        (
            "八期已到期的经营估值判断呈同向偏差。以各期误差中位数生成修正式，冻结后等待未来对照。"
            if "synthesis" in fit
            else "滚动八期内该表达式对参照方法的同样本平均绝对误差改善最大，进入未来影子对照。"
        ),
        fit,
    )
    return True


def observe(db, bundle, when):
    with _atomic(db):
        _collect(db, bundle, when)
        added = _observe_prices(db, when)
        closed = _close(db, when)
        changed = _compete(db, when)
    return {"new_outcomes": added, "closed_periods": closed, "changed": changed}


def _operating(db, case, when, available):
    key = case["operating"]
    if not key:
        return "unlinked", None
    if not available:
        return "pending", None
    row = db.execute(
        "SELECT observed_at,payload FROM operating_checks WHERE hypothesis_id=?", (key,)
    ).fetchone()
    if not row or not date_utc(row[0]) or date_utc(row[0]) > when:
        return "pending", None
    check = json.loads(row[1])
    proof = check.get("proof") or {}
    published = date_utc(proof.get("available_at"))
    result = check.get("result", "unresolved")
    status = result
    if result in ("confirmed", "contradicted"):
        if (
            date_utc(row[0]) <= date_utc(case["issued"])
            or published
            and published <= date_utc(case["issued"])
        ):
            status = "known_at_issue"
        elif published is None:
            status = "timing_unknown"
    return status, {
        "known_at": row[0],
        "published_at": proof.get("available_at"),
        "period_end": proof.get("period_end"),
        "result": result,
        "url": proof.get("source_url"),
        "within_deadline": check.get("within_deadline"),
    }


def _attributions(db, when, stamp, matured):
    condition = (
        "a.known IS NOT NULL AND v.gross IS NOT NULL"
        if matured
        else "(a.known IS NULL OR v.gross IS NULL)"
    )
    rows = _rows(
        db,
        f"""SELECT c.symbol,c.ref,c.issued,c.source,c.operating,c.features,v.method,v.gross,v.reason,
       a.entry,a.exit,a.known,a.stock_open,a.stock_close,a.spy_open,a.spy_close,a.stock_return,a.spy_return,a.excess,a.net,a.label
       FROM method_cases c JOIN method_views v ON v.case_id=c.id
       LEFT JOIN method_actual a ON a.case_id=c.id AND a.known<=?
       WHERE c.issued<=? AND {condition} ORDER BY (a.known IS NULL),(v.gross IS NULL),a.exit DESC,c.issued DESC,c.symbol,v.method LIMIT 80""",
        (stamp, stamp),
    )
    available = bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='operating_checks'"
        ).fetchone()
    )
    out = []
    for r in rows:
        pred = r["gross"]
        observed = r["known"] is not None
        comparable = observed and pred is not None
        pred_net = pred - COST if pred is not None else None
        operating, proof = _operating(db, r, when, available)
        out.append(
            {
                "symbol": r["symbol"],
                "as_of": r["ref"],
                "issued_at": r["issued"],
                "known_at": r["known"],
                "method_id": r["method"],
                "method_name": _describe(r["method"])[0],
                "state": "input_missing"
                if pred is None
                else "observed"
                if observed
                else "awaiting_outcome",
                "predicted_excess": pred,
                "predicted_net": pred_net,
                "actual_excess": r["excess"],
                "actual_net": r["net"],
                "stock_return": r["stock_return"],
                "benchmark_return": r["spy_return"],
                "benchmark_prior": SPY_PRIOR,
                "entry": r["entry"],
                "exit": r["exit"],
                "entry_stock": r["stock_open"],
                "exit_stock": r["stock_close"],
                "entry_spy": r["spy_open"],
                "exit_spy": r["spy_close"],
                "direction_correct": bool((pred_net > 0) == bool(r["label"]))
                if comparable
                else None,
                "absolute_error": abs(r["excess"] - pred) if comparable else None,
                "magnitude_error": abs(abs(r["net"]) - abs(pred_net))
                if comparable
                else None,
                "relative_error": r["excess"] - pred if comparable else None,
                "benchmark_surprise": r["spy_return"] - SPY_PRIOR if observed else None,
                "stock_error": r["stock_return"] - (SPY_PRIOR + pred)
                if comparable
                else None,
                "operating_status": operating,
                "operating_proof": proof,
                "missing_reason": r["reason"],
                "source": json.loads(r["source"]),
                "unknown_reason": "价格与 SPY 的差额可复算。经营核验单独取自原始披露，误差中的行业因素、模型误设和市场误价各占多少仍不可识别。"
                if comparable
                else (r["reason"] or "尚未取得未来第 63 个共同交易日的完整价格。"),
            }
        )
    return out


def report(db, when):
    stamp = _time(when)
    trials, events, champ, chall = _state(db, stamp)
    count, eligible, missing, matured = db.execute(
        """SELECT COUNT(*),COALESCE(SUM(c.eligible),0),
        COUNT(CASE WHEN NOT EXISTS(SELECT 1 FROM method_views v WHERE v.case_id=c.id AND v.method!='parity' AND v.gross IS NOT NULL) THEN 1 END),
        COUNT(a.known) FROM method_cases c LEFT JOIN method_actual a ON a.case_id=c.id AND a.known<=?
        WHERE c.issued<=?""",
        (stamp, stamp),
    ).fetchone()
    complete = db.execute(
        "SELECT COUNT(*) FROM method_cohorts WHERE closed<=? AND status='complete'",
        (stamp,),
    ).fetchone()[0]
    censored = db.execute(
        "SELECT COUNT(*) FROM method_cohorts WHERE closed<=? AND status='censored'",
        (stamp,),
    ).fetchone()[0]
    aggregates = {
        r["method"]: r
        for r in _rows(
            db,
            """SELECT v.method,COUNT(v.gross) AS published,COUNT(*)-COUNT(v.gross) AS missing,
          COUNT(CASE WHEN v.gross IS NOT NULL THEN a.known END) AS matured,AVG(ABS(v.gross-a.excess)) AS mae,
          AVG(CASE WHEN v.gross IS NOT NULL AND a.known IS NOT NULL THEN ((v.gross>?)=a.label) END) AS direction_rate
          FROM method_views v JOIN method_cases c ON c.id=v.case_id LEFT JOIN method_actual a ON a.case_id=c.id AND a.known<=?
          WHERE c.issued<=? GROUP BY v.method""",
            (COST, stamp, stamp),
        )
    }
    methods = []
    per_method = {t["method"]: t for t in trials.values()}
    comparison_only = sorted(
        key for key in aggregates if key not in BASES and key not in per_method
    )
    for key in list(BASES) + list(per_method) + comparison_only:
        name, formula = _describe(key)
        values = aggregates.get(
            key,
            {
                "published": 0,
                "missing": 0,
                "matured": 0,
                "mae": None,
                "direction_rate": None,
            },
        )
        status = (
            per_method[key]["status"]
            if key in per_method
            else "fixed_control"
            if key in comparison_only
            else "standing"
        )
        methods.append(
            {
                "id": key,
                "name": name,
                "formula": formula,
                "status": status,
                **{
                    field: values[field]
                    for field in (
                        "published",
                        "missing",
                        "matured",
                        "mae",
                        "direction_rate",
                    )
                },
            }
        )
    trial = chall or champ or (list(trials.values())[-1] if trials else None)
    validation = None
    if trial:
        selected = _round_groups(db, stamp, trial, "challenger")[:VALIDATE]
        validation = _heldout(db, selected, stamp, trial)
    reference = trial["reference"] if trial else BASE
    training = json.loads(trial["fit"]) if trial else None
    control = (training or {}).get("synthesis", {}).get("fixed_control")
    monitor = None
    if champ:
        latest = _round_groups(db, stamp, champ, "champion")[-4:]
        _, monitor = _monitor(db, latest, stamp, champ)
        monitor.update(
            reference=BASE,
            required=4,
            last_observed_at=latest[-1]["closed"] if latest else None,
        )
    competition = {
        "champion": champ["method"] if champ else None,
        "champion_name": _describe(champ["method"])[0] if champ else None,
        "challenger": chall["method"] if chall else None,
        "challenger_name": _describe(chall["method"])[0] if chall else None,
        "reference": reference,
        "reference_name": _describe(reference)[0],
        "next_reference": champ["method"] if champ else BASE,
        "training": training,
        "fixed_control_name": _describe(control)[0] if control else None,
        "monitor": monitor,
        "training_periods": json.loads(trial["fit"])["periods"]
        if trial
        else min(TRAIN, complete),
        "validation_periods": validation["periods"] if validation else 0,
        "validation": validation,
        "train_required": TRAIN,
        "validation_required": VALIDATE,
        "grammar_size": len(GRAMMAR),
        "min_gain": MIN_IMPROVEMENT,
        "cost": COST,
        "applies_to_orders": False,
    }
    status = "champion" if champ else "validation" if chall else "collecting"
    headline = {
        "champion": "已选出通过前瞻对照的影子方法，继续检验后续误差。",
        "validation": "挑战方法正在等待后续冻结预测的独立检验。",
        "collecting": "尚无通过前瞻对照的影子冠军。",
    }[status]
    counts = {
        "cases": count,
        "eligible": eligible,
        "missing": missing,
        "matured": matured,
        "independent_periods": complete,
        "censored_periods": censored,
        "opinions_published": sum(m["published"] for m in methods),
        "opinions_missing": sum(m["missing"] for m in methods),
    }
    return {
        "version": VERSION,
        "status": status,
        "summary": headline,
        "counts": counts,
        "methods": methods,
        "competition": competition,
        "attributions": _attributions(db, when, stamp, True),
        "pending_forecasts": _attributions(db, when, stamp, False),
        "audit": [{**e, "detail": json.loads(e["detail"])} for e in events[-20:]],
        "methodology": {
            "currency": "USD",
            "horizon_common_sessions": HORIZON,
            "benchmark": "SPY",
            "price_return_only": True,
            "cost": COST,
            "cost_reference_usd": 10000,
            "benchmark_return_prior": SPY_PRIOR,
            "competition_loss": "mean absolute error of net excess price return, equal names within each nonoverlapping period, equal periods",
            "forecast_source": "only frozen observations available before issuance",
            "error_correction": {
                "train_periods": TRAIN,
                "min_same_direction": 6,
                "max_offset_bp": MAX_BIAS_BP,
                "proposals_per_window": 1,
                "enters_portfolio": False,
            },
            "grammar": [
                {"id": k, "name": _describe(k)[0], "formula": _describe(k)[1]}
                for k in EXPRESSIONS
            ],
        },
        "rows": [
            {
                "name": "首次登记证券",
                "value": f"{matured}/{count} 已到期",
                "detail": f"{eligible} 项有同日发行人与 SPY 报价，{missing} 项缺少可用的公司估值或价格趋势输入。",
            },
            {
                "name": "未来观察目标",
                "value": "63 个共同交易日",
                "detail": "签发后才开盘的首个共同交易日开盘至第 63 日收盘，美元拆股可比价格收益。股票毛回报减 SPY 毛回报，再扣 13 基点标准往返成本。不含股息。",
            },
            {
                "name": "方法生成与竞争",
                "value": f"{complete} 个完整独立期间",
                "detail": "8 个固定对照之外，系统用最近 8 期的已到期误差生成至多一条修正式。至少 6 期偏差同向，修正最多正负 5 个百分点。胜出提议须在随后 8 期逐期优于参照方法和 SPY 持平基线，平均绝对误差至少改善 25 基点，方向正确率最多下降 2 个百分点，每期至少 2 家且覆盖至少 75%。",
            },
            {
                "name": "错误分解",
                "value": "百分点",
                "detail": "方向比较扣费后是否跑赢。幅度误差比较实际与预测净超额的绝对大小。个股收益误差等于同期 SPY 意外变化加上相对 SPY 的预测误差，经营反证还需独立披露。",
            },
            {
                "name": "结论边界",
                "value": "隔离研究",
                "detail": "日常方法汇总可含重叠预测。冠军只依据不重叠的未来期间。样本小且可能共享市场冲击，方法表现无法辨认企业经营因果或证明组合获利。",
            },
        ],
    }


def observations_due(db, when, limit=10):
    stamp = _time(when)
    pending = _pending(db, stamp)
    if not pending or not limit:
        return []
    floor = min(
        date_utc(r["issued"]).astimezone(NY).date().isoformat() for r in pending
    )
    end = _closed_through(when)
    spy = _prices(db, "SPY", stamp, floor, end)
    stocks, due = {}, {}
    for c in pending:
        s = c["symbol"]
        if s in due:
            continue
        days = _after_open(spy, c["issued"])
        age = (when - date_utc(c["issued"])).days
        if len(days) < HORIZON and age < 100:
            continue
        if s not in stocks:
            stocks[s] = _prices(db, s, stamp, floor, end)
        stock = stocks[s]
        common = [d for d in days if d in stock]
        entry = c["entry"] or (common[0] if common else None)
        if (
            len(common) < HORIZON
            or entry not in stock
            or not _positive(stock[entry][0])
        ):
            due[s] = c["issued"]
    recent = _time(when - dt.timedelta(days=30))
    attempts = {
        s: (last, n)
        for s, last, n in db.execute(
            "SELECT symbol,MAX(at),COUNT(*) FROM method_attempts WHERE at BETWEEN ? AND ? GROUP BY symbol",
            (recent, stamp),
        )
    }
    ready = []
    for s, t in due.items():
        last, n = attempts.get(s, ("", 0))
        if (
            not last
            or date_utc(last) + dt.timedelta(days=(0, 1, 2, 4, 7)[min(n, 4)]) <= when
        ):
            ready.append((last, t, s))
    return [r[2] for r in sorted(ready)[: max(0, min(int(limit), 10))]]


def mark_attempts(db, symbols, when):
    stamp = _time(when)
    names = list(dict.fromkeys(symbols))
    if len(names) > 10 or any(
        not isinstance(s, str) or not SYMBOL.fullmatch(s) for s in names
    ):
        raise ValueError("单次影子方法到期补采最多十个证券代码")
    with _atomic(db):
        db.executemany(
            "INSERT OR IGNORE INTO method_attempts VALUES(?,?)",
            ((s, stamp) for s in names),
        )
