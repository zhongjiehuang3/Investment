"""Prospective calibration for 63 common US sessions. All scores and returns are decimal USD price returns."""

import bisect
import datetime as dt
import hashlib
import json
import math
from collections import defaultdict
from decimal import Decimal
from statistics import mean, stdev

from market import NY
from strategy_engine import date_utc, session_at, valid
from strategy_learning import SYMBOL, _atomic, _closed_through, _rows, _time

RULE = "adaptive-price63-v2.2"
SCORE_POLICY = "paper-us-v2.2"
# Existing cohort rows predate an explicit rule column. Their first frozen constituent owns the cohort.
COHORT_RULE_SQL = "(SELECT first.rule FROM adaptive_forecasts first WHERE first.cohort=c.id ORDER BY first.issued,first.symbol LIMIT 1)"
COST = 0.0013
HORIZON = 63
CUTS = (-0.02, 0.02)
TRAIN_MIN, TRAIN_MAX, VALIDATION, STRIDE = 8, 16, 8, 4
CELL_MIN, MIN_SYMBOLS = 6, 2
MIN_COVERAGE = 0.75
MIN_BRIER_GAIN = 0.01
DRIFT_PERIODS, DRIFT_LOSS = 4, 0.02
CENSOR_GRACE = 10
STALE_DAYS = 150


def _dump(item):
    return json.dumps(
        item, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _hash(item):
    return hashlib.sha256(_dump(item).encode()).hexdigest()


def initialize(db):
    schema = (
        "CREATE TABLE IF NOT EXISTS adaptive_decisions(id TEXT PRIMARY KEY,issued TEXT NOT NULL)",
        """CREATE TABLE IF NOT EXISTS adaptive_cohorts(id INTEGER PRIMARY KEY,decision_id TEXT NOT NULL UNIQUE,
           issued TEXT NOT NULL,closed TEXT,end_day TEXT,status TEXT NOT NULL DEFAULT 'open')""",
        """CREATE TABLE IF NOT EXISTS adaptive_forecasts(symbol TEXT NOT NULL,as_of TEXT NOT NULL,
           decision_id TEXT NOT NULL,issued TEXT NOT NULL,score REAL NOT NULL,cohort INTEGER,rule TEXT NOT NULL,
           PRIMARY KEY(symbol,as_of), FOREIGN KEY(cohort) REFERENCES adaptive_cohorts(id))""",
        """CREATE TABLE IF NOT EXISTS adaptive_publications(symbol TEXT NOT NULL,as_of TEXT NOT NULL,
           payload TEXT NOT NULL,PRIMARY KEY(symbol,as_of),FOREIGN KEY(symbol,as_of) REFERENCES adaptive_forecasts(symbol,as_of))""",
        """CREATE TABLE IF NOT EXISTS adaptive_prices(symbol TEXT NOT NULL,day TEXT NOT NULL,known TEXT NOT NULL,
           opening REAL,closing REAL NOT NULL,raw_open REAL,raw_close REAL,split REAL,
           PRIMARY KEY(symbol,day,known)) WITHOUT ROWID""",
        """CREATE TABLE IF NOT EXISTS adaptive_endpoints(symbol TEXT NOT NULL,as_of TEXT NOT NULL,entry TEXT NOT NULL,
           exit TEXT,PRIMARY KEY(symbol,as_of),FOREIGN KEY(symbol,as_of) REFERENCES adaptive_forecasts(symbol,as_of))""",
        """CREATE TABLE IF NOT EXISTS adaptive_outcomes(symbol TEXT NOT NULL,as_of TEXT NOT NULL,entry TEXT NOT NULL,
           exit TEXT NOT NULL,known TEXT NOT NULL,stock_open REAL NOT NULL,stock_close REAL NOT NULL,spy_open REAL NOT NULL,
           spy_close REAL NOT NULL,stock_return REAL NOT NULL,spy_return REAL NOT NULL,excess REAL NOT NULL,net REAL NOT NULL,
           label INTEGER NOT NULL,PRIMARY KEY(symbol,as_of),FOREIGN KEY(symbol,as_of) REFERENCES adaptive_forecasts(symbol,as_of))""",
        """CREATE TABLE IF NOT EXISTS adaptive_models(id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,created TEXT NOT NULL,
           train_ids TEXT NOT NULL,params TEXT NOT NULL,rule TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS adaptive_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,model TEXT,
           kind TEXT NOT NULL,actor TEXT NOT NULL,reason TEXT NOT NULL,detail TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS adaptive_guesses(symbol TEXT NOT NULL,as_of TEXT NOT NULL,model TEXT NOT NULL,
           role TEXT NOT NULL,p REAL,net_mean REAL,q10 REAL,q90 REAL,base_p REAL NOT NULL,base_mean REAL NOT NULL,
           PRIMARY KEY(symbol,as_of,model),FOREIGN KEY(symbol,as_of) REFERENCES adaptive_forecasts(symbol,as_of))""",
        """CREATE TABLE IF NOT EXISTS adaptive_attempts(symbol TEXT NOT NULL,at TEXT NOT NULL,PRIMARY KEY(symbol,at))""",
        "CREATE INDEX IF NOT EXISTS adaptive_cohort_members ON adaptive_forecasts(cohort,symbol)",
    )
    with _atomic(db):
        for sql in schema:
            db.execute(sql)
        columns = {r[1] for r in db.execute("PRAGMA table_info(adaptive_prices)")}
        for column in ("raw_open", "raw_close", "split"):
            if column not in columns:
                db.execute(f"ALTER TABLE adaptive_prices ADD COLUMN {column} REAL")


def _day(value):
    if not isinstance(value, str):
        raise TypeError("参考交易日须为 ISO 日期")
    return dt.date.fromisoformat(value).isoformat()


def _positive(value):
    return valid(value) and value > 0


def _latest_prices(db, symbol, stamp, floor, end):
    rows = db.execute(
        """
        SELECT d.day,d.opening,d.closing,d.raw_open,d.raw_close,d.split FROM adaptive_prices d
        JOIN (SELECT day,MAX(known) k FROM adaptive_prices WHERE symbol=? AND known<=? AND day BETWEEN ? AND ?
              GROUP BY day) m ON m.day=d.day AND m.k=d.known WHERE d.symbol=? ORDER BY d.day
        """,
        (symbol, stamp, floor, end, symbol),
    )
    return {r[0]: tuple(r[1:]) for r in rows}


def import_prices(db, bundle, when):
    """Persist changed, cutoff-safe adjusted opens/closes together. Legacy close-only bars keep a missing open."""
    stamp, end = _time(when), _closed_through(when)
    first = db.execute("SELECT MIN(issued) FROM adaptive_forecasts").fetchone()[0]
    start = (date_utc(first) if first else when).astimezone(NY).date() - dt.timedelta(
        days=7
    )
    count = 0
    with _atomic(db):
        for symbol, asset in {
            **bundle.get("assets", {}),
            "SPY": bundle.get("benchmark", {}),
        }.items():
            if (
                not SYMBOL.fullmatch(symbol)
                or asset.get("price_stale")
                or asset.get("stale")
            ):
                continue
            openings = {
                p[0]: p[1]
                for p in (asset.get("opens") or [])
                if len(p) >= 2 and _positive(p[1])
            }
            old = _latest_prices(db, symbol, stamp, start.isoformat(), end)
            changes = []
            for bar in asset.get("bars", []):
                if (
                    len(bar) < 5
                    or not start.isoformat() <= bar[0] <= end
                    or not all(_positive(bar[i]) for i in (1, 2, 4))
                ):
                    continue
                day = _day(bar[0])
                opening = openings.get(day)
                raw_open = opening * (bar[1] / bar[2]) if opening is not None else None
                levels = (opening, bar[2], raw_open, bar[1], bar[4])
                if old.get(day) != levels:
                    changes.append((symbol, day, stamp, *levels))
            if changes:
                before = db.total_changes
                db.executemany(
                    """INSERT OR IGNORE INTO adaptive_prices
                    (symbol,day,known,opening,closing,raw_open,raw_close,split) VALUES(?,?,?,?,?,?,?,?)""",
                    changes,
                )
                count += db.total_changes - before
    return count


def _events(db, stamp):
    rows = _rows(
        db,
        """SELECT e.* FROM adaptive_events e LEFT JOIN adaptive_models m ON e.model=m.id
                WHERE e.at<=? AND (m.rule=? OR e.model IS NULL) ORDER BY e.at,e.id""",
        (stamp, RULE),
    )
    # Historical unversioned events with no model belonged to the v2.1 release.
    return [
        r
        for r in rows
        if r["model"] is not None
        or json.loads(r["detail"]).get("rule", "adaptive-price63-v2.1") == RULE
    ]


def _event(db, stamp, model, kind, reason, detail=None, actor="system"):
    db.execute(
        "INSERT INTO adaptive_events(at,model,kind,actor,reason,detail) VALUES(?,?,?,?,?,?)",
        (stamp, model, kind, actor, reason, _dump({**(detail or {}), "rule": RULE})),
    )


def _models(db, stamp):
    records = {
        m["id"]: m
        for m in _rows(
            db,
            "SELECT * FROM adaptive_models WHERE created<=? AND rule=?",
            (stamp, RULE),
        )
    }
    events = _events(db, stamp)
    for ev in events:
        model = records.get(ev["model"])
        if model is not None:
            model.update(
                status=ev["kind"], status_at=ev["at"], metrics=json.loads(ev["detail"])
            )
    for model in records.values():
        model["params"] = json.loads(model["params"])
        model["train_ids"] = json.loads(model["train_ids"])
    return records, events


def _blank(status="abstain", n=0, model=None):
    return {
        "probability": None,
        "lower": None,
        "upper": None,
        "n": n,
        "calibrated": False,
        "status": status,
        "model_version": model,
        "expected_excess63": None,
        "expected_net63": None,
        "q10": None,
        "q50": None,
        "q90": None,
    }


def _estimate(model, score, public=False):
    if not model or not valid(score):
        return _blank()
    index = bisect.bisect_right(CUTS, score)
    cell = model["params"]["cells"][index]
    n = cell["n"]
    if not cell["supported"]:
        return _blank("unsupported_bin", n, model["id"])
    if public and index not in model["metrics"].get("validated_bins", []):
        return _blank("unvalidated_bin", n, model["id"])
    p = cell["p"]
    # Simultaneous stock moves within a period count as one bounded observation.
    width = math.sqrt(math.log(40) / (2 * n))
    result = _blank("calibrated" if public else "shadow", n, model["id"])
    result.update(
        probability=p,
        lower=max(0.0, p - width),
        upper=min(1.0, p + width),
        calibrated=public,
    )
    # These are marginal historical quantiles for the net-excess target, never probability bounds.
    if not public or index in model.get("metrics", {}).get("magnitude_bins", []):
        result.update(
            expected_net63=cell["average"],
            expected_excess63=cell["average"] + COST,
            q10=cell["q"][0],
            q50=cell["q"][1],
            q90=cell["q"][2],
        )
    return result


def predict(ctx, score63):
    """Probability of beating SPY after the reference cost. Abstention uses JSON nulls."""
    active = ctx.get("model")
    if active and (ctx.get("rule") != RULE or active.get("rule") != RULE):
        return _blank("version_mismatch")
    return _estimate(active, score63, public=True)


def freeze(db, decision_id, candidates, when):
    stamp = _time(when)
    if not decision_id or not str(decision_id).strip():
        raise ValueError("缺少决策编号")
    decision_id = str(decision_id)
    with _atomic(db):
        if not db.execute(
            "INSERT OR IGNORE INTO adaptive_decisions VALUES(?,?)", (decision_id, stamp)
        ).rowcount:
            return 0
        models, _ = _models(db, stamp)
        live = [
            m
            for m in models.values()
            if m.get("status") in ("active", "shadow")
            and (m["status"] != "active" or not _expired(db, m, when))
        ]
        previous = db.execute(
            f"SELECT c.id,c.closed FROM adaptive_cohorts c WHERE {COHORT_RULE_SQL}=? ORDER BY c.id DESC LIMIT 1",
            (RULE,),
        ).fetchone()
        open_cohort = (
            previous is None or previous[1] is not None and previous[1] <= stamp
        )
        cohort_id = None
        added = 0
        for c in candidates:
            score, symbol = c.get("forecast63"), c.get("symbol")
            if not valid(score):
                continue
            if (
                not isinstance(symbol, str)
                or not SYMBOL.fullmatch(symbol)
                or symbol == "SPY"
            ):
                raise ValueError("预测证券代码无效")
            day = _day(c.get("as_of"))
            if session_at(day, 16, 20) > when:
                raise ValueError("参考收盘在首次预测时刻尚不可用")
            if db.execute(
                "SELECT 1 FROM adaptive_forecasts WHERE symbol=? AND as_of=?",
                (symbol, day),
            ).fetchone():
                continue
            if (
                c.get("policy_version") is not None
                and c["policy_version"] != SCORE_POLICY
            ):
                raise ValueError("分数生成规则与当前校准版本不一致")
            sources = c.get("dates") or {}
            for field in ("published_at", "valuation_at", "research_at"):
                source_time = sources.get(field)
                if source_time is not None and (
                    date_utc(source_time) is None or date_utc(source_time) > when
                ):
                    raise ValueError("预测包含首次发布后才可用或时区不明的资料")
            active = next((m for m in live if m["status"] == "active"), None)
            offered = _estimate(active, score, public=True)
            frozen = c.get("probability_forecast", offered)
            if not isinstance(frozen, dict):
                raise TypeError("概率预测缺少结构化版本")
            if frozen.get("probability") is not None and any(
                frozen.get(k) != offered.get(k) for k in offered
            ):
                raise ValueError("对外概率与当时可用的校准版本不一致")
            if open_cohort and cohort_id is None:
                cohort_id = db.execute(
                    "INSERT INTO adaptive_cohorts(decision_id,issued) VALUES(?,?)",
                    (decision_id, stamp),
                ).lastrowid
            db.execute(
                "INSERT INTO adaptive_forecasts VALUES(?,?,?,?,?,?,?)",
                (symbol, day, decision_id, stamp, score, cohort_id, RULE),
            )
            db.execute(
                "INSERT INTO adaptive_publications VALUES(?,?,?)",
                (
                    symbol,
                    day,
                    _dump(
                        {
                            "probability_forecast": frozen,
                            "policy_version": c.get("policy_version"),
                            "dates": sources,
                            "score": score,
                            "cost": COST,
                            "rule": RULE,
                        }
                    ),
                ),
            )
            for model in live:
                val = (
                    {**_blank(), **frozen}
                    if model["status"] == "active"
                    else _estimate(model, score)
                )
                params = model["params"]
                db.execute(
                    "INSERT INTO adaptive_guesses VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        symbol,
                        day,
                        model["id"],
                        model["status"],
                        val["probability"],
                        val["expected_net63"],
                        val["q10"],
                        val["q90"],
                        params["base_p"],
                        params["base_mean"],
                    ),
                )
            added += 1
    return added


def _pending(db, stamp):
    return list(
        _rows(
            db,
            """
        SELECT f.*,e.entry,e.exit FROM adaptive_forecasts f LEFT JOIN adaptive_endpoints e USING(symbol,as_of)
        LEFT JOIN adaptive_outcomes o USING(symbol,as_of) WHERE f.issued<=? AND o.symbol IS NULL
        ORDER BY f.issued,f.symbol""",
            (stamp,),
        )
    )


def _market_days(days, moment):
    day = moment.astimezone(NY).date()
    start = bisect.bisect_left(days, day.isoformat())
    if start < len(days) and session_at(days[start], 9, 30) <= moment:
        start += 1
    if start == len(days) or (dt.date.fromisoformat(days[start]) - day).days > 7:
        return []
    return days[start:]


def _end_prices(series, entry, end):
    # Express both endpoints in the shares traded on the exit date. A later market-data refresh
    # can legitimately change the vendor's adjusted units without changing this price return.
    entry_raw, end_raw = series[entry][2], series[end][3]
    splits = [
        quote[4]
        for day, quote in series.items()
        if entry < day <= end and quote[4] != 1
    ]
    if (
        not _positive(entry_raw)
        or not _positive(end_raw)
        or any(not _positive(r) for r in splits)
    ):
        return None
    factor = math.prod(Decimal(str(r)) for r in splits)
    return Decimal(str(entry_raw)) / factor, Decimal(str(end_raw))


def _observe(db, when):
    stamp, end = _time(when), _closed_through(when)
    pending = _pending(db, stamp)
    if not pending:
        return 0
    floor = date_utc(pending[0]["issued"]).astimezone(NY).date().isoformat()
    spy = _latest_prices(db, "SPY", stamp, floor, end)
    days = list(spy)
    assets = {}
    added = 0
    for f in pending:
        symbol = f["symbol"]
        if symbol not in assets:
            assets[symbol] = _latest_prices(db, symbol, stamp, floor, end)
        stock = assets[symbol]
        market = _market_days(days, date_utc(f["issued"]))
        common = [d for d in market if d in stock]
        if not common:
            continue
        entry = f["entry"] or common[0]
        if not f["entry"]:
            db.execute(
                "INSERT INTO adaptive_endpoints(symbol,as_of,entry) VALUES(?,?,?)",
                (symbol, f["as_of"], entry),
            )
        offset = bisect.bisect_left(common, entry)
        if (
            offset == len(common)
            or common[offset] != entry
            or len(common) - offset < HORIZON
        ):
            continue
        end_day = f["exit"] or common[offset + HORIZON - 1]
        if f["exit"] is None:
            db.execute(
                "UPDATE adaptive_endpoints SET exit=? WHERE symbol=? AND as_of=? AND exit IS NULL",
                (end_day, symbol, f["as_of"]),
            )
        if end_day not in stock or end_day not in spy:
            continue
        stock_levels = _end_prices(stock, entry, end_day)
        spy_levels = _end_prices(spy, entry, end_day)
        if stock_levels is None or spy_levels is None:
            continue
        a, b, c, d = *stock_levels, *spy_levels
        stock_return, spy_return = b / a - 1, d / c - 1
        excess = stock_return - spy_return
        net = excess - Decimal("0.0013")
        beats = (b * c - d * a) * 10_000 > 13 * a * c
        db.execute(
            "INSERT INTO adaptive_outcomes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                symbol,
                f["as_of"],
                entry,
                end_day,
                stamp,
                float(a),
                float(b),
                float(c),
                float(d),
                float(stock_return),
                float(spy_return),
                float(excess),
                float(net),
                int(beats),
            ),
        )
        added += 1
    return added


def _close_cohorts(db, when):
    stamp = _time(when)
    for g in _rows(
        db,
        "SELECT * FROM adaptive_cohorts WHERE closed IS NULL AND issued<=? ORDER BY id",
        (stamp,),
    ):
        results = list(
            db.execute(
                """SELECT o.exit FROM adaptive_forecasts f LEFT JOIN adaptive_outcomes o
            ON (f.symbol,f.as_of)=(o.symbol,o.as_of) AND o.known<=? WHERE f.cohort=?""",
                (stamp, g["id"]),
            )
        )
        if results and all(r[0] for r in results):
            status, end = "complete", max(r[0] for r in results)
        else:
            days = [
                r[0]
                for r in db.execute(
                    """SELECT DISTINCT day FROM adaptive_prices WHERE symbol='SPY'
                    AND known<=? AND day>=? AND day<=? ORDER BY day""",
                    (stamp, g["issued"][:10], _closed_through(when)),
                )
            ]
            sessions = _market_days(days, date_utc(g["issued"]))
            if not sessions and len(days) >= HORIZON + CENSOR_GRACE:
                sessions = days  # The missing launch calendar remains censored even after the feed returns.
            if len(sessions) < HORIZON + CENSOR_GRACE:
                continue
            status, end = "censored", sessions[HORIZON + CENSOR_GRACE - 1]
        db.execute(
            "UPDATE adaptive_cohorts SET status=?,end_day=?,closed=? WHERE id=?",
            (status, end, stamp, g["id"]),
        )


def _fit(db, groups, stamp):
    samples = []
    for g in groups:
        rows = list(
            _rows(
                db,
                """SELECT f.symbol,f.score,o.net,o.label FROM adaptive_forecasts f
                JOIN adaptive_outcomes o USING(symbol,as_of) WHERE f.cohort=? AND o.known<=? AND f.rule=?
                ORDER BY f.symbol""",
                (g["id"], stamp, RULE),
            )
        )
        if rows:
            samples.append(rows)
    pooled_p = mean(mean(x["label"] for x in group) for group in samples)
    pooled_mean = mean(mean(x["net"] for x in group) for group in samples)
    cells = []
    for index in range(len(CUTS) + 1):
        periods = [
            [x for x in group if bisect.bisect_right(CUTS, x["score"]) == index]
            for group in samples
        ]
        periods = [group for group in periods if group]
        n = len(periods)
        names = {x["symbol"] for group in periods for x in group}
        cell = {
            "n": n,
            "names": len(names),
            "supported": n >= CELL_MIN and len(names) >= MIN_SYMBOLS,
        }
        if cell["supported"]:
            weighted = sorted(
                (x["net"], 1 / (n * len(group))) for group in periods for x in group
            )
            quantiles = []
            for q in (0.1, 0.5, 0.9):
                mass = 0
                for val, weight in weighted:
                    mass += weight
                    if mass >= q - 1e-12:
                        quantiles.append(val)
                        break
            cell.update(
                p=mean(mean(x["label"] for x in group) for group in periods),
                average=sum(x * w for x, w in weighted),
                q=quantiles,
            )
        cells.append(cell)
    return {"cells": cells, "base_p": pooled_p, "base_mean": pooled_mean}


def _evaluations(db, model_id, role, stamp):
    # Count every registered cohort with this model, including abstentions and late/missing prices.
    data = list(
        _rows(
            db,
            f"""SELECT c.id,c.status,c.closed,f.score,g.p,g.net_mean,g.q10,g.q90,g.base_p,g.base_mean,o.label,o.net
       FROM adaptive_guesses g JOIN adaptive_forecasts f USING(symbol,as_of) JOIN adaptive_cohorts c ON f.cohort=c.id
       LEFT JOIN adaptive_outcomes o ON (o.symbol,o.as_of)=(f.symbol,f.as_of) AND o.known<=c.closed
       WHERE g.model=? AND g.role=? AND c.closed<=? AND f.rule=? AND {COHORT_RULE_SQL}=? ORDER BY c.id,f.symbol""",
            (model_id, role, stamp, RULE, RULE),
        )
    )
    by = defaultdict(list)
    for row in data:
        by[row["id"]].append(row)
    results = []
    for cohort, rows in by.items():
        valid_rows = [r for r in rows if r["p"] is not None and r["label"] is not None]
        coverage = len(valid_rows) / len(rows)
        entry = {
            "id": cohort,
            "closed": rows[0]["closed"],
            "coverage": coverage,
            "usable": coverage >= MIN_COVERAGE and rows[0]["status"] == "complete",
        }
        if valid_rows:
            entry.update(
                brier=mean((r["p"] - r["label"]) ** 2 for r in valid_rows),
                base=mean((r["base_p"] - r["label"]) ** 2 for r in valid_rows),
                flat=0.25,
                mean_p=mean(r["p"] for r in valid_rows),
                freq=mean(r["label"] for r in valid_rows),
            )
            entry["bins"] = {}
            entry["amount_bins"] = {}
            for idx in range(len(CUTS) + 1):
                matches = [
                    r
                    for r in valid_rows
                    if bisect.bisect_right(CUTS, r["score"]) == idx
                ]
                if matches:
                    loss = mean((r["p"] - r["label"]) ** 2 for r in matches)
                    base = mean((r["base_p"] - r["label"]) ** 2 for r in matches)
                    entry["bins"][idx] = (base - loss, 0.25 - loss)
                    amounts_i = [r for r in matches if r["net_mean"] is not None]
                    if amounts_i:
                        mae = mean(abs(r["net_mean"] - r["net"]) for r in amounts_i)
                        entry["amount_bins"][idx] = (
                            mean(abs(r["base_mean"] - r["net"]) for r in amounts_i)
                            - mae,
                            mean(abs(r["score"] - COST - r["net"]) for r in amounts_i)
                            - mae,
                            mean(
                                r["q10"] - 1e-12 <= r["net"] <= r["q90"] + 1e-12
                                for r in amounts_i
                            ),
                        )
            amounts = [r for r in valid_rows if r["net_mean"] is not None]
            entry["amount_coverage"] = len(amounts) / len(rows)
            if amounts:
                entry.update(
                    mae=mean(abs(r["net_mean"] - r["net"]) for r in amounts),
                    pooled_mae=mean(abs(r["base_mean"] - r["net"]) for r in amounts),
                    score_mae=mean(abs(r["score"] - COST - r["net"]) for r in amounts),
                    interval_coverage=mean(
                        r["q10"] - 1e-12 <= r["net"] <= r["q90"] + 1e-12
                        for r in amounts
                    ),
                )
        results.append(entry)
    return results


def _expired(db, model, when):
    evaluated = _evaluations(db, model["id"], "active", _time(when))
    protects_amount = model["metrics"].get("magnitude_valid", False)
    last = max(
        [
            model["status_at"],
            *[
                r["closed"]
                for r in evaluated
                if r["usable"]
                and (not protects_amount or r.get("amount_coverage", 0) >= MIN_COVERAGE)
            ],
        ]
    )
    return when >= date_utc(last) + dt.timedelta(days=STALE_DAYS)


def _behavior(params, full):
    return [
        (
            [round(c["p"], 4), round(c["average"], 6), *[round(x, 6) for x in c["q"]]]
            if full
            else round(c["p"], 4)
        )
        if c["supported"]
        else None
        for c in params["cells"]
    ]


def _blocked(records, params):
    return any(
        m.get("status") in ("rejected", "withdrawn")
        and _behavior(m["params"], False) == _behavior(params, False)
        for m in records.values()
    )


def _metrics(periods):
    usable = [r for r in periods if r["usable"]]
    m = {
        "periods": len(periods),
        "eligible": len(usable),
        "coverage": mean(r["coverage"] for r in periods) if periods else 0,
        "ids": [r["id"] for r in periods],
        "brier": None,
        "base_brier": None,
        "flat_brier": 0.25,
        "passed": False,
        "magnitude_valid": False,
        "validated_bins": [],
        "magnitude_bins": [],
    }
    if not usable:
        return m
    brier, base = mean(r["brier"] for r in usable), mean(r["base"] for r in usable)
    # Pre-specify the two competitors and beat each on its own comparable held-out forecasts.
    comparisons = []
    for key in ("base", "flat"):
        diffs = [r[key] - r["brier"] for r in usable]
        gain = mean(diffs)
        lower = (
            gain - 1.895 * stdev(diffs) / math.sqrt(len(diffs))
            if len(diffs) >= 2
            else None
        )
        comparisons.append(
            {"gain": gain, "wins": sum(x > 0 for x in diffs), "lower": lower}
        )
    m.update(
        brier=brier,
        base_brier=base,
        comparisons=comparisons,
        gap=mean(r["mean_p"] - r["freq"] for r in usable),
    )
    m["passed"] = (
        len(usable) == VALIDATION
        and len(periods) == VALIDATION
        and all(
            v["gain"] >= MIN_BRIER_GAIN and v["wins"] >= 6 and v["lower"] > 0
            for v in comparisons
        )
    )
    for idx in range(len(CUTS) + 1):
        gains = [r["bins"][idx] for r in usable if idx in r["bins"]]
        if m["passed"] and len(gains) >= 4 and min(mean(a) for a in zip(*gains)) > 0:
            m["validated_bins"].append(idx)
    m["passed"] = bool(m["passed"] and m["validated_bins"])
    amounts = [r for r in usable if "mae" in r]
    if amounts:
        m.update(
            mae=mean(r["mae"] for r in amounts),
            pooled_mae=mean(r["pooled_mae"] for r in amounts),
            score_mae=mean(r["score_mae"] for r in amounts),
            interval_coverage=mean(r["interval_coverage"] for r in amounts),
        )
        m["magnitude_valid"] = bool(
            m["passed"]
            and len(amounts) == VALIDATION
            and min(m["pooled_mae"], m["score_mae"]) - m["mae"] >= 0.001
            and sum(r["mae"] < min(r["pooled_mae"], r["score_mae"]) for r in amounts)
            >= 6
            and m["interval_coverage"] >= 0.60
        )
        if m["magnitude_valid"]:
            for idx in m["validated_bins"]:
                g = [r["amount_bins"][idx] for r in usable if idx in r["amount_bins"]]
                if (
                    len(g) >= 4
                    and min(mean(v[i] for v in g) for i in (0, 1)) > 0
                    and mean(v[2] for v in g) >= 0.60
                ):
                    m["magnitude_bins"].append(idx)
            m["magnitude_valid"] = bool(m["magnitude_bins"])
    return m


def _lifecycle(db, when):
    stamp = _time(when)
    records, events = _models(db, stamp)
    closed = list(
        _rows(
            db,
            f"SELECT c.* FROM adaptive_cohorts c WHERE c.closed<=? AND {COHORT_RULE_SQL}=? ORDER BY c.id",
            (stamp, RULE),
        )
    )
    active = next((m for m in records.values() if m.get("status") == "active"), None)
    shadow = next((m for m in records.values() if m.get("status") == "shadow"), None)
    if active:
        if _expired(db, active, when):
            _event(
                db,
                stamp,
                active["id"],
                "withdrawn",
                "距启用或最后一个可验证的独立在线期间已满 150 天，撤回陈旧模型。",
                {"stale_days": STALE_DAYS},
            )
            return
        monitor = _evaluations(db, active["id"], "active", stamp)[-DRIFT_PERIODS:]
        if len(monitor) == DRIFT_PERIODS:
            usable = [r for r in monitor if r["usable"]]
            losses = [r["brier"] - min(r["base"], r["flat"]) for r in usable]
            magnitude_bad = False
            if active["metrics"].get("magnitude_valid"):
                measured = [
                    r
                    for r in usable
                    if r.get("amount_coverage", 0) >= MIN_COVERAGE and "mae" in r
                ]
                errors = [
                    r["mae"] - min(r["pooled_mae"], r["score_mae"]) for r in measured
                ]
                magnitude_bad = (
                    len(measured) < 3
                    or sum(d > 0.001 for d in errors) >= 3
                    and mean(errors) >= 0.003
                    or sum(r["interval_coverage"] < 0.50 for r in measured) >= 3
                    and mean(r["interval_coverage"] for r in measured) < 0.50
                )
            probability_bad = (
                len(usable) < 3
                or losses
                and mean(losses) >= DRIFT_LOSS
                and sum(x > 0 for x in losses) >= 3
            )
            if probability_bad or magnitude_bad:
                reason = (
                    "最近四期交易用收益幅度的误差、分位覆盖或可验证覆盖失效，撤回交易依据。"
                    if magnitude_bad
                    else "最近四个前瞻期间覆盖不足或 Brier 持续落后，回到弃答。"
                )
                _event(db, stamp, active["id"], "withdrawn", reason, _metrics(monitor))
                return
    if shadow:
        holdout = _evaluations(db, shadow["id"], "shadow", stamp)[:VALIDATION]
        if len(holdout) == VALIDATION:
            report = _metrics(holdout)
            if _blocked(records, shadow["params"]):
                _event(
                    db,
                    stamp,
                    shadow["id"],
                    "rejected",
                    "同一概率映射已撤回或未通过验证，禁止重新上线。",
                    report,
                )
            elif report["passed"]:
                if active:
                    _event(
                        db,
                        stamp,
                        active["id"],
                        "superseded",
                        "新版本已通过后续独立影子检验。",
                        {"next": shadow["id"]},
                    )
                _event(
                    db,
                    stamp,
                    shadow["id"],
                    "active",
                    "固定八期影子预测的 Brier 同时优于两个预先声明的基线。",
                    report,
                )
            else:
                _event(
                    db,
                    stamp,
                    shadow["id"],
                    "rejected",
                    "固定八期前瞻验证未达到 Brier 或覆盖门槛。",
                    report,
                )
        return
    # A fresh window may propose a challenger after the last fit. A failed fingerprint remains ineligible.
    recent = closed[-TRAIN_MAX:]
    training = [g for g in recent if g["status"] == "complete"]
    if len(training) < TRAIN_MIN or len(training) < MIN_COVERAGE * len(recent):
        return
    last_fit = max((max(m["train_ids"]) for m in records.values()), default=0)
    if last_fit and sum(g["id"] > last_fit for g in training) < STRIDE:
        return
    pause = max(
        (
            e["at"]
            for e in events
            if e["kind"] in ("withdrawn", "rejected", "manual_hold")
        ),
        default=None,
    )
    if pause and sum(g["closed"] > pause for g in training) < STRIDE:
        return
    params = _fit(db, training, stamp)
    if not any(c["supported"] for c in params["cells"]):
        return
    fingerprint = _hash([RULE, _behavior(params, True)])
    if _blocked(records, params) or any(
        m["fingerprint"] == fingerprint for m in records.values()
    ):
        return
    ids = [g["id"] for g in training]
    model_id = "C63-" + _hash([RULE, fingerprint, ids])[:12]
    db.execute(
        "INSERT INTO adaptive_models VALUES(?,?,?,?,?,?)",
        (model_id, fingerprint, stamp, _dump(ids), _dump(params), RULE),
    )
    _event(
        db,
        stamp,
        model_id,
        "shadow",
        "滚动训练完成，等待后续首次发布的影子预测核验。",
        {"training_periods": len(ids)},
    )


def advance(db, when):
    """Observe only prices available by when, then update prospectively monitored models."""
    with _atomic(db):
        added = _observe(db, when)
        _close_cohorts(db, when)
        _lifecycle(db, when)
    report = context(db, when)
    report["new_outcomes"] = added
    return report


def rollback(db, when, actor, reason):
    stamp = _time(when)
    if (
        not isinstance(actor, str)
        or not actor.strip()
        or not isinstance(reason, str)
        or not reason.strip()
    ):
        raise ValueError("撤回需要操作人和理由")
    with _atomic(db):
        records, _ = _models(db, stamp)
        targets = [
            m["id"] for m in records.values() if m.get("status") in ("active", "shadow")
        ]
        for model_id in targets:
            _event(
                db,
                stamp,
                model_id,
                "withdrawn",
                reason.strip()[:500],
                {},
                actor.strip()[:100],
            )
        _, events = _models(db, stamp)
        latest_stop = events[-1] if events else {}
        if not targets and latest_stop.get("kind") not in ("withdrawn", "manual_hold"):
            _event(
                db,
                stamp,
                None,
                "manual_hold",
                reason.strip()[:500],
                {},
                actor.strip()[:100],
            )
    return context(db, when)


def context(db, when):
    stamp = _time(when)
    models, events = _models(db, stamp)
    active = next((m for m in models.values() if m.get("status") == "active"), None)
    expired = active["id"] if active and _expired(db, active, when) else None
    if expired:
        active = None
    shadow = next((m for m in models.values() if m.get("status") == "shadow"), None)
    groups = {
        k: n
        for k, n in db.execute(
            f"""SELECT CASE WHEN c.closed IS NULL OR c.closed>? THEN 'open' ELSE c.status END,COUNT(*)
              FROM adaptive_cohorts c WHERE c.issued<=? AND {COHORT_RULE_SQL}=? GROUP BY 1""",
            (stamp, stamp, RULE),
        )
    }
    rule_counts = list(
        _rows(
            db,
            """SELECT f.rule, COUNT(*) AS count,COUNT(o.known) AS matured
        FROM adaptive_forecasts f LEFT JOIN adaptive_outcomes o ON (o.symbol,o.as_of)=(f.symbol,f.as_of) AND o.known<=?
        WHERE f.issued<=? GROUP BY f.rule ORDER BY f.rule""",
            (stamp, stamp),
        )
    )
    own = next(
        (v for v in rule_counts if v["rule"] == RULE), {"count": 0, "matured": 0}
    )
    count, matured = own["count"], own["matured"]
    archive = [v for v in rule_counts if v["rule"] != RULE]
    archived_count, archived_matured = (
        sum(v["count"] for v in archive),
        sum(v["matured"] for v in archive),
    )
    validation = (
        _metrics(_evaluations(db, shadow["id"], "shadow", stamp)[:VALIDATION])
        if shadow
        else None
    )
    monitor = (
        _metrics(_evaluations(db, active["id"], "active", stamp)[-DRIFT_PERIODS:])
        if active
        else None
    )
    version = f"{RULE}/{events[-1]['id'] if events else 0}"
    if expired:
        version += "/expired-" + expired
    status = "active" if active else "shadow" if shadow else "abstain"
    headline = {
        "active": "应用已通过独立前瞻验证的概率模型。",
        "shadow": "新模型正在接受影子验证，当前概率弃答。",
        "abstain": "尚无通过独立前瞻验证的模型，当前概率弃答。",
    }[status]
    if expired:
        headline = "距最后可验证时点已满 150 天，模型陈旧，当前概率弃答。"
    result = {
        "version": version,
        "rule": RULE,
        "status": status,
        "model_version": active["id"] if active else None,
        "shadow_version": shadow["id"] if shadow else None,
        "count": count,
        "matured": matured,
        "archived_count": archived_count,
        "archived_matured": archived_matured,
        "archived_by_rule": archive,
        "cohorts": groups,
        "validation": validation,
        "monitor": monitor,
        "activation_metrics": active["metrics"] if active else None,
        "audit": [{**e, "detail": json.loads(e["detail"])} for e in events[-20:]],
        "model": active,
        "correction": 0,
        "summary": headline,
        "rows": [
            {
                "name": "本版本前瞻样本",
                "value": f"{matured}/{count} 已到期",
                "detail": "每个证券与参考收盘日只纳入首次发布的预测。",
            },
            {
                "name": "归档预测",
                "value": f"{archived_matured}/{archived_count} 已到期",
                "detail": "旧规则预测继续按首发时登记的目标核验，训练和影子验证只采用本版本发布的分数。",
            },
            {
                "name": "目标",
                "value": "63 个共同交易日",
                "detail": "首发后下一个共同交易日开盘至第 63 个共同交易日收盘。股票超 SPY 的美元价格回报须严格超过 13 基点。均按拆股调整，未计股息。",
            },
            {
                "name": "滚动训练与影子验证",
                "value": f"{groups.get('complete', 0)} 个完整非重叠期间",
                "detail": "最多最近 16 期训练，至少 8 期。下一批 8 期使用事先冻结的影子预测，以 Brier 同时比较历史发生率及 50%。",
            },
            {
                "name": "撤回与不确定性",
                "value": status,
                "detail": "在线跟踪最近 4 期的 Brier、净超额误差及经验分位覆盖。距最后可验证时点满 150 天回到弃答。概率区间依赖期间独立假设，价格不能证明基本面因果。",
            },
        ],
    }
    last_report = next(
        (
            json.loads(e["detail"])
            for e in reversed(events)
            if e["kind"] in ("active", "rejected", "withdrawn")
            and "brier" in json.loads(e["detail"])
        ),
        None,
    )
    report = (
        validation
        if validation and validation["periods"]
        else active["metrics"]
        if active
        else last_report
    )

    def metric(value):
        return "待观察" if value is None else f"{value:.3f}"

    result["rows"].append(
        {
            "name": "影子验证 Brier · 越低越好",
            "value": metric(report.get("brier") if report else None),
            "detail": (
                f"同期冻结历史发生率 {metric(report['base_brier'])}，固定 50% 基线 0.250。"
                f"共 {report['periods']} 个独立期间，可评分覆盖 {report['coverage']:.0%}。"
            )
            if report
            else "等待首次预测对应的未来行情。对比同一批预测当时可用的历史发生率及 50% 两种基线。",
        }
    )
    if report and report.get("mae") is not None:
        result["rows"].append(
            {
                "name": "净超额收益幅度",
                "value": f"平均绝对误差 {report['mae']:.2%}",
                "detail": f"同期历史均值误差 {report['pooled_mae']:.2%}，原始估值分数误差 {report['score_mae']:.2%}，第 10 至 90 百分位覆盖 {report['interval_coverage']:.0%}。",
            }
        )
    if monitor and monitor["periods"]:
        result["rows"].append(
            {
                "name": "启用后监控",
                "value": f"{monitor['periods']}/4 期",
                "detail": f"当前模型 Brier {metric(monitor['brier'])}，冻结基线 {metric(monitor['base_brier'])}，固定基线 0.250。",
            }
        )
    return result


def due_symbols(db, when, limit=10):
    stamp, end = _time(when), _closed_through(when)
    pending = _pending(db, stamp)
    if not pending or not limit:
        return []
    floor = date_utc(pending[0]["issued"]).astimezone(NY).date().isoformat()
    spy = _latest_prices(db, "SPY", stamp, floor, end)
    days = list(spy)
    stocks, due = {}, {}
    for f in pending:
        symbol = f["symbol"]
        if symbol in due:
            continue
        market = _market_days(days, date_utc(f["issued"]))
        if len(market) < HORIZON:
            continue
        if symbol not in stocks:
            stocks[symbol] = _latest_prices(db, symbol, stamp, floor, end)
        stock = stocks[symbol]
        common = [day for day in market if day in stock]
        entry = f["entry"] or (common[0] if common else None)
        if (
            len(common) < HORIZON
            or entry not in stock
            or not _positive(stock[entry][0])
        ):
            due[symbol] = f["issued"]
    attempts = {
        s: (last, n)
        for s, last, n in db.execute(
            """SELECT symbol,MAX(at),COUNT(*) FROM adaptive_attempts
        WHERE at BETWEEN ? AND ? GROUP BY symbol""",
            (_time(when - dt.timedelta(days=30)), stamp),
        )
    }
    order = []
    for symbol, issued in due.items():
        last, n = attempts.get(symbol, ("", 0))
        delay = (0, 1, 2, 4, 7)[min(n, 4)]
        if not last or date_utc(last) + dt.timedelta(days=delay) <= when:
            order.append((last, issued, symbol))
    return [r[2] for r in sorted(order)[: max(0, min(int(limit), 10))]]


def mark_due_attempts(db, symbols, when):
    stamp = _time(when)
    chosen = list(dict.fromkeys(symbols))
    if len(chosen) > 10 or any(
        not isinstance(s, str) or not SYMBOL.fullmatch(s) for s in chosen
    ):
        raise ValueError("到期采集最多十个证券代码")
    with _atomic(db):
        db.executemany(
            "INSERT OR IGNORE INTO adaptive_attempts VALUES(?,?)",
            ((s, stamp) for s in chosen),
        )
