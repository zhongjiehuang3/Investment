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
    # A split applies after the previous fill date through the current fill or closing date.
    cash_usd, shares = st.CAPITAL, 0.0
    trades = db.execute(
        "SELECT * FROM trades WHERE status='filled' AND substr(executed_at,1,10)<=? ORDER BY executed_at,rowid",
        (closing_day,),
    ).fetchall()
    last = None
    for trade in trades:
        day = trade["executed_at"][:10]
        if last is not None:
            for row in db.execute(
                "SELECT split FROM bars WHERE symbol='AAPL' AND date>? AND date<=? AND split!=1",
                (last, day),
            ):
                shares *= row[0]
        if trade["side"] == "buy":
            signed_shares = trade["quantity"]
        else:
            signed_shares = -trade["quantity"]
        cash_usd -= signed_shares * trade["price"] + trade["fee"]
        shares += signed_shares
        last = day
    if last:
        for r in db.execute(
            "SELECT split FROM bars WHERE symbol='AAPL' AND date>? AND date<=? AND split!=1",
            (last, closing_day),
        ):
            shares *= r[0]
    return cash_usd, shares


def settle(db):
    # Pending orders in the legacy book use the close. Strategy orders have a separate ledger.
    orders = db.execute(
        "SELECT * FROM trades WHERE status='pending' ORDER BY requested_at,rowid"
    ).fetchall()
    for order in orders:
        for row in common(db, order["requested_at"][:10]):
            day = row["date"]
            if moment(day, 9, 30) <= order["requested_at"]:
                continue
            cash_usd, shares_held = holding(db, day)
            notional_usd = order["quantity"] * row["price"]
            reason = ""
            if order["side"] == "buy" and notional_usd + order["fee"] > cash_usd + 1e-8:
                reason = "成交日可用现金不足"
            if order["side"] == "sell" and (
                order["quantity"] > shares_held + 1e-8 or cash_usd + notional_usd < order["fee"]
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
    aapl, spy = marks.get("AAPL"), marks.get("SPY")
    inception = st.meta(db, "inception")
    history = []
    history_rows = common(db, inception[:10])
    cash_usd, shares = st.CAPITAL, 0.0
    peak_usd, max_drawdown, starting_spy = cash_usd, 0.0, None
    filled = {}
    for trade in db.execute(
        "SELECT * FROM trades WHERE status='filled' ORDER BY executed_at,rowid"
    ):
        filled.setdefault(trade["executed_at"][:10], []).append(trade)
    for r in history_rows:
        if moment(r["date"], 9, 30) <= inception:
            continue
        shares *= r["split"]
        for trade in filled.get(r["date"], []):
            if trade["side"] == "buy":
                signed_shares = trade["quantity"]
            else:
                signed_shares = -trade["quantity"]
            shares += signed_shares
            cash_usd -= trade["price"] * signed_shares + trade["fee"]
        equity_usd = cash_usd + shares * r["price"]
        if starting_spy is None:
            starting_spy = r["benchmark"]
        peak_usd = max(peak_usd, equity_usd)
        drawdown = equity_usd / peak_usd - 1
        max_drawdown = min(max_drawdown, drawdown)
        history.append(
            dict(
                date=r["date"],
                equity=equity_usd,
                return_pct=equity_usd / st.CAPITAL - 1,
                drawdown=drawdown,
                benchmark_return=r["benchmark"] / starting_spy - 1,
            )
        )
    if shares == 0:
        equity_usd = cash_usd
    elif aapl:
        equity_usd = cash_usd + shares * aapl["price"]
    else:
        equity_usd = None
    positions = []
    if shares:
        positions.append(
            dict(
                symbol="AAPL",
                quantity=shares,
                price=aapl["price"] if aapl else None,
                date=aapl["date"] if aapl else None,
                market_value=shares * aapl["price"] if aapl else None,
                weight=shares * aapl["price"] / equity_usd if equity_usd else None,
            )
        )
    return dict(
        initial_cash=st.CAPITAL,
        cash=cash_usd,
        equity=equity_usd,
        profit=equity_usd - st.CAPITAL if equity_usd is not None else None,
        return_pct=equity_usd / st.CAPITAL - 1 if equity_usd is not None else None,
        max_drawdown=max_drawdown if history else None,
        positions=positions,
        history=history,
        quote=aapl,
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
    capital_usd = number(data.get("capital"), "起始资金", 1, 1e10)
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
    initial_aapl, initial_spy = rows[0]["adjusted"], rows[0]["benchmark"]
    history, peak_usd, max_drawdown = [], capital_usd, 0
    for row in rows:
        price_return = row["adjusted"] / initial_aapl - 1
        equity_usd = capital_usd * (1 + price_return)
        peak_usd = max(peak_usd, equity_usd)
        drawdown = equity_usd / peak_usd - 1
        max_drawdown = min(max_drawdown, drawdown)
        history.append(
            dict(
                date=row["date"],
                equity=equity_usd,
                return_pct=price_return,
                drawdown=drawdown,
                benchmark_return=row["benchmark"] / initial_spy - 1,
            )
        )
    return dict(
        start=rows[0]["date"],
        end=rows[-1]["date"],
        capital=capital_usd,
        return_pct=price_return,
        max_drawdown=max_drawdown,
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
