"""The private forward paper ledger. All writes belong to the caller's transaction."""

import datetime as dt
import math
from statistics import mean
import storage as st
from strategy_engine import POLICY, date_utc, session_at


def initialize_forward(db):
    db.execute("""CREATE TABLE IF NOT EXISTS v2_forward_marks(day TEXT PRIMARY KEY, equity REAL NOT NULL,
            start_equity REAL, spy_units REAL, spy_cash REAL, limited_units REAL, limited_cash REAL,
            spy_value REAL, limited_value REAL)""")
    for op in ("UPDATE", "DELETE"):
        db.execute(
            f"CREATE TRIGGER IF NOT EXISTS freeze_forward_{op} BEFORE {op} ON v2_forward_marks BEGIN SELECT RAISE(ABORT,'frozen forward mark'); END"
        )


def mark_forward(db, day, equity, opening_equity, spy_close, split):
    started = date_utc(st.meta(db, "v2_started"))
    if not started or session_at(day, 9, 30) <= started:
        return
    prev = db.execute("SELECT * FROM v2_forward_marks ORDER BY day DESC LIMIT 1").fetchone()
    opening = db.execute(
        "SELECT price FROM strategy_execution_opens WHERE symbol='SPY' AND day=?", (day,)
    ).fetchone()
    basis = prev["start_equity"] if prev else opening_equity

    def sleeve(fraction, units, cash, prior_value):
        count = prev[units] * split if prev and prev[units] is not None else 0
        money = prev[cash] if prev else basis
        if money is None or (prev and prev[prior_value] is None):
            return None, None, None
        if not prev or prev["day"][:7] != day[:7]:
            if not opening:
                return None, None, None
            # Register the dollar budget at the previous close; the new opening
            # price only converts it to affordable shares, as in historical replay.
            stock_value = prev[prior_value] - prev[cash] if prev else 0
            desired = (money + stock_value) * fraction - stock_value
            px = opening[0]
            if desired > 0:
                per_share = px * (1 + POLICY["slippage_bps"] / 10000) * (1 + POLICY["fee_bps"] / 10000)
                delta = max(0, math.floor((min(money, desired) - POLICY["fee_fixed"]) / per_share))
            else:
                delta = -min(count, math.floor(-desired / px))
            if delta:
                actual = px * (1 + math.copysign(POLICY["slippage_bps"] / 10000, delta))
                money -= (
                    delta * actual + POLICY["fee_fixed"] + abs(delta * actual) * POLICY["fee_bps"] / 10000
                )
                count += delta
        return count, money, money + count * spy_close

    a, b, c = sleeve(1.0, "spy_units", "spy_cash", "spy_value")
    d, e, f = sleeve(0.70, "limited_units", "limited_cash", "limited_value")
    db.execute(
        "INSERT INTO v2_forward_marks VALUES(?,?,?,?,?,?,?,?,?)", (day, equity, basis, a, b, d, e, c, f)
    )


def forward_report(db):
    rows = [
        dict(r)
        for r in db.execute(
            "SELECT day,equity,start_equity,spy_value,limited_value FROM v2_forward_marks ORDER BY day"
        )
    ]
    period = len(rows)
    basis = rows[0]["start_equity"] if rows else None

    def measure(key):
        values = [r[key] for r in rows]
        if not basis or not values or any(v is None for v in values):
            return dict(total=None, drawdown=None, sharpe=None)
        peak = basis
        dd = 0
        for v in values:
            peak = max(peak, v)
            dd = min(dd, v / peak - 1)
        # The first interval is an open-to-close stub. Sharpe needs full close-to-close sessions.
        changes = [b / a - 1 for a, b in zip(values, values[1:])]
        from statistics import stdev

        sd = stdev(changes) if len(changes) >= 252 else 0
        return dict(
            total=values[-1] / basis - 1,
            drawdown=dd,
            sharpe=mean(changes) * math.sqrt(252) / sd if sd else None,
        )

    return dict(
        started=st.meta(db, "v2_started"),
        sessions=period,
        first=rows[0]["day"] if rows else None,
        last=rows[-1]["day"] if rows else None,
        portfolio=measure("equity"),
        benchmark=measure("spy_value"),
        limited=measure("limited_value"),
        cash_return=0 if basis else None,
    )


def holdings(db):
    return {r[0]: r[1] for r in db.execute("SELECT symbol,quantity FROM strategy_holdings WHERE quantity>0")}


def pins(db):
    return sorted(
        set(holdings(db))
        | {r[0] for r in db.execute("SELECT DISTINCT symbol FROM strategy_orders WHERE status='pending'")}
    )


def signature(db):
    trades = [
        list(r)
        for r in db.execute("SELECT id,status FROM strategy_orders WHERE status='pending' ORDER BY id")
    ]
    return st.stamp_id([st.meta(db, "strategy_cash"), sorted(holdings(db).items()), trades])


def ledger(db, day):
    cash = st.meta(db, "strategy_cash", POLICY["initial_cash"])
    pos = []
    for symbol, qty in sorted(holdings(db).items()):
        row = db.execute("SELECT price FROM strategy_bars WHERE symbol=? AND day=?", (symbol, day)).fetchone()
        price = row[0] if row else None
        pos.append(
            dict(symbol=symbol, quantity=qty, price=price, value=qty * price if price is not None else None)
        )
    equity = cash + sum(p["value"] for p in pos) if all(p["value"] is not None for p in pos) else None
    for p in pos:
        p["weight"] = p["value"] / equity if equity else None
    orders = [
        dict(r)
        for r in db.execute("SELECT * FROM strategy_orders ORDER BY requested_at DESC,id DESC LIMIT 200")
    ]
    return dict(
        cash=cash,
        equity=equity,
        initial_cash=POLICY["initial_cash"],
        as_of=day,
        positions=pos,
        orders=orders,
        inception=st.meta(db, "strategy_started"),
        order_count=db.execute("SELECT count(*) FROM strategy_orders").fetchone()[0],
    )


def risk_check(weights, payload):
    sectors = {}
    by = {c["symbol"]: c for c in payload["candidates"]}
    for s, w in weights.items():
        sec = by[s]["sector"]
        sectors[sec] = sectors.get(sec, 0) + w
    if (
        len(weights) > POLICY["max_names"]
        or max(weights.values(), default=0) > POLICY["max_weight"] + 1e-9
        or max(sectors.values(), default=0) > POLICY["max_sector"] + 1e-9
        or sum(weights.values()) > POLICY["max_exposure"] + 1e-9
    ):
        return "成交日价格触发仓位或行业上限"
    covariance = payload["risk"].get("covariance", {})
    var = 0
    for a, wa in weights.items():
        for b, wb in weights.items():
            cov = covariance.get("|".join(sorted((a, b))))
            if cov is None:
                return "风险协方差资料缺失"
            var += wa * wb * cov
    return "成交日价格触发组合波动上限" if var > POLICY["max_volatility"] ** 2 + 1e-9 else ""


def settle_group(db, rows, day):
    """Calculate every leg first. A rejected basket moves neither cash nor shares."""
    decision = st.load(
        db.execute("SELECT payload FROM strategy_decisions WHERE id=?", (rows[0]["decision_id"],)).fetchone()[
            0
        ]
    )
    old = holdings(db)
    target = old.copy()
    syms = set(old) | {r["symbol"] for r in rows}
    bars = {
        s: db.execute("SELECT * FROM strategy_bars WHERE symbol=? AND day=?", (s, day)).fetchone()
        for s in syms
    }
    cash = st.meta(db, "strategy_cash")
    use_open = decision.get("policy", {}).get("period_sessions") == 63
    policy = decision.get("policy") or POLICY
    candidates = {c["symbol"]: c for c in decision["candidates"]}
    quotes = {s: b["price"] for s, b in bars.items() if b}
    if use_open:
        quotes = {}
        for s in syms:
            row = db.execute(
                "SELECT price FROM strategy_execution_opens WHERE symbol=? AND day=?", (s, day)
            ).fetchone()
            if row:
                quotes[s] = row[0]
    fills = []
    reason = ""
    if use_open and any(order["side"] == "buy" for order in rows):
        from adaptive_learning import context

        opening_model = context(db, session_at(day, 9, 30))["model_version"]
        if not opening_model or decision.get("model_version") != opening_model:
            reason = "开盘时原概率模型已经失效或更替，重新提交审批"
    if any(b is None or s not in quotes for s, b in bars.items()):
        reason = "首个执行日缺少同口径执行价格，整组委托取消"
    for r in rows:
        if reason:
            break
        s = r["symbol"]
        if db.execute(
            "SELECT 1 FROM strategy_bars WHERE symbol=? AND day>? AND day<=? AND split!=1 LIMIT 1",
            (s, r["reference_date"], day),
        ).fetchone():
            reason = "参考日至成交日发生拆股，须按新股数重新审批"
            break
        bar = bars[s]
        signed = r["quantity"] * (1 if r["side"] == "buy" else -1)
        if use_open:
            h = candidates[s].get("chain") or {}
            expiration = date_utc((h.get("proof") or {}).get("valid_until"))
            coverage_end = date_utc(h.get("coverage_valid_until"))
            if expiration is None or min(expiration, coverage_end or expiration) < session_at(day, 9, 30):
                reason = "开盘时原始证据已过期，须重新审批"
                break
            # The full execution day's volume is unknown at its opening auction.
            liquidity = candidates[s].get("liquidity")
            capacity = liquidity / quotes[s] if liquidity else None
        else:
            capacity = bar["volume"]
        if capacity is None or abs(signed) > policy["max_participation"] * capacity:
            reason = "首个执行日成交量不足，整组委托取消"
            break
        price = quotes[s] * (1 + math.copysign(policy["slippage_bps"] / 10000, signed))
        fee = policy["fee_fixed"] + abs(signed) * price * policy["fee_bps"] / 10000
        target[s] = target.get(s, 0) + signed
        cash -= signed * price + fee
        fills.append((r["id"], price, fee, abs(price - quotes[s]) * abs(signed)))
    if not reason and (cash < -1e-8 or any(q < -1e-8 for q in target.values())):
        reason = "实际价格或费用超出可用现金或持股，整组委托取消"
    if not reason:
        total = cash + sum(q * quotes[s] for s, q in target.items() if q > 0)
        weights = {s: q * quotes[s] / total for s, q in target.items() if q > 1e-8}
        reason = risk_check(weights, decision)
    if reason:
        db.execute(
            "UPDATE strategy_orders SET status='cancelled',reason=?,execution_day=? WHERE decision_id=? AND status='pending'",
            (reason, day, rows[0]["decision_id"]),
        )
        return
    for order_id, price, fee, slippage in fills:
        db.execute(
            "UPDATE strategy_orders SET status='filled',price=?,fee=?,slippage=?,execution_day=?,reason=? WHERE id=?",
            (
                price,
                fee,
                slippage,
                day,
                "下一交易日开盘模拟成交" if use_open else "下一个完整交易日收盘模拟成交",
                order_id,
            ),
        )
    for s, q in target.items():
        db.execute(
            "INSERT INTO strategy_holdings VALUES(?,?) ON CONFLICT(symbol) DO UPDATE SET quantity=excluded.quantity",
            (s, max(q, 0)),
        )
    st.put(db, "strategy_cash", cash)


def settle(db, when):
    started = date_utc(st.meta(db, "strategy_started"))
    after = st.meta(db, "strategy_last_close", started.astimezone(dt.timezone.utc).date().isoformat())
    for day, bench, split_ratio in db.execute(
        "SELECT day,price,split FROM strategy_bars WHERE symbol='SPY' AND day>=? ORDER BY day", (after,)
    ).fetchall():
        if (
            day == st.meta(db, "strategy_last_close")
            or session_at(day, 16, 20) > when
            or session_at(day, 9, 30) <= started
        ):
            continue
        positions = holdings(db)
        actions = {
            symbol: db.execute(
                "SELECT split FROM strategy_bars WHERE symbol=? AND day=?", (symbol, day)
            ).fetchone()
            for symbol in positions
        }
        if any(row is None for row in actions.values()):
            # Freeze the whole day's processing until the held shares can be reconciled.
            return
        for symbol, qty in positions.items():
            split = actions[symbol][0]
            if split != 1:
                db.execute("UPDATE strategy_holdings SET quantity=? WHERE symbol=?", (qty * split, symbol))
        opening_equity = st.meta(db, "strategy_cash")
        for symbol, qty in holdings(db).items():
            opening = db.execute(
                "SELECT price FROM strategy_execution_opens WHERE symbol=? AND day=?", (symbol, day)
            ).fetchone()
            if not opening:
                opening_equity = None
                break
            opening_equity += qty * opening[0]
        groups = {}
        for order in db.execute(
            "SELECT * FROM strategy_orders WHERE status='pending' ORDER BY requested_at,id"
        ):
            if date_utc(order["requested_at"]) < session_at(day, 9, 30) and order["reference_date"] < day:
                groups.setdefault(order["decision_id"], []).append(order)
        for rows in groups.values():
            settle_group(db, rows, day)
        b = ledger(db, day)
        mark_forward(db, day, b["equity"], opening_equity, bench, split_ratio)
        prior = db.execute("SELECT spy,spy_raw FROM strategy_marks ORDER BY day DESC LIMIT 1").fetchone()
        spy = prior[0] * bench * split_ratio / prior[1] if prior else 1.0
        db.execute(
            "INSERT INTO strategy_marks(day,cash,equity,spy,spy_raw) VALUES(?,?,?,?,?)",
            (day, b["cash"], b["equity"], spy, bench),
        )
        st.put(db, "strategy_last_close", day)


def performance(db):
    rows = [dict(r) for r in db.execute("SELECT * FROM strategy_marks ORDER BY day")]
    if not rows:
        return dict(rows=[], periods=0, drawdown=None, excess=None, annualized_excess=None, interval=None)
    # Close-to-close comparable start, including fees incurred on the first eligible session.
    first = rows[0]
    peak = POLICY["initial_cash"]
    worst = 0
    for row in rows:
        v = row["equity"]
        peak = max(peak, v)
        row["drawdown"] = v / peak - 1
        worst = min(worst, row["drawdown"])
        row["return"] = v / POLICY["initial_cash"] - 1
        row["benchmark_return"] = row["spy"] / first["spy"] - 1
    excess = rows[-1]["return"] - rows[-1]["benchmark_return"]
    diffs = [b["equity"] / a["equity"] - b["spy"] / a["spy"] for a, b in zip(rows, rows[1:])]
    ci = None
    annual = None
    if len(diffs) >= 252:
        mu = mean(diffs)
        n = len(diffs)
        lrv = sum((x - mu) ** 2 for x in diffs) / n
        for lag in range(1, 6):
            lrv += 2 * (1 - lag / 6) * sum((x - mu) * (y - mu) for x, y in zip(diffs[lag:], diffs)) / n
        err = 1.96 * 252 * math.sqrt(max(0, lrv) / n)
        annual = 252 * mu
        ci = [annual - err, annual + err]
    return dict(
        rows=rows, periods=len(diffs), drawdown=worst, excess=excess, annualized_excess=annual, interval=ci
    )
