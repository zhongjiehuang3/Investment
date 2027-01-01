"""Five-year operating FCFF model. Amounts in USD millions, shares in millions."""

import math


class Invalid(ValueError):
    pass


BOUNDS = {
    "growth": (-0.30, 0.50),
    "margin": (0.01, 0.8),
    "tax": (0, 0.6),
    "reinvest": (0, 0.95),
    "wacc": (0.015, 0.35),
    "terminal": (-0.05, 0.10),
}


def number(value, label, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise Invalid(f"{label} 需要有效数字")
    if (low is not None and value < low) or (high is not None and value > high):
        raise Invalid(f"{label} 超出允许范围")
    return float(value)


def basis_for(company):
    row = company["years"][-1]
    keys = ("revenue", "operating_income", "cash", "marketable_securities", "debt", "shares")
    return {"year": row["year"], **{k: row["values"].get(k) for k in keys}}


def project(basis, x):
    # The worksheet uses USD millions for amounts and millions for share counts.
    # Dividing equity by shares gives USD per share without another scale factor.
    if any(
        basis[k] is None for k in ("revenue", "cash", "marketable_securities", "debt", "shares")
    ):
        return None
    if basis["revenue"] <= 0 or basis["shares"] <= 0 or x["wacc"] <= x["terminal"]:
        return None
    flows = []
    revenue = basis["revenue"]
    for year_offset in range(1, 6):
        revenue *= 1 + x["growth"]
        nopat = revenue * x["margin"] * (1 - x["tax"])
        invested = nopat * x["reinvest"]
        fcff = nopat - invested
        flows.append(
            dict(
                year=basis["year"] + year_offset,
                revenue=revenue,
                nopat=nopat,
                reinvestment=invested,
                fcff=fcff,
                pv=fcff / (1 + x["wacc"]) ** year_offset,
            )
        )
    # The steady-state reinvestment share is explicitly held constant.
    terminal = flows[-1]["fcff"] * (1 + x["terminal"]) / (x["wacc"] - x["terminal"])
    pv_terminal = terminal / (1 + x["wacc"]) ** 5
    pv_explicit = sum(f["pv"] for f in flows)
    enterprise_value = pv_explicit + pv_terminal
    equity_value = enterprise_value + basis["cash"] + basis["marketable_securities"] - basis["debt"]
    return dict(
        price=equity_value / basis["shares"],
        enterprise=enterprise_value,
        equity=equity_value,
        pv_explicit=pv_explicit,
        pv_terminal=pv_terminal,
        cash=basis["cash"],
        securities=basis["marketable_securities"],
        debt=basis["debt"],
        flows=flows,
        terminal_share=pv_terminal / enterprise_value if enterprise_value else None,
    )


def solve_price(basis, inputs, key, target):
    if target is None or inputs["margin"] is None or not project(basis, inputs):
        return None
    low, high = BOUNDS[key]
    increasing = key == "growth"
    if key == "wacc":
        low = max(low, inputs["terminal"] + 0.000001)

    def price(x):
        return project(basis, {**inputs, key: x})["price"]

    left, right = price(low), price(high)
    if not min(left, right) <= target <= max(left, right):
        return None
    for _ in range(55):
        mid = (low + high) / 2
        if (price(mid) < target) == increasing:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def challenge(company, basis, inputs, reference_date, research_at):
    years = company["years"]
    first, last = years[0], years[-1]
    source = company["sources"].get(last.get("source_id"), {})
    audited = source.get("accession") == "0000320193-26-000026"
    count = last["year"] - first["year"]
    first_rev = first["values"].get("revenue")
    last_rev = last["values"].get("revenue")
    cagr = (
        (last_rev / first_rev) ** (1 / count) - 1 if first_rev and last_rev and count > 0 else None
    )
    history = []
    for previous, current in zip(years, years[1:]):
        a, b = previous["values"].get("revenue"), current["values"].get("revenue")
        if current["year"] == previous["year"] + 1:
            history.append(
                dict(year=current["year"], growth=b / a - 1 if a and b is not None else None)
            )
    target = inputs["reference_price"]

    def variations(key, label, delta):
        values = sorted(
            {
                max(BOUNDS[key][0], min(BOUNDS[key][1], round(inputs[key] + d, 8)))
                for d in (-delta, 0, delta)
            }
        )
        return [
            {label: x, "growth": solve_price(basis, {**inputs, key: x}, "growth", target)}
            for x in values
        ]

    return dict(
        history_cagr=cagr,
        history_start=first["year"],
        history_end=last["year"],
        annual_growth=history,
        assumption_growth=inputs["growth"],
        assumption_discount=inputs["wacc"],
        implied_discount_at_growth=solve_price(basis, inputs, "wacc", target),
        implied_by_discount=variations("wacc", "discount", 0.01),
        implied_by_margin=variations("margin", "margin", 0.025)
        if inputs["margin"] is not None
        else [],
        period_end=last.get("end"),
        filed_at=last.get("filed_at"),
        source_url=source.get("url"),
        reference_date=reference_date,
        research_at=research_at,
        earnings_at="2026-11-02T21:30Z" if audited else None,
        filing_accepted_at="2026-11-03T13:05:15Z" if audited else None,
        earnings_source="https://www.apple.com/newsroom/2026/11/apple-reports-fourth-quarter-results/"
        if audited
        else None,
        filing_source="https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/0000320193-26-000026-index.htm"
        if audited
        else None,
    )


def valuation(company, inputs=None, reference=None, reference_date=None, research_at=None):
    basis = basis_for(company)
    observed_margin = (
        basis["operating_income"] / basis["revenue"]
        if basis["operating_income"] is not None and basis["revenue"]
        else None
    )
    base = dict(
        growth=0.06,
        margin=observed_margin,
        tax=0.20,
        reinvest=0.22,
        wacc=0.09,
        terminal=0.025,
        reference_price=reference,
    )
    if (inputs is not None and not isinstance(inputs, dict)) or set(inputs or {}) - base.keys():
        raise Invalid("估值参数名称无效")
    base.update(inputs or {})
    for k, (lo, hi) in BOUNDS.items():
        if k == "margin" and base[k] is None:
            continue
        base[k] = number(base[k], k, lo, hi)
    if base["reference_price"] is not None:
        base["reference_price"] = number(base["reference_price"], "参考价", 0.0001, 1000000)
    if base["terminal"] >= base["wacc"]:
        raise Invalid("永续增长率必须低于折现率")
    conditions = challenge(
        company,
        basis,
        base,
        reference_date if base["reference_price"] == reference else None,
        research_at,
    )
    limitation = "模型以美元名义 FCFF 按 WACC 折现，按年末股数分摊。全额加回现金与有价证券，未拆分营运必需现金，未单列租赁、税务及将来回购摊薄。永续期沿用第 5 年利润率及再投资率。折现基准为报告财年末，未把价值滚动到参考行情日。"
    if observed_margin is None and base["margin"] is None:
        return dict(
            inputs=base,
            challenge=conditions,
            scenarios=[],
            base=None,
            heatmap={"growth": [], "wacc": [], "values": []},
            reverse={"growth": None, "price": base["reference_price"], "note": "缺少经营利润率"},
            basis=basis,
            limitation=limitation,
            status="missing",
            reason="缺少经营利润率，请补充假设。",
        )
    result = project(basis, base)
    discount_rates = [round(base["wacc"] + v, 6) for v in (-0.02, -0.01, 0, 0.01, 0.02)]
    terminal_rates = [round(base["terminal"] + v, 6) for v in (-0.01, -0.005, 0, 0.005, 0.01)]
    grid = []
    for discount_rate in discount_rates:
        line = []
        for terminal_growth in terminal_rates:
            if (
                BOUNDS["wacc"][0] <= discount_rate <= BOUNDS["wacc"][1]
                and BOUNDS["terminal"][0] <= terminal_growth <= BOUNDS["terminal"][1]
            ):
                varied = project(
                    basis, {**base, "wacc": discount_rate, "terminal": terminal_growth}
                )
            else:
                varied = None
            line.append(varied["price"] if varied else None)
        grid.append(line)
    scenarios = []
    for label, shift, margin_delta, risk in [
        ("谨慎", -0.04, -0.025, 0.01),
        ("基准", 0, 0, 0),
        ("乐观", 0.04, 0.025, -0.01),
    ]:
        scenario_inputs = dict(
            base,
            growth=max(-0.30, min(0.50, base["growth"] + shift)),
            margin=max(0.01, min(0.8, base["margin"] + margin_delta)),
            wacc=max(0.015, min(0.35, base["wacc"] + risk)),
        )
        scenarios.append(
            dict(name=label, inputs=scenario_inputs, result=project(basis, scenario_inputs))
        )
    reference_price_usd = base["reference_price"]
    reverse = dict(
        growth=None, price=reference_price_usd, note="输入同币种参考价格后反求五年收入增速。"
    )
    if result is None:
        reverse["note"] = "形成完整现金、证券、债务、收入与股数口径后才能计算。"
    elif reference_price_usd is not None:
        implied = solve_price(basis, base, "growth", reference_price_usd)
        if implied is not None:
            reverse.update(
                growth=implied, note="其余假设固定，反求使每股估值等于参考价的五年等速收入增长率。"
            )
        else:
            reverse["note"] = "参考价在模型可解价格范围之外（五年增速 −30% 至 50%）。"
    return dict(
        inputs=base,
        challenge=conditions,
        scenarios=scenarios,
        base=result,
        heatmap=dict(wacc=discount_rates, growth=terminal_rates, values=grid),
        reverse=reverse,
        basis=basis,
        limitation=limitation,
        status="ready" if result else "missing",
        reason="" if result else "缺少同期间债务、现金、有价证券、收入或期末股数。",
    )
