"""Prospective, immutable 63-session observations. All returns are decimal USD price returns."""

import bisect
import datetime as dt
import math
import re
from contextlib import contextmanager
from statistics import mean, median, stdev

from market import NY, UTC
from strategy_engine import POLICY, date_utc, session_at, valid

RULE = "prospective-63-v1"
HORIZON = 63
YEAR_SESSIONS = 252
TRAIN_PERIODS = 8
TEST_PERIODS = 8
MAX_CORRECTION = 0.03
# On a fixed $10,000 reference notional: $0.50 + 1 bp commission + 5 bp slippage per side.
ROUND_TRIP_COST = 2 * (0.50 / 10_000 + 0.0001 + 0.0005)
MIN_EXTRA_IMPROVEMENT = 0.0010
T_95_DF7 = 1.895
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,14}")


def _time(when):
    if not isinstance(when, dt.datetime) or when.utcoffset() is None:
        raise ValueError("观察时刻必须包含时区")
    return (
        when.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    )


def _rows(db, query, args=()):
    result = db.execute(query, args)
    names = [field[0] for field in result.description]
    return (dict(zip(names, row)) for row in result)


@contextmanager
def _atomic(db):
    # Composes with a transaction held by the caller, including on an autocommit connection.
    db.execute("SAVEPOINT strategy_learning")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO strategy_learning")
        raise
    finally:
        db.execute("RELEASE SAVEPOINT strategy_learning")


def initialize(db):
    statements = (
        """CREATE TABLE IF NOT EXISTS strategy_forecast_sets(
            decision_id TEXT PRIMARY KEY, predicted_at TEXT NOT NULL, policy TEXT NOT NULL,
            rule TEXT NOT NULL, count INTEGER NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS strategy_forecasts(
            decision_id TEXT NOT NULL REFERENCES strategy_forecast_sets(decision_id), symbol TEXT NOT NULL,
            name TEXT NOT NULL, status TEXT NOT NULL, raw_annual REAL NOT NULL, issued_annual REAL,
            alt_annual REAL, beta REAL, benchmark_annual REAL NOT NULL,
            PRIMARY KEY(decision_id,symbol))""",
        """CREATE TABLE IF NOT EXISTS strategy_review_windows(
            decision_id TEXT PRIMARY KEY REFERENCES strategy_forecast_sets(decision_id),
            anchor_day TEXT NOT NULL, end_day TEXT NOT NULL, observed_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS strategy_forecast_entries(
            decision_id TEXT NOT NULL, symbol TEXT NOT NULL, entry_day TEXT NOT NULL, observed_at TEXT NOT NULL,
            PRIMARY KEY(decision_id,symbol),
            FOREIGN KEY(decision_id,symbol) REFERENCES strategy_forecasts(decision_id,symbol))""",
        """CREATE TABLE IF NOT EXISTS strategy_forecast_targets(
            decision_id TEXT NOT NULL, symbol TEXT NOT NULL, exit_day TEXT NOT NULL, observed_at TEXT NOT NULL,
            PRIMARY KEY(decision_id,symbol),
            FOREIGN KEY(decision_id,symbol) REFERENCES strategy_forecasts(decision_id,symbol))""",
        """CREATE TABLE IF NOT EXISTS strategy_outcomes(
            decision_id TEXT NOT NULL, symbol TEXT NOT NULL, entry_day TEXT NOT NULL, exit_day TEXT NOT NULL,
            observed_at TEXT NOT NULL, stock_entry REAL NOT NULL, stock_exit REAL NOT NULL,
            bench_entry REAL NOT NULL, bench_exit REAL NOT NULL, stock_return REAL NOT NULL,
            bench_return REAL NOT NULL, common_surprise REAL, residual_error REAL,
            PRIMARY KEY(decision_id,symbol),
            FOREIGN KEY(decision_id,symbol) REFERENCES strategy_forecasts(decision_id,symbol))""",
        """CREATE TABLE IF NOT EXISTS strategy_forecast_price_attempts(
            symbol TEXT NOT NULL, attempted_at TEXT NOT NULL, PRIMARY KEY(symbol,attempted_at))""",
        "CREATE INDEX IF NOT EXISTS strategy_forecast_time ON strategy_forecast_sets(predicted_at,decision_id)",
    )
    with _atomic(db):
        for statement in statements:
            db.execute(statement)


def _annual(number):
    return number if valid(number) and number >= -1 else None


def _period(annual):
    if annual is None or annual < -1:
        return None
    return (
        -1.0
        if annual == -1
        else math.expm1(math.log1p(annual) * HORIZON / YEAR_SESSIONS)
    )


def freeze(db, decision_id, candidates, when):
    """Freeze all modelled alternatives once, irrespective of allocation. Return original sample count."""
    stamp = _time(when)
    if decision_id is None or not str(decision_id).strip():
        raise ValueError("决策编号不能为空")
    decision_id = str(decision_id)
    with _atomic(db):
        # Claim the ID before inspecting inputs, so concurrent or retried decisions cannot add candidates.
        inserted = db.execute(
            "INSERT INTO strategy_forecast_sets VALUES(?,?,?,?,0) ON CONFLICT(decision_id) DO NOTHING",
            (decision_id, stamp, POLICY["version"], RULE),
        )
        if not inserted.rowcount:
            return db.execute(
                "SELECT count FROM strategy_forecast_sets WHERE decision_id=?",
                (decision_id,),
            ).fetchone()[0]
        count = 0
        for candidate in candidates:
            raw = _annual(candidate.get("raw_return"))
            if raw is None:
                continue
            symbol = candidate.get("symbol", "")
            if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
                raise ValueError("可估值候选缺少有效证券代码")
            dates = candidate.get("dates") or {}
            for key in ("published_at", "valuation_at", "research_at"):
                if dates.get(key) is not None:
                    known = date_utc(dates[key])
                    if known is None or known > when:
                        raise ValueError("候选使用了预测时刻之后或时区不明的资料")
            if (
                dates.get("quote_date")
                and session_at(dates["quote_date"], 16, 20) > when
            ):
                raise ValueError("候选使用的收盘价在预测时尚不可用")
            beta = candidate.get("beta")
            db.execute(
                "INSERT INTO strategy_forecasts VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    decision_id,
                    symbol,
                    str(candidate.get("name") or symbol),
                    str(candidate.get("status") or ""),
                    raw,
                    _annual(candidate.get("expected_return")),
                    _annual(candidate.get("alt_return")),
                    beta if valid(beta) else None,
                    POLICY["benchmark_return"],
                ),
            )
            count += 1
        db.execute(
            "UPDATE strategy_forecast_sets SET count=? WHERE decision_id=?",
            (count, decision_id),
        )
    return count


def _positive(number):
    return valid(number) and number > 0


def _target(days, start):
    end = start + HORIZON
    if end >= len(days):
        return None
    # A large interruption in the benchmark source leaves the horizon unverified.
    for left, right in zip(days[start:end], days[start + 1 : end + 1]):
        if (dt.date.fromisoformat(right) - dt.date.fromisoformat(left)).days > 7:
            return None
    return days[end]


def _closed_through(when):
    latest = when.astimezone(NY).date()
    if session_at(latest.isoformat(), 16, 20) > when:
        latest -= dt.timedelta(days=1)
    return latest.isoformat()


def _anchor(days, moment):
    day0 = moment.astimezone(NY).date()
    index = bisect.bisect_left(days, day0.isoformat())
    if index < len(days) and session_at(days[index], 9, 30) <= moment:
        index += 1
    if index == len(days) or (dt.date.fromisoformat(days[index]) - day0).days > 7:
        return None
    return index


def _prices(db, symbol, floor, until):
    return dict(
        db.execute(
            "SELECT day,adjusted FROM strategy_bars WHERE symbol=? AND day BETWEEN ? AND ? ORDER BY day",
            (symbol, floor, until),
        )
    )


def _pending(db, stamp, for_write=False):
    return list(
        _rows(
            db,
            """
        SELECT f.*,s.predicted_at,CASE WHEN e.observed_at<=? THEN e.entry_day END AS entry_day,
               CASE WHEN t.observed_at<=? THEN t.exit_day END AS exit_day FROM strategy_forecasts f
        JOIN strategy_forecast_sets s USING(decision_id)
        LEFT JOIN strategy_forecast_entries e USING(decision_id,symbol)
        LEFT JOIN strategy_forecast_targets t USING(decision_id,symbol)
        LEFT JOIN strategy_outcomes o USING(decision_id,symbol)
        WHERE s.predicted_at<=? AND (o.observed_at IS NULL OR o.observed_at>?)
        AND (?=0 OR (o.observed_at IS NULL AND COALESCE(e.observed_at,'')<=? AND COALESCE(t.observed_at,'')<=?))
        ORDER BY s.predicted_at,f.decision_id,f.symbol""",
            (stamp, stamp, stamp, stamp, int(for_write), stamp, stamp),
        )
    )


def _first_common(days, anchor, benchmark, stock):
    return next(
        (
            day
            for day in days[anchor:]
            if _positive(benchmark[day]) and _positive(stock.get(day))
        ),
        None,
    )


def due_symbols(db, when, limit=10):
    """Read tickers needing source work, reusing the entry and exit registered for their forecast."""
    stamp = _time(when)
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        raise ValueError("到期行情名额必须为非负整数")
    pending = _pending(db, stamp) if limit else []
    if not pending:
        return []
    floor = (
        date_utc(pending[0]["predicted_at"]).date() - dt.timedelta(days=8)
    ).isoformat()
    until = _closed_through(when)
    benchmark = _prices(db, "SPY", floor, until)
    days = list(benchmark)
    due = {}
    stocks = {}
    for f in pending:
        symbol = f["symbol"]
        if symbol in due:
            continue
        anchor = _anchor(days, date_utc(f["predicted_at"]))
        if anchor is None or _target(days, anchor) is None:
            continue
        if symbol not in stocks:
            stocks[symbol] = _prices(db, symbol, floor, until)
        stock = stocks[symbol]
        entry = f["entry_day"] or _first_common(days, anchor, benchmark, stock)
        if entry is None:
            due[symbol] = f["predicted_at"]
            continue
        i = bisect.bisect_left(days, entry)
        if i == len(days) or days[i] != entry:
            continue
        end = f["exit_day"] or _target(days, i)
        missing_stock = not _positive(stock.get(entry)) or not _positive(stock.get(end))
        if (
            end
            and _positive(benchmark.get(entry))
            and _positive(benchmark.get(end))
            and missing_stock
        ):
            due[symbol] = f["predicted_at"]
    recent = _time(when - dt.timedelta(days=30))
    attempts = {
        s: (last, count)
        for s, last, count in db.execute(
            """
        SELECT symbol,MAX(attempted_at),COUNT(*) FROM strategy_forecast_price_attempts
        WHERE attempted_at BETWEEN ? AND ? GROUP BY symbol""",
            (recent, stamp),
        )
    }
    ready = []
    for symbol, predicted_at in due.items():
        last, count = attempts.get(symbol, ("", 0))
        cooldown = (0, 1, 2, 4, 7)[min(count, 4)]
        if last and date_utc(last) + dt.timedelta(days=cooldown) > when:
            continue
        ready.append((last, predicted_at, symbol))
    return [row[2] for row in sorted(ready)[: min(limit, 10)]]


def mark_due_attempts(db, symbols, when):
    """Mark only symbols actually requested upstream, irrespective of request success."""
    stamp = _time(when)
    unique = list(dict.fromkeys(symbols))
    if len(unique) > 10 or any(
        not isinstance(s, str) or not SYMBOL.fullmatch(s) for s in unique
    ):
        raise ValueError("到期行情尝试应包含最多十个有效证券代码")
    with _atomic(db):
        db.executemany(
            "INSERT OR IGNORE INTO strategy_forecast_price_attempts VALUES(?,?)",
            ((symbol, stamp) for symbol in unique),
        )


def observe(db, when):
    """Freeze newly complete outcomes. Both endpoints use one split-adjusted price basis."""
    stamp = _time(when)
    with _atomic(db):
        pending = _pending(db, stamp, for_write=True)
        if not pending:
            return 0
        floor = (
            date_utc(pending[0]["predicted_at"]).date() - dt.timedelta(days=8)
        ).isoformat()
        until = _closed_through(when)
        benchmark = _prices(db, "SPY", floor, until)
        days = list(benchmark)
        if not days:
            return 0
        stock_prices = {}
        new = 0
        for f in pending:
            moment = date_utc(f["predicted_at"])
            anchor = _anchor(days, moment)
            if anchor is None:
                continue
            market_end = _target(days, anchor)
            if market_end is not None:
                db.execute(
                    "INSERT OR IGNORE INTO strategy_review_windows VALUES(?,?,?,?)",
                    (f["decision_id"], days[anchor], market_end, stamp),
                )
            symbol = f["symbol"]
            if symbol not in stock_prices:
                stock_prices[symbol] = _prices(db, symbol, floor, until)
            stock = stock_prices[symbol]
            entry = f["entry_day"]
            if entry is None:
                entry = _first_common(days, anchor, benchmark, stock)
                if entry is None:
                    continue
                db.execute(
                    "INSERT INTO strategy_forecast_entries VALUES(?,?,?,?)",
                    (f["decision_id"], symbol, entry, stamp),
                )
            i = bisect.bisect_left(days, entry)
            if i == len(days) or days[i] != entry:
                continue
            end = f["exit_day"]
            if end is None:
                end = _target(days, i)
                if end is None:
                    continue
                db.execute(
                    "INSERT INTO strategy_forecast_targets VALUES(?,?,?,?)",
                    (f["decision_id"], symbol, end, stamp),
                )
            # Re-read both endpoints on the same basis. A later split can change previously published levels.
            endpoints = (
                stock.get(entry),
                stock.get(end),
                benchmark.get(entry),
                benchmark.get(end),
            )
            if not all(_positive(value) for value in endpoints):
                continue
            entry_stock, end_stock, entry_spy, end_spy = endpoints
            realized = end_stock / entry_stock - 1
            spy = end_spy / entry_spy - 1
            common = (
                None
                if f["beta"] is None
                else f["beta"] * (spy - _period(f["benchmark_annual"]))
            )
            residual = (
                None if common is None else realized - _period(f["raw_annual"]) - common
            )
            db.execute(
                "INSERT INTO strategy_outcomes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f["decision_id"],
                    symbol,
                    entry,
                    end,
                    stamp,
                    *endpoints,
                    realized,
                    spy,
                    common,
                    residual,
                ),
            )
            new += 1
    return new


def _pct(number):
    return f"{number * 100:+.2f}%" if number is not None else "待观察"


def _row(name, value, detail):
    return {"name": name, "value": value, "detail": detail}


def _loss(group, shift):
    losses = []
    for f in group:
        predicted = _period(f["raw_annual"] + shift)
        if predicted is None:
            return None
        losses.append(abs(f["stock_return"] - f["common_surprise"] - predicted))
    return mean(losses)


def summary(db, when):
    """Read only forecasts, calendars and outcomes that were already recorded by this instant."""
    stamp = _time(when)
    sets = list(
        _rows(
            db,
            """
        SELECT s.*, w.anchor_day,w.end_day FROM strategy_forecast_sets s
        LEFT JOIN strategy_review_windows w ON w.decision_id=s.decision_id AND w.observed_at<=?
        WHERE s.predicted_at<=? AND s.count>0 ORDER BY s.predicted_at,s.decision_id""",
            (stamp, stamp),
        )
    )
    observations = list(
        _rows(
            db,
            """
        SELECT f.*,o.entry_day,o.exit_day,o.observed_at,o.stock_return,o.bench_return,o.common_surprise,o.residual_error
        FROM strategy_outcomes o JOIN strategy_forecasts f USING(decision_id,symbol)
        JOIN strategy_forecast_sets s USING(decision_id)
        WHERE s.predicted_at<=? AND o.observed_at<=? ORDER BY o.exit_day,f.decision_id,f.symbol""",
            (stamp, stamp),
        )
    )
    count = sum(s["count"] for s in sets)
    groups = {}
    for observation in observations:
        groups.setdefault(observation["decision_id"], []).append(observation)
    # Take earliest disjoint windows in order, before looking at successes or errors, including incomplete cohorts.
    slots = []
    first_test_forecast = None
    boundary = ""
    for s in sets:
        if (s["rule"], s["policy"]) != (RULE, POLICY["version"]):
            continue
        if s["anchor_day"] is None:
            break
        if s["anchor_day"] <= boundary:
            continue
        group = groups.get(s["decision_id"], [])
        complete = len(group) == s["count"] and all(
            f["entry_day"] == s["anchor_day"]
            and f["exit_day"] == s["end_day"]
            and f["residual_error"] is not None
            for f in group
        )
        slots.append(group if complete else None)
        if len(slots) == TRAIN_PERIODS + 1:
            first_test_forecast = s["predicted_at"]
        boundary = s["end_day"]
        if len(slots) == TRAIN_PERIODS + TEST_PERIODS:
            break
    train, test = slots[:TRAIN_PERIODS], slots[TRAIN_PERIODS:]
    train_n, test_n = (
        sum(g is not None for g in train),
        sum(g is not None for g in test),
    )
    calibration = None
    base_loss = trial_loss = lower_bound = net_gain = None
    wins = 0
    correction = 0.0
    timely = False
    if train_n == TRAIN_PERIODS:
        residual = median(mean(f["residual_error"] for f in group) for group in train)
        calibration = max(
            -MAX_CORRECTION, min(MAX_CORRECTION, residual * YEAR_SESSIONS / HORIZON)
        )
        timely = first_test_forecast is not None and all(
            f["observed_at"] <= first_test_forecast for group in train for f in group
        )
    if calibration is not None and test_n == TEST_PERIODS and timely:
        raw = [_loss(group, 0.0) for group in test]
        corrected = [_loss(group, calibration) for group in test]
        if all(value is not None for value in corrected):
            base_loss, trial_loss = mean(raw), mean(corrected)
            gains = [a - b - ROUND_TRIP_COST for a, b in zip(raw, corrected)]
            wins, net_gain = sum(g > 0 for g in gains), mean(gains)
            lower_bound = net_gain - T_95_DF7 * stdev(gains) / math.sqrt(TEST_PERIODS)
            if net_gain >= MIN_EXTRA_IMPROVEMENT and wins >= 7 and lower_bound > 0:
                correction = calibration
    rows = [
        _row(
            "可估值候选",
            f"{len(observations)} / {count} 已到期核验",
            "每次决策同时冻结获选、未买入、未过门槛和存在估值分歧的可计算候选。",
        ),
        _row(
            "预测期",
            "63 个 SPY 交易日",
            "预测之后才开盘的首个共同交易日，以收盘为起点。按 SPY 交易日推后 63 日取同日收盘。任一端缺价继续等待。均用美元拆股可比价格，不含股息。",
        ),
        _row(
            "不重叠观察期",
            f"训练 {train_n}/8 · 样本外 {test_n}/8",
            "按时间固定最早 8 期训练和其后 8 期验证。每期候选等权，各期等权，期间互不重叠。整批资料不齐保留原槽位。",
        ),
        _row(
            "校准门槛",
            "13 基点成本 + 10 基点改善",
            "每 1 万美元往返手续费与滑点折算 13 基点，用作误差改善门槛。样本外平均改善扣成本后至少 10 基点，至少 7/8 期扣成本后改善，单侧 95% t 近似下界须为正。",
        ),
    ]
    waiting = sum(
        s["count"] - len(groups.get(s["decision_id"], [])) for s in sets if s["end_day"]
    )
    if waiting:
        rows.append(
            _row(
                "到期窗口待补行情",
                f"{waiting} 项",
                "所在决策的 SPY 比较窗已满。继续核对股票的首个共同交易日和到期日，候选保留在原观察批次。",
            )
        )
    if observations:
        latest = observations[-1]
        rows.append(
            _row(
                f"最近到期 · {latest['symbol']}",
                _pct(latest["stock_return"]),
                f"{latest['entry_day']} 至 {latest['exit_day']}，同期 SPY {_pct(latest['bench_return'])}。",
            )
        )
        rows.append(
            _row(
                "当时预测 / 实际价格回报",
                f"{_pct(_period(latest['issued_annual']))} / {_pct(latest['stock_return'])}",
                f"同一 63 日口径，原始模型 {_pct(_period(latest['raw_annual']))}，两种模型的均值代理 {_pct(_period(latest['alt_annual']))}，当时 SPY 假设 {_pct(_period(latest['benchmark_annual']))}。",
            )
        )
        rows.append(
            _row(
                "市场意外 / 个体残差",
                f"{_pct(latest['common_surprise'])} / {_pct(latest['residual_error'])}",
                "市场项为冻结的 beta ×（SPY 实际收益 − 当时的基准收益假设）。余差为股票实际收益扣原预测及市场项。企业假设需另验财报和经营指标。",
            )
        )
    if calibration is not None:
        rows.append(
            _row(
                "训练期候选修正",
                _pct(calibration),
                "每期先取候选的平均残差，再取八期中位数，按 252/63 线性年化，绝对修正上限 3 个百分点。",
            )
        )
        if first_test_forecast is not None and not timely:
            rows.append(
                _row(
                    "训练资料可用时刻",
                    "样本外开始后才齐备",
                    "第一个样本外预测发出时训练观测尚不可用，保留这次对照，校准继续为零。",
                )
            )
    if base_loss is not None:
        rows.append(
            _row(
                "样本外绝对误差 · 原始 / 校准",
                f"{_pct(base_loss)} / {_pct(trial_loss)}",
                f"季度误差。扣成本后的平均改善 {_pct(net_gain)}，{wins}/8 期为正，单侧 95% 近似下界 {_pct(lower_bound)}。",
            )
        )
    headline = "前瞻样本尚不足，未来年化收益代理修正为零。"
    if len(slots) == TRAIN_PERIODS + TEST_PERIODS:
        headline = "固定验证窗口资料未齐或未达到预设门槛，未来年化收益代理修正为零。"
    if correction:
        headline = (
            f"固定样本外对照达到预设门槛，后续决策年化收益代理修正 {_pct(correction)}。"
        )
    rows.append(
        _row(
            "不确定性",
            "价格检验",
            "八个样本外期间仍受共同冲击、单一行情来源、退市与报价缺失影响。近似区间依赖跨期误差假设。修正仅用于后续决策。",
        )
    )
    return {
        "count": count,
        "matured": len(observations),
        "summary": headline,
        "rows": rows,
        "correction": correction,
    }
