"""Deterministic, long-only paper policy. All rates are decimals and prices USD."""

import datetime as dt
import math
from statistics import median, mean, variance, stdev

from market import NY, UTC

POLICY = {
    "version": "paper-us-v1",
    "currency": "USD",
    "initial_cash": 100000.0,
    "max_weight": 0.20,
    "max_sector": 0.35,
    "max_exposure": 0.70,
    "max_volatility": 0.18,
    "max_names": 5,
    "weight_step": 0.05,
    "max_participation": 0.01,
    "fee_fixed": 0.50,
    "fee_bps": 1,
    "slippage_bps": 5,
    "risk_aversion": 1.5,
    "benchmark": "SPY",
    "benchmark_return": 0.06,
    "cash_return": 0,
    "horizon_years": 3,
    "risk_free_prior": 0.04,
    "equity_premium_prior": 0.05,
    "debt_rate_prior": 0.055,
    "tax_prior": 0.21,
    "reinvest_prior": 0.25,
    "terminal_prior": 0.025,
    "min_risk_days": 126,
    "max_age_days": 5,
    "review_sessions": 63,
    "objective_formula": "一年期组合预期价格回报 − SPY 收益假设 − 1.5 × 组合年化方差 − 调仓成本/净值",
    "notes": [
        "SPY 的 6% 年收益、4% 美元无风险利率和 5% 股权溢价是预先登记的策略假设。",
        "现金零息，组合与 SPY 都按拆股可比价格计算，不含股息、税或汇兑。",
        "在合格候选的有限权重网格中比较净收益，同分优先低换手。人工批准后才模拟成交。",
    ],
}
ACTION_NAMES = {
    "buy": "买入",
    "increase": "增持",
    "hold": "持有",
    "reduce": "减仓",
    "exit": "清仓",
    "cash": "空仓",
    "defer": "暂缓",
    "rebalance": "再配置",
}


def date_utc(s):
    if not isinstance(s, str):
        return None
    try:
        moment = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            return None
        return moment.astimezone(UTC)
    except ValueError:
        return None


def session_at(day, hour, minute):
    local = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hour, minute), NY)
    return local.astimezone(UTC)


def iso(t):
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def valid(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def clip(x, low, high):
    return max(low, min(high, x))


def bar_map(asset, latest):
    return {
        b[0]: b
        for b in asset.get("bars", [])
        if len(b) >= 5 and b[0] <= latest and all(valid(b[i]) and b[i] > 0 for i in (1, 2, 4))
    }


def returns(bars, days):
    return {d: bars[d][2] / bars[p][2] - 1 for p, d in zip(days, days[1:]) if p in bars and d in bars}


def covariance(a, b):
    ax, bx = mean(a), mean(b)
    return sum((x - ax) * (y - bx) for x, y in zip(a, b)) / (len(a) - 1)


def cost(notional):
    return (
        POLICY["fee_fixed"] + abs(notional) * (POLICY["fee_bps"] + POLICY["slippage_bps"]) / 10000
        if notional
        else 0.0
    )


def dcf(flow, discount, terminal):
    pvs = sum(value / (1 + discount) ** t for t, value in enumerate(flow, 1))
    return pvs + flow[-1] * (1 + terminal) / (discount - terminal) / (1 + discount) ** len(flow)


def estimate_models(rows, beta, quote, price_day, *, growth_shift=0.0, margin_shift=0.0):
    """FCFF from operations and a separate levered cash-flow cross-check."""
    current = rows[-1]
    anchor = rows[-5:]
    timespan = (dt.date.fromisoformat(current["end"]) - dt.date.fromisoformat(anchor[0]["end"])).days / 365.25
    if timespan < 1.8 or any(not valid(y.get("revenue")) or y["revenue"] <= 0 for y in anchor):
        return None
    historical = (current["revenue"] / anchor[0]["revenue"]) ** (1 / timespan) - 1
    yoy = [b["revenue"] / a["revenue"] - 1 for a, b in zip(anchor, anchor[1:]) if b["year"] == a["year"] + 1]
    if not yoy:
        return None
    trailing = rows[-3:]
    if len(trailing) < 3 or any(y["year"] != current["year"] - 2 + i for i, y in enumerate(trailing)):
        return None
    for y in trailing:
        if not all(valid(y.get(k)) for k in ("ebit", "cfo", "capex")) or y["capex"] < 0:
            return None
    if (
        not all(valid(current.get(k)) and current[k] >= 0 for k in ("debt", "cash", "securities", "shares"))
        or current["shares"] <= 0
    ):
        return None
    growth = 0.6 * clip((historical + median(yoy)) / 2, -0.12, 0.30) + 0.4 * POLICY["terminal_prior"]
    margin = median(y["ebit"] / y["revenue"] for y in trailing)
    normalized_cash = median(y["cfo"] - y["capex"] for y in trailing)
    if not 0 < margin < 0.85 or normalized_cash <= 0:
        return None
    # Apply a preregistered forward change to the assumptions only. Historical
    # cash flows and the disclosed balance sheet stay at their original values.
    growth = clip(growth + growth_shift, -0.18, 0.32)
    margin = clip(margin + margin_shift, 0.01, 0.85)
    shares = current["shares"]
    net_cash = current["cash"] + current["securities"] - current["debt"]
    debt_weight = current["debt"] / (current["debt"] + shares * quote)
    equity_rate = POLICY["risk_free_prior"] + clip(beta, 0.5, 2.0) * POLICY["equity_premium_prior"]
    wacc = equity_rate * (1 - debt_weight) + debt_weight * POLICY["debt_rate_prior"] * (
        1 - POLICY["tax_prior"]
    )
    years_to_quote = (dt.date.fromisoformat(price_day) - dt.date.fromisoformat(current["end"])).days / 365.25
    scenarios = []
    for name, dg, dm, dr in [
        ("谨慎", -0.035, -0.02, 0.0125),
        ("基准", 0, 0, 0),
        ("乐观", 0.035, 0.02, -0.0125),
    ]:
        g, op_margin = growth + dg, clip(margin + dm, 0.01, 0.85)
        w, k = max(0.04, wacc + dr), max(0.045, equity_rate + dr)
        terminal = POLICY["terminal_prior"] + dg / 7
        operating = [
            current["revenue"]
            * (1 + g) ** t
            * op_margin
            * (1 - POLICY["tax_prior"])
            * (1 - POLICY["reinvest_prior"])
            for t in range(1, 6)
        ]
        equity_flows = [normalized_cash * (1 + g) ** t for t in range(1, 6)]
        # Roll the operating enterprise first; cash and debt stay at their last disclosed amounts.
        a = (dcf(operating, w, terminal) * (1 + w) ** years_to_quote + net_cash) / shares
        b = dcf(equity_flows, k, terminal) * (1 + k) ** years_to_quote / shares
        scenarios.append({"name": name, "fcff": a, "cashflow": b})
    a, b = scenarios[1]["fcff"], scenarios[1]["cashflow"]
    if min(a, b) <= 0:
        return None
    forecasts = [((fair / quote) ** (1 / POLICY["horizon_years"])) * (1 + growth) - 1 for fair in (a, b)]
    return dict(
        scenarios=scenarios,
        models=[
            {
                "name": "经营 FCFF",
                "price": a,
                "note": "收入与近三年经营利润率，按 WACC 折现，加非经营资产、扣有息债。",
            },
            {
                "name": "股权现金流交叉核验",
                "price": b,
                "note": "近三年 CFO 减资本支出取中位数，以股权成本折现；假设净借款为零。",
            },
        ],
        growth=growth,
        historical_cagr=historical,
        wacc=wacc,
        equity_rate=equity_rate,
        beta=beta,
        margin=margin,
        fair_low=min(v[k] for v in scenarios for k in ("fcff", "cashflow")),
        fair_high=max(v[k] for v in scenarios for k in ("fcff", "cashflow")),
        raw_return=min(forecasts),
        alt_return=mean(forecasts),
        model_returns=forecasts,
        dispersion=max(a, b) / min(a, b) - 1,
    )


def research(bundle, when, correction=0, *, adjustments=None):
    max_day = when.astimezone(NY).date().isoformat()
    benchmark = bar_map(bundle.get("benchmark", {}), max_day)
    days = sorted(d for d in benchmark if session_at(d, 16, 20) <= when)
    if not days:
        return None, [], {}, {}
    day = days[-1]
    days = days[-253:]
    ref_returns = returns(benchmark, days)
    asof = session_at(day, 16, 0)
    disclosure_cutoff = session_at(day, 9, 30)
    result, series = [], {}
    for symbol, asset in sorted(bundle["assets"].items()):
        bars = bar_map(asset, day)
        quote = bars.get(day)
        c = dict(
            symbol=symbol,
            name=asset.get("name") or symbol,
            sector=str(asset.get("sector") or ""),
            status="missing",
            price=quote[1] if quote else None,
            expected_return=None,
            volatility=None,
            beta=None,
            liquidity=None,
            fair_low=None,
            fair_high=None,
            models=[],
            evidence=[],
            challenge=[],
            weight=0,
            source_url=asset.get("source_url"),
            price_url=asset.get("price_url"),
            reason="尚未取得同一交易日的来源",
            dates=dict(
                period_end=None,
                published_at=None,
                valuation_at=iso(asof),
                research_at=iso(when),
                quote_date=day,
                trade_date=None,
            ),
        )
        result.append(c)
        avail = [
            r
            for r in asset.get("years", [])
            if date_utc(r.get("available_at")) is not None
            and date_utc(r["available_at"]) <= disclosure_cutoff
            and r["end"] <= day
        ]
        avail = sorted(avail, key=lambda r: r["end"])
        if avail:
            latest = avail[-1]
            c["dates"].update(period_end=latest["end"], published_at=latest["available_at"])
            c["source_url"] = latest.get("url") or c["source_url"]
            c["evidence"].append(
                f"截至参考收盘已公开 {len(avail)} 期原始年度申报；只使用参考交易日开盘时已经公开的申报。"
            )
        if not quote or not avail:
            c["reason"] = (
                asset.get("financial_status", "本批财报或同日行情不可用")
                if not avail
                else "缺少共同参考日行情"
            )
            continue
        rs = returns(bars, days)
        series[symbol] = rs
        pairs = sorted(rs.keys() & ref_returns.keys())
        dollars = [
            bars[d][1] * bars[d][3] for d in days[-20:] if d in bars and valid(bars[d][3]) and bars[d][3] > 0
        ]
        c["liquidity"] = median(dollars) if len(dollars) >= 16 else None
        if len(pairs) < POLICY["min_risk_days"] or len(pairs) < 0.9 * (len(days) - 1):
            c["reason"] = "缺少足够的连续共同交易日来计算风险"
            continue
        stock = [rs[d] for d in pairs]
        bench = [ref_returns[d] for d in pairs]
        variance_b = variance(bench)
        if variance_b <= 0:
            c["reason"] = "基准收益方差不可用"
            continue
        beta = covariance(stock, bench) / variance_b
        c.update(volatility=stdev(stock) * math.sqrt(252), beta=beta, risk_days=len(pairs))
        filing_lag = (dt.date.fromisoformat(day) - dt.date.fromisoformat(avail[-1]["end"])).days
        if (
            asset.get("stale")
            or filing_lag > 460
            or (when.astimezone(NY).date() - dt.date.fromisoformat(day)).days > 5
        ):
            c["status"], c["reason"] = "stale", "行情或财务资料已过期，保留既有观察"
            continue
        if not c["sector"] or c["sector"].lower() in ("unknown", "n/a", "其他/未知", "行业未识别"):
            c["reason"] = "行业归属缺失，无法检验集中度"
            continue
        if str(asset.get("sic", ""))[:2] in {str(i) for i in range(60, 68)}:
            c["reason"] = "金融与地产投资机构的资产及杠杆口径不适用通用经营 FCFF"
            continue
        if asset.get("excluded_reason"):
            c["reason"] = asset["excluded_reason"]
            continue
        # Reported shares belong to their original fiscal date. Harmonize only
        # corporate actions actually effective before today's reference close.
        latest = avail[-1]
        if latest["end"] < min(bars):
            c["reason"] = "财年末至参考日的拆股记录覆盖不足"
            continue
        split_factor = math.prod(b[4] for d, b in bars.items() if latest["end"] < d <= day)
        latest_shares = latest.get("shares")
        model_rows = avail[:-1] + [
            {**latest, "shares": latest_shares * split_factor if valid(latest_shares) else None}
        ]
        change = (adjustments or {}).get(symbol, {})
        model = estimate_models(model_rows, beta, quote[1], day, **change)
        if not model:
            c["reason"] = "同口径财务输入不足、盈利不稳定或模型不适用"
            continue
        c.update(model)
        c["expected_return"] = c["raw_return"] + correction
        c["evidence"] += [
            "SEC 年度申报为财务依据；行情服务为单一日线来源，同一备案的镜像不额外增加证据权重。",
            f"本批采用 {len(pairs)} 个共同日收益计算波动与 beta。前瞻预测边际价值按同一批未来结果检验。",
        ]
        c["challenge"] = [
            "市场可能计入尚未反映在历史营收里的业务增长、利润率或资本效率变化。",
            "模型可能误估营运所需现金、再投资、股权激励或现金流稳定性。两种方法共享部分增长假设。",
            "从期末滚动至参考收盘，假设期间无净分派；现金、债务和股数采用最后披露口径。",
        ]
        if c["dispersion"] > 1.0 or abs(c["expected_return"]) > 0.60:
            c["status"], c["reason"] = "challenge", "两种模型分歧或价格偏差过大，先复核模型与市场两种解释"
        elif c["liquidity"] is None or c["liquidity"] < 2000000:
            c["status"], c["reason"] = "illiquid", "成交额或流动性证据不足"
        elif c["expected_return"] <= POLICY["benchmark_return"]:
            c["status"], c["reason"] = "below_hurdle", "模型年收益未超过预先登记的 SPY 机会成本"
        else:
            c["status"], c["reason"] = "eligible", "通过资料、模型一致性、机会成本与流动性检查"
    return day, result, series, ref_returns


def allocation(candidates, series, book, *, horizon=1.0, benchmark=None, fixed_targets=None):
    """Enumerate feasible integer-share targets on a bounded policy grid."""
    cash, equity = book["cash"], book["equity"]
    benchmark = POLICY["benchmark_return"] if benchmark is None else benchmark
    holdings = {p["symbol"]: p["quantity"] for p in book["positions"]}
    by = {c["symbol"]: c for c in candidates}
    if (
        not valid(equity)
        or equity <= 0
        or any(
            s not in by
            or not valid(by[s].get("price"))
            or by[s]["price"] <= 0
            or not by[s].get("sector")
            or (fixed_targets is None and by[s]["status"] in ("missing", "stale", "challenge", "illiquid"))
            for s in holdings
        )
    ):
        return None, "持仓资料未通过独立检查，暂停全组合调仓"
    if any(o["status"] == "pending" for o in book["orders"]):
        return None, "已有批准的模拟委托等待下一个完整交易日收盘"
    eligible = sorted(
        (c for c in candidates if c["status"] == "eligible"),
        key=lambda c: (-c["expected_return"], c["symbol"]),
    )
    # Cap exact search breadth; all researched alternatives remain visible.
    selected = eligible[:6] if fixed_targets is None else []
    syms = sorted(set(c["symbol"] for c in selected) | set(holdings))
    missing = [s for s in syms if not series.get(s)]
    if missing:
        return None, "缺少持仓或候选的可比风险序列"
    dates = sorted(set.intersection(*(set(series[s]) for s in syms))) if syms else []
    if syms and len(dates) < POLICY["min_risk_days"]:
        return None, "组合共同交易日不足，无法估计协方差"
    cov = {
        (a, b): 252 * covariance([series[a][d] for d in dates], [series[b][d] for d in dates])
        for i, a in enumerate(syms)
        for b in syms[i:]
    }
    price = {s: by[s]["price"] for s in syms}
    choices = {c["symbol"] for c in selected}
    reserve = (
        equity * 2 * (POLICY["fee_bps"] + POLICY["slippage_bps"]) / 10000
        + 2 * POLICY["max_names"] * POLICY["fee_fixed"]
    )
    best = None

    def score(qtys):
        nonlocal best
        weights = {s: q * price[s] / equity for s, q in qtys.items() if q}
        sectors = {}
        for s, w in weights.items():
            sec = by[s]["sector"]
            sectors[sec] = sectors.get(sec, 0) + w
        if (
            len(weights) > POLICY["max_names"]
            or max(weights.values(), default=0) > POLICY["max_weight"] + 1e-10
            or max(sectors.values(), default=0) > POLICY["max_sector"] + 1e-10
            or sum(weights.values()) > POLICY["max_exposure"] + 1e-10
        ):
            return
        var = sum(
            (1 if s == t else 2) * w * weights[t] * cov[(s, t)]
            for s, w in weights.items()
            for t in weights
            if t >= s
        )
        vol = math.sqrt(max(0, var))
        if vol > POLICY["max_volatility"]:
            return
        changes = {s: (qtys.get(s, 0) - holdings.get(s, 0)) * price[s] for s in syms}
        if any(
            abs(n) > POLICY["max_participation"] * (by[s]["liquidity"] or 0) for s, n in changes.items() if n
        ):
            return
        costs = sum(cost(d) for d in changes.values())
        if sum(changes.values()) + costs > cash + 1e-7:
            return
        turnover = sum(abs(d) for d in changes.values()) / equity
        er = sum(by[s]["expected_return"] * w for s, w in weights.items()) if fixed_targets is None else None
        obj = (
            er - benchmark - POLICY["risk_aversion"] * var * horizon - costs / equity
            if er is not None
            else None
        )
        if best is None or (round(obj, 12), -turnover) > (
            round(best[1]["objective"], 12),
            -best[1]["turnover"],
        ):
            best = (
                dict(qtys),
                dict(
                    volatility=vol,
                    turnover=turnover,
                    cost=costs,
                    cost_ratio=costs / equity,
                    benchmark_return=benchmark,
                    expected_return=er,
                    objective=obj,
                    exposure=sum(weights.values()),
                    covariance_days=len(dates),
                    considered=len(choices),
                    covariance={
                        "|".join((a, b)): value
                        for (a, b), value in cov.items()
                        if a in weights and b in weights
                    },
                ),
            )

    def enumerate_grid(i, qtys, exposure, groups, n):
        if i == len(syms):
            score(qtys)
            return
        s = syms[i]
        sector = by[s]["sector"]
        amounts = {0}
        if s in choices:
            amounts.update(
                max(0, math.floor((equity - reserve) * (w * POLICY["weight_step"]) / price[s]))
                for w in range(1, 1 + round(POLICY["max_weight"] / POLICY["weight_step"]))
            )
        if s in holdings and by[s]["status"] == "eligible":
            amounts.add(holdings[s])
        if fixed_targets is not None:
            amounts = {fixed_targets[s]}
        for q in sorted(amounts):
            w = q * price[s] / equity
            if (
                exposure + w > POLICY["max_exposure"] + 1e-10
                or groups.get(sector, 0) + w > POLICY["max_sector"] + 1e-10
                or n + bool(q) > POLICY["max_names"]
            ):
                continue
            qtys[s] = q
            enumerate_grid(
                i + 1, qtys, exposure + w, {**groups, sector: groups.get(sector, 0) + w}, n + bool(q)
            )
        qtys.pop(s, None)

    enumerate_grid(0, {}, 0, {}, 0)
    return (best, "") if best else (None, "当前风险、现金和流动性约束下未找到可执行目标")


def classify(old, new):
    if abs(old - new) < 1e-8:
        return "hold"
    if not new:
        return "exit"
    if not old:
        return "buy"
    return "increase" if new > old else "reduce"
