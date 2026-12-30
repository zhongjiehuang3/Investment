import datetime as dt

from finance import Invalid, number
import market
import storage as st


def quotes(db, at=None):
    day = db.execute("""SELECT max(a.date) FROM bars a JOIN bars b ON a.date=b.date
                        WHERE a.symbol='AAPL' AND b.symbol='SPY'""").fetchone()[0]
    if not day:
        return {}
    utc = at or dt.datetime.now(market.UTC)
    retrieved = st.meta(db, "market_checked")
    return {
        r["symbol"]: dict(
            id=f"{r['symbol']}:{day}:{r['price']:.5f}",
            symbol=r["symbol"],
            date=day,
            price=r["price"],
            currency="USD",
            source_url=market.PUBLIC[r["symbol"]],
            retrieved_at=retrieved,
            stale=(utc.astimezone(market.NY).date() - dt.date.fromisoformat(day)).days > 5,
        )
        for r in db.execute("SELECT * FROM bars WHERE date=?", (day,))
    }


def common(db, start, end="9999-12-31"):
    return db.execute(
        """SELECT a.date,a.price,a.adjusted,a.split,b.adjusted AS benchmark FROM bars a
        JOIN bars b ON a.date=b.date AND b.symbol='SPY' WHERE a.symbol='AAPL' AND a.date>=? AND a.date<=? ORDER BY a.date""",
        (start, end),
    ).fetchall()


def moment(day, hour, minute):
    return (
        dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour, minute), market.NY)
        .astimezone(market.UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def holding(db, closing_day):
    cash, shares = st.CAPITAL, 0.0
    trades = db.execute(
        "SELECT * FROM trades WHERE status='filled' AND substr(executed_at,1,10)<=? ORDER BY executed_at,rowid",
        (closing_day,),
    ).fetchall()
    last = None
    for t in trades:
        day = t["executed_at"][:10]
        if last is not None:
            for row in db.execute(
                "SELECT split FROM bars WHERE symbol='AAPL' AND date>? AND date<=? AND split!=1",
                (last, day),
            ):
                shares *= row[0]
        if t["side"] == "buy":
            qty = t["quantity"]
        else:
            qty = -t["quantity"]
        cash -= qty * t["price"] + t["fee"]
        shares += qty
        last = day
    if last:
        for r in db.execute(
            "SELECT split FROM bars WHERE symbol='AAPL' AND date>? AND date<=? AND split!=1",
            (last, closing_day),
        ):
            shares *= r[0]
    return cash, shares


def settle(db):
    orders = db.execute(
        "SELECT * FROM trades WHERE status='pending' ORDER BY requested_at,rowid"
    ).fetchall()
    for order in orders:
        for row in common(db, order["requested_at"][:10]):
            day = row["date"]
            if moment(day, 9, 30) <= order["requested_at"]:
                continue
            cash, qty = holding(db, day)
            notional = order["quantity"] * row["price"]
            reason = ""
            if order["side"] == "buy" and notional + order["fee"] > cash + 1e-8:
                reason = "成交日可用现金不足"
            if order["side"] == "sell" and (
                order["quantity"] > qty + 1e-8 or cash + notional < order["fee"]
            ):
                reason = "成交日持仓或可用现金不足"
            if reason:
                db.execute(
                    "UPDATE trades SET status='rejected',reason=? WHERE id=?", (reason, order["id"])
                )
            else:
                # 16:20 is the conservative accounting timestamp, including early closes.
                db.execute(
                    "UPDATE trades SET status='filled',price=?,executed_at=?,reason=? WHERE id=?",
                    (
                        row["price"],
                        moment(day, 16, 20),
                        "采用下一完整共同交易日的已披露收盘价",
                        order["id"],
                    ),
                )
            break


def portfolio(db):
    marks = quotes(db)
    a, spy = marks.get("AAPL"), marks.get("SPY")
    inception = st.meta(db, "inception")
    history = []
    history_rows = common(db, inception[:10])
    cash, shares = st.CAPITAL, 0.0
    peak, worst, starting_spy = cash, 0.0, None
    filled = {}
    for t in db.execute("SELECT * FROM trades WHERE status='filled' ORDER BY executed_at,rowid"):
        filled.setdefault(t["executed_at"][:10], []).append(t)
    for r in history_rows:
        if moment(r["date"], 9, 30) <= inception:
            continue
        shares *= r["split"]
        for t in filled.get(r["date"], []):
            if t["side"] == "buy":
                qty = t["quantity"]
            else:
                qty = -t["quantity"]
            shares += qty
            cash -= t["price"] * qty + t["fee"]
        equity = cash + shares * r["price"]
        if starting_spy is None:
            starting_spy = r["benchmark"]
        peak = max(peak, equity)
        draw = equity / peak - 1
        worst = min(worst, draw)
        history.append(
            dict(
                date=r["date"],
                equity=equity,
                return_pct=equity / st.CAPITAL - 1,
                drawdown=draw,
                benchmark_return=r["benchmark"] / starting_spy - 1,
            )
        )
    if shares == 0:
        equity = cash
    elif a:
        equity = cash + shares * a["price"]
    else:
        equity = None
    positions = []
    if shares:
        positions.append(
            dict(
                symbol="AAPL",
                quantity=shares,
                price=a["price"] if a else None,
                date=a["date"] if a else None,
                market_value=shares * a["price"] if a else None,
                weight=shares * a["price"] / equity if equity else None,
            )
        )
    return dict(
        initial_cash=st.CAPITAL,
        cash=cash,
        equity=equity,
        profit=equity - st.CAPITAL if equity is not None else None,
        return_pct=equity / st.CAPITAL - 1 if equity is not None else None,
        max_drawdown=worst if history else None,
        positions=positions,
        history=history,
        quote=a,
        benchmark=dict(
            symbol="SPY",
            quote=spy,
            source_url=market.PUBLIC["SPY"],
            return_pct=history[-1]["benchmark_return"] if history else None,
        ),
        inception=inception,
        policy=market.POLICY,
        trades=[
            dict(r)
            for r in db.execute(
                "SELECT id,side,quantity,fee,snapshot_id,status,requested_at,executed_at,price,reason FROM trades ORDER BY rowid DESC"
            )
        ],
        reviews=[dict(r) for r in db.execute("SELECT * FROM reviews ORDER BY rowid DESC")],
    )


def backtest(db, data):
    try:
        start, end = (dt.date.fromisoformat(data[k]).isoformat() for k in ("start", "end"))
    except (ValueError, TypeError, KeyError):
        raise Invalid("请使用有效起止日期")
    capital = number(data.get("capital"), "起始资金", 1, 1e10)
    last = quotes(db).get("AAPL")
    first = db.execute(
        "SELECT min(a.date) FROM bars a JOIN bars b ON b.symbol='SPY' AND b.date=a.date WHERE a.symbol='AAPL'"
    ).fetchone()[0]
    if not last or not first or start < first or end > last["date"] or start >= end:
        raise Invalid(
            f"可用共同交易日为 {first or '—'} 至 {last['date'] if last else '—'}，请在范围内选择"
        )
    rows = common(db, start, end)
    if len(rows) < 2:
        raise Invalid("所选期间至少需要两个共同交易日")
    first_a, first_b = rows[0]["adjusted"], rows[0]["benchmark"]
    history, peak, worst = [], capital, 0
    for row in rows:
        ret = row["adjusted"] / first_a - 1
        eq = capital * (1 + ret)
        peak = max(peak, eq)
        draw = eq / peak - 1
        worst = min(worst, draw)
        history.append(
            dict(
                date=row["date"],
                equity=eq,
                return_pct=ret,
                drawdown=draw,
                benchmark_return=row["benchmark"] / first_b - 1,
            )
        )
    return dict(
        start=rows[0]["date"],
        end=rows[-1]["date"],
        capital=capital,
        return_pct=ret,
        max_drawdown=worst,
        benchmark_return=history[-1]["benchmark_return"],
        history=history,
        source_url=market.PUBLIC["AAPL"],
        benchmark_source_url=market.PUBLIC["SPY"],
        policy="同一首末共同交易日收盘，按初始资金全部持有 AAPL，与持有 SPY 比较。拆股调整，不含股息、费用、汇兑、税和利息，允许小数股。研究快照不参与历史回测。",
    )


def observations(archived, current, created_at):
    """Compare frozen forecast rules with later disclosures, independently of returns."""
    old = archived["company"]
    original = {r["year"]: r for r in old["years"]}
    observed = {r["year"]: r for r in current["years"]}
    rows = []
    for h in old["hypotheses"]:
        rule = h.get("forecast") or {}
        key = rule.get("metric")
        definition = old["definitions"].get(key, {})
        if key:
            base_year = rule.get("base_year", old["years"][-1]["year"])
        else:
            base_year = None
        base = original.get(base_year, {})
        base_value = base.get("values", {}).get(key)
        base_source = old["sources"].get(base.get("source_id"), {})
        base_url = base.get("provenance", {}).get(key, {}).get("url") or base_source.get("url")
        year = rule.get("target_year")
        actual = observed.get(year, {})
        source = current["sources"].get(actual.get("source_id"), {})
        value = actual.get("values", {}).get(key)
        url = actual.get("provenance", {}).get(key, {}).get("url") or source.get("url")
        signal, expectation = "", h["indicator"]
        comparison = rule.get("comparison")
        if comparison == "gt_prior":
            expectation = f"高于 FY{base_year} 同口径金额"
            threshold = base_value
        else:
            threshold = rule.get("threshold")
            if comparison == "gt" and threshold is not None:
                expectation = f"高于 {threshold:g} {definition.get('unit', '')}"
        if not key or not isinstance(year, int):
            status = "qualitative"
            signal = "依据后续经营资料人工核对"
        elif not actual:
            if year > max(observed):
                status = "pending"
            else:
                status = "missing"
            if status == "pending":
                signal = "等待目标财年披露"
            else:
                signal = "当前已核验资料缺少目标财年"
        elif value is None or threshold is None:
            status, signal = "missing", "缺少同口径数值"
        elif not source.get("filed_at") or source["filed_at"] <= created_at[:10]:
            status, signal = "known", "无法确认是快照保存后首次披露"
        else:
            status = "observed"
            if value > threshold:
                signal = "披露数值高于约定阈值"
            else:
                signal = "披露数值未高于约定阈值"
        rows.append(
            dict(
                hypothesis_id=h["id"],
                title=h["title"],
                indicator=h["indicator"],
                deadline=h["deadline"],
                metric=definition.get("label"),
                unit=definition.get("unit"),
                base_year=base_year,
                base_value=base_value,
                base_url=base_url,
                target_year=year,
                target_value=value,
                target_url=url,
                expectation=expectation,
                status=status,
                signal=signal,
            )
        )
    return rows
