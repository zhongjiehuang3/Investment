"""Shared production and historical-replay policy for a supervised USD paper account."""

import math

import adaptive_learning as adaptive
import evidence_policy as evidence
import strategy_engine as engine

FRACTION = 63 / 252
BENCH63 = math.expm1(FRACTION * math.log1p(engine.POLICY["benchmark_return"]))
POLICY = {
    **engine.POLICY,
    "version": "paper-us-v2.2",
    "benchmark_return": BENCH63,
    "benchmark_annual_prior": 0.06,
    "period_sessions": 63,
    "probability_threshold": 0.5,
    "label_cost": 0.0013,
    "objective_formula": "63 日组合预期价格回报 − 同期 SPY 回报假设 − 1.5 × 63 日组合方差 − 本次调仓费用占净值",
    "notes": [
        "五年现金流估值与三年收敛假设产生输入分数。把年化分数按 63/252 年复利换算，再减同期间 SPY 先验。估值区间为条件情景。",
        "概率目标为发布后下一共同开盘到第 63 个交易日收盘，股票超 SPY 价格回报大于 13 基点。这个比例按一万美元标准往返成本登记。",
        "只有时间隔离验证通过的校准分布才能用于增仓。分布的平均毛超额加同期基准先验用于仓位，实际调仓费用按金额另计。",
        "股票与基准均以美元拆股可比价格衡量，现金零息，不含股息。年化风险上限 18%，优化时按 63/252 换算方差。",
        "非杠杆模拟账户；人工批准后才进入下一可执行开盘。未核验的信息保留为研究线索。",
    ],
}


def anchor_score(raw_annual):
    return (
        math.expm1(FRACTION * math.log1p(raw_annual)) - BENCH63
        if engine.valid(raw_annual) and raw_annual > -1
        else None
    )


def research(bundle, when, calibration, *, use_evidence=True, use_learning=True):
    collected = engine.date_utc(bundle.get("collected_at"))
    if collected is None or collected > when:
        return None, [], {}, {}
    baseline = engine.research(bundle, when)
    controls = calibration.get("operating_control", {})
    chains = {s: evidence.decision_chain(bundle, s, when, controls) for s in bundle["assets"]}
    changes = {
        s: dict(growth_shift=h["growth_shift"], margin_shift=h["margin_shift"])
        for s, h in chains.items()
        if use_evidence and h["state"] == "applied"
    }
    day, candidates, series, benchmark = (
        engine.research(bundle, when, adjustments=changes) if changes else baseline
    )
    original = {c["symbol"]: c for c in baseline[1]}
    for c in candidates:
        s = c["symbol"]
        before = original[s]
        original_status = c["status"]
        h = chains[s]
        score = (
            None
            if h["state"] in ("awaiting_filing", "notice_coverage_missing", "conflict")
            else anchor_score(c.get("raw_return"))
        )
        c.update(
            as_of=day,
            forecast63=score,
            baseline_score63=anchor_score(before.get("raw_return")),
            expected_return=None,
            anchor_annual=c.get("raw_return"),
            chain=h,
            policy_version=POLICY["version"],
            baseline_values=[x["price"] for x in before.get("models", [])],
            baseline_growth=before.get("growth"),
            baseline_margin=before.get("margin"),
            evidence_enabled=use_evidence,
        )
        p = adaptive.predict(calibration if use_learning else {}, score)
        c["probability_forecast"] = p
        c["model_input_status"] = original_status
        if (
            use_evidence
            and h["state"] == "applied"
            and h["severity"] == "invalidation"
            and not bundle["assets"][s].get("stale")
            and c.get("price")
            and c.get("sector")
            and engine.valid(c.get("liquidity"))
            and c["liquidity"] >= 2_000_000
            and c.get("risk_days", 0) >= POLICY["min_risk_days"]
        ):
            c.update(
                status="risk_exit",
                reason="已核验的营收收缩及利润率恶化同时越过风险线，已有仓位进入退出审批。",
            )
        elif original_status in ("stale", "missing", "illiquid", "challenge"):
            continue
        elif h["state"] in (
            "insufficient",
            "conflict",
            "expired",
            "quarantined",
            "awaiting_filing",
            "notice_coverage_missing",
        ):
            c.update(status="review", reason=h["reason"])
        elif (
            not p["calibrated"]
            or not engine.valid(p.get("expected_excess63"))
            or not engine.valid(p.get("lower"))
        ):
            c.update(status="abstain", reason="63 日超额胜率或收益幅度缺少独立到期验证，暂缓仓位判断。")
        else:
            er = p["expected_excess63"] + BENCH63
            c["expected_return"] = er
            if p["lower"] > POLICY["probability_threshold"] and p["expected_excess63"] > POLICY["label_cost"]:
                c.update(
                    status="eligible", reason="证据通过复核，胜率区间下界超过一半，预期超额覆盖标准往返成本。"
                )
            elif engine.valid(p.get("upper")) and p["upper"] < 0.5 and p["expected_excess63"] < 0:
                c.update(status="below_hurdle", reason="同样本的已校准胜率和收益幅度均指向落后基准。")
            else:
                c.update(status="abstain", reason="胜率区间或预期净超额未跨过仓位门槛；保留现有判断。")
    return day, candidates, series, benchmark


def allocate(candidates, series, ledger):
    if any(o["status"] == "pending" for o in ledger["orders"]):
        return None, "已有经批准的委托，等待下一执行期开盘价格核验。"
    by = {c["symbol"]: c for c in candidates}
    held = {p["symbol"] for p in ledger["positions"]}
    exits = {s for s in held if by.get(s, {}).get("status") == "risk_exit"}
    if exits:
        # A verified risk exit fixes every other share count. There is no new
        # risk budget and no need to impute an expected return for a held name.
        fixed = {p["symbol"]: (0 if p["symbol"] in exits else p["quantity"]) for p in ledger["positions"]}
        return engine.allocation(
            candidates, series, ledger, horizon=FRACTION, benchmark=BENCH63, fixed_targets=fixed
        )
    if any(s not in by or by[s]["status"] not in ("eligible", "below_hurdle", "risk_exit") for s in held):
        return None, "持仓资料、概率或收益幅度未通过验证，保留仓位并请求复核。"
    # Risk exits have a forced target of zero, so they contribute no unknown
    # return to any feasible portfolio. Ordinary holdings require calibrated inputs.
    if not held and not any(c["status"] in ("eligible", "below_hurdle") for c in candidates):
        return None, "当前没有具备可验证仓位依据的候选；维持现金并继续冻结前瞻观察。"
    return engine.allocation(candidates, series, ledger, horizon=FRACTION, benchmark=BENCH63)
