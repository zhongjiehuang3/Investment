"""Persistent strategy proposals, source editions and human review for the paper account."""

import datetime as dt
import hashlib
from pathlib import Path
import re
import zlib
import decision_sources
import method_lab
import world_signals
import adaptive_learning as adaptive
import evidence_policy
import strategy_v2 as policy
from finance import Invalid
import storage as st
import strategy_book as book
import strategy_engine as engine
import strategy_learning as learning
from market import UTC, NY

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS strategy_editions(id TEXT PRIMARY KEY,created TEXT NOT NULL,payload BLOB NOT NULL)",
    """CREATE TABLE IF NOT EXISTS strategy_decisions(id TEXT PRIMARY KEY,edition TEXT NOT NULL REFERENCES strategy_editions(id),
       created TEXT NOT NULL,as_of TEXT,signature TEXT NOT NULL UNIQUE,book_key TEXT NOT NULL,payload TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS strategy_reviews(decision_id TEXT PRIMARY KEY REFERENCES strategy_decisions(id),
       status TEXT NOT NULL,at TEXT NOT NULL,reviewer TEXT NOT NULL,reason TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS strategy_orders(id TEXT PRIMARY KEY,decision_id TEXT NOT NULL REFERENCES strategy_decisions(id),
       symbol TEXT NOT NULL,side TEXT NOT NULL,quantity REAL NOT NULL CHECK(quantity>0),status TEXT NOT NULL,
       requested_at TEXT NOT NULL,reference_date TEXT NOT NULL,execution_day TEXT,price REAL,fee REAL,slippage REAL,
       reason TEXT NOT NULL, UNIQUE(decision_id,symbol))""",
    "CREATE TABLE IF NOT EXISTS strategy_holdings(symbol TEXT PRIMARY KEY,quantity REAL NOT NULL CHECK(quantity>=0))",
    """CREATE TABLE IF NOT EXISTS strategy_bars(symbol TEXT NOT NULL,day TEXT NOT NULL,price REAL NOT NULL,
       adjusted REAL NOT NULL,volume REAL,split REAL NOT NULL,PRIMARY KEY(symbol,day)) WITHOUT ROWID""",
    "CREATE TABLE IF NOT EXISTS strategy_marks(day TEXT PRIMARY KEY,cash REAL NOT NULL,equity REAL NOT NULL,spy REAL NOT NULL,spy_raw REAL NOT NULL)",
    """CREATE TABLE IF NOT EXISTS strategy_jobs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,query TEXT NOT NULL,dkey TEXT NOT NULL,
       status TEXT NOT NULL,stage INTEGER NOT NULL,attempts INTEGER NOT NULL,message TEXT NOT NULL,created_at TEXT NOT NULL,
       updated_at TEXT NOT NULL,available REAL NOT NULL,lease TEXT,lease_until REAL,output TEXT NOT NULL DEFAULT '{}',automatic INTEGER NOT NULL DEFAULT 0)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS active_strategy_job ON strategy_jobs(dkey) WHERE status IN ('queued','running')",
)
STAGES = ["读取证券目录", "核验发行人与行情", "登记资料版本", "复核组合与预测", "冻结待审方案"]
LIMIT = 3
_source = Path(__file__).resolve()
_release = _source.parent.name
APPROVAL_GATE = "investment/" + (_release if re.fullmatch(r"[0-9a-f]{16}", _release) else hashlib.sha256(_source.read_bytes()).hexdigest())


class Conflict(Invalid):
    pass


def now():
    return dt.datetime.now(UTC)


def initialize(db):
    method_lab.initialize(db)
    world_signals.initialize(db)
    _initialize_strategy(db)
    db.execute("""CREATE TRIGGER IF NOT EXISTS archive_manual_orders BEFORE INSERT ON trades
               BEGIN SELECT RAISE(ABORT,'manual account is read only'); END""")
    if not st.meta(db, "workspace_initialized"):
        when = now()
        bundle = unpack(db)
        world_signals.prime(db, bundle, when)
        method_lab.observe(db, bundle, when)
        generate(db, when, bundle)
        st.put(db, "workspace_initialized", engine.iso(when))


def _initialize_strategy(db):
    if st.meta(db, "decision_policy_schema") == 2:
        release_hold = st.meta(db, "paper_approval_hold_until") in (policy.POLICY["version"], APPROVAL_GATE)
        held = st.meta(db, "v2_release_hold", False) or release_hold
        if release_hold:
            db.execute("DROP TRIGGER IF EXISTS rollback_release_paper_hold")
            st.put(db, "paper_approval_hold_until", None)
        if held:
            db.execute("DROP TRIGGER IF EXISTS rollback_paper_approval_hold")
            st.put(db, "v2_release_hold", False)
        if held or st.meta(db, "deployed_paper_policy") != policy.POLICY["version"]:
            evidence_policy.initialize(db)
            for (
                row
            ) in db.execute("""SELECT DISTINCT d.id,d.payload FROM strategy_orders o JOIN strategy_decisions d
                    ON o.decision_id=d.id WHERE o.status='pending'""").fetchall():
                old = st.load(row["payload"])
                if (
                    old.get("policy", {}).get("period_sessions") == 63
                    and old.get("policy_version") != policy.POLICY["version"]
                ):
                    db.execute(
                        "UPDATE strategy_orders SET status='cancelled',reason='决策规则升级，须由新版本重新审批' WHERE decision_id=? AND status='pending'",
                        (row["id"],),
                    )
            migrate_edition(db, now())
            st.put(db, "deployed_paper_policy", policy.POLICY["version"])
        return
    adaptive.initialize(db)
    evidence_policy.initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS strategy_execution_opens(symbol TEXT NOT NULL,day TEXT NOT NULL,
                price REAL NOT NULL CHECK(price>0), observed_at TEXT NOT NULL,PRIMARY KEY(symbol,day)) WITHOUT ROWID""")
    book.initialize_forward(db)
    st.put(db, "v2_started", engine.iso(now()))
    st.put(db, "decision_policy_schema", 2)
    st.put(db, "deployed_paper_policy", policy.POLICY["version"])
    if st.meta(db, "strategy_schema") == 1:
        # Keep the legacy schema marker and all original balances, forecasts and proposals.
        migrate_edition(db, now())
        return
    for sql in SCHEMA:
        db.execute(sql)
    for table in ("strategy_editions", "strategy_decisions", "strategy_reviews", "strategy_marks"):
        for event in ("UPDATE", "DELETE"):
            db.execute(
                f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{event} BEFORE {event} ON {table} BEGIN SELECT RAISE(ABORT,'frozen strategy record'); END"
            )
    learning.initialize(db)
    t = now()
    st.put(db, "strategy_started", engine.iso(t))
    st.put(db, "strategy_cash", engine.POLICY["initial_cash"])
    st.put(db, "strategy_enabled", True)
    store(db, decision_sources.load_seed(), t)
    st.put(db, "strategy_schema", 1)


def migrate_edition(db, when):
    prior = unpack(db)
    seed = decision_sources.load_seed()
    at = engine.date_utc(seed["collected_at"])
    if (
        at
        and at <= when
        and seed["collected_at"] > prior["collected_at"]
        and set(book.pins(db)).issubset(seed["assets"])
    ):
        store(db, seed, when)
    else:
        generate(db, when, prior)


def unpack(db):
    row = db.execute(
        "SELECT payload FROM strategy_editions WHERE id=?", (st.meta(db, "strategy_edition"),)
    ).fetchone()
    return st.load(zlib.decompress(row[0]))


def store(db, bundle, when):
    raw = st.dump(bundle).encode()
    edition = st.stamp_id(bundle)
    db.execute(
        "INSERT OR IGNORE INTO strategy_editions VALUES(?,?,?)",
        (edition, bundle["collected_at"], zlib.compress(raw, 6)),
    )
    import_bars(db, bundle)
    adaptive.import_prices(db, bundle, when)
    st.put(db, "strategy_edition", edition)
    book.settle(db, when)
    learning.observe(db, when)
    advance(db, when)
    evidence_policy.check(db, bundle, when)
    world_signals.record(db, bundle, when)
    method_lab.observe(db, bundle, when)
    invalidate_evidence(db, bundle, when)
    return generate(db, when, bundle)


def import_bars(db, bundle):
    for s, asset in {**bundle["assets"], "SPY": bundle["benchmark"]}.items():
        adjusted_opens = dict(asset.get("opens", []))
        # Convert within one source edition. A later split must never change
        # the cash price of an already published historical paper execution.
        if adjusted_opens and not asset.get("stale"):
            db.executemany(
                "INSERT OR IGNORE INTO strategy_execution_opens VALUES(?,?,?,?)",
                (
                    (s, b[0], adjusted_opens[b[0]] * b[1] / b[2], bundle["collected_at"])
                    for b in asset.get("bars", [])
                    if len(b) == 5
                    and all(engine.valid(n) and n > 0 for n in (b[1], b[2], adjusted_opens.get(b[0])))
                ),
            )
        db.executemany(
            """INSERT INTO strategy_bars VALUES(?,?,?,?,?,?) ON CONFLICT(symbol,day) DO UPDATE SET
                  price=excluded.price,adjusted=excluded.adjusted,volume=excluded.volume,split=excluded.split""",
            (
                (s, *bar)
                for bar in asset.get("bars", [])
                if len(bar) == 5 and all(engine.valid(bar[i]) and bar[i] > 0 for i in (1, 2, 4))
            ),
        )


def mark_observations(db, bundle, when):
    import_bars(db, bundle)
    adaptive.import_prices(db, bundle, when)
    book.settle(db, when)
    learning.observe(db, when)
    advance(db, when)
    method_lab.observe(db, bundle, when)
    world_signals.record(db, bundle, when)


def invalidate_orders(db, when):
    model = adaptive.context(db, when).get("model_version")
    for row in db.execute("""SELECT DISTINCT d.id,d.payload FROM strategy_decisions d JOIN strategy_orders o
                       ON d.id=o.decision_id WHERE o.status='pending'""").fetchall():
        p = st.load(row["payload"])
        if (
            p.get("policy_version") == policy.POLICY["version"]
            and p.get("model_version") != model
            and any(x["quantity"] > 0 for x in p["positions"])
        ):
            db.execute(
                """UPDATE strategy_orders SET status='cancelled',reason='审批后概率模型已撤回或更替，需重新审批'
                            WHERE decision_id=? AND status='pending'""",
                (row["id"],),
            )


def advance(db, when):
    adaptive.advance(db, when)
    invalidate_orders(db, when)


def invalidate_evidence(db, bundle, when):
    control = evidence_policy.operating_control(db, when)
    for row in db.execute("""SELECT DISTINCT d.id,d.payload FROM strategy_decisions d JOIN strategy_orders o
                    ON d.id=o.decision_id WHERE o.status='pending'""").fetchall():
        p = st.load(row["payload"])
        if p.get("policy_version") != policy.POLICY["version"]:
            continue
        changed = {x["symbol"] for x in p["positions"] if x["quantity"] != 0}
        for c in p["candidates"]:
            s = c["symbol"]
            if s not in changed:
                continue
            h = evidence_policy.decision_chain(bundle, s, when, control) if s in bundle["assets"] else {}

            def key(hyp):
                return [hyp.get("state"), hyp.get("target"), (hyp.get("proof") or {}).get("accession")]

            if key(h) != key(c.get("chain") or {}):
                db.execute(
                    """UPDATE strategy_orders SET status='cancelled',reason='执行前出现新的经营证据或原依据失效，须重新审批'
                              WHERE decision_id=? AND status='pending'""",
                    (p["id"],),
                )
                break


def rollback_model(db, reason, actor, version):
    when = now()
    reason = st.text_field(reason, "回滚原因", 500)
    state = adaptive.context(db, when)
    if state["version"] != version or not (state.get("model_version") or state.get("shadow_version")):
        raise Conflict("待撤回的模型版本已变化，或当前尚无模型。")
    adaptive.rollback(db, when, actor, reason)
    invalidate_orders(db, when)
    return {"id": generate(db, when)}


def current_day(db, when):
    local = when.astimezone(NY)
    day = local.date() if local.time() >= dt.time(16, 20) else local.date() - dt.timedelta(days=1)
    return db.execute(
        "SELECT max(day) FROM strategy_bars WHERE symbol='SPY' AND day<=?", (day.isoformat(),)
    ).fetchone()[0]


def coverage(bundle):
    u = bundle["universe"]
    return dict(
        universe_size=u["total"],
        analyzed=len(bundle["assets"]),
        scope=u["scope"],
        updated_at=bundle["collected_at"],
        detail=u["detail"],
        directory_as_of=u["as_of"],
        rotated=u["rotated"],
        directory_stale=u.get("directory_stale", False),
        request_count=u.get("request_count"),
        request_cap=u.get("request_cap"),
        uncovered=u.get("uncovered_pins", []),
        event_selected=u.get("event_selected", []),
        event_coverage=u.get("event_coverage", {}),
        sources=[
            {"name": "SEC 证券目录", "url": u["url"]},
            {
                "name": "SEC 公司披露",
                "url": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
            },
            {"name": "SPY 日线", "url": bundle["benchmark"]["price_url"]},
        ],
    )


def generate(db, when=None, bundle=None):
    when = when or now()
    bundle = bundle or unpack(db)
    edition = st.meta(db, "strategy_edition")
    book_key = book.signature(db)
    validation = adaptive.context(db, when)
    validation["operating_control"] = evidence_policy.operating_control(db, when)
    # Include expiring evidence and the exact reference session, even if a request
    # reuses the last downloaded edition on a later trading day.
    states = [
        (s, evidence_policy.decision_chain(bundle, s, when, validation["operating_control"])["state"])
        for s in sorted(bundle["assets"])
    ]
    key = st.stamp_id(
        [
            "integrated-workspace",
            edition,
            book_key,
            policy.POLICY["version"],
            validation["version"],
            states,
            validation["operating_control"],
            current_day(db, when),
            when.date().isoformat(),
        ]
    )
    existing = db.execute("SELECT id FROM strategy_decisions WHERE signature=?", (key,)).fetchone()
    if existing:
        st.put(db, "strategy_latest", existing[0])
        return existing[0]
    day, candidates, series, _ = policy.research(bundle, when, validation)
    ledger = book.ledger(db, day)
    past = book.holdings(db)
    if (
        not day
        or bundle["benchmark"].get("stale")
        or bundle["universe"].get("uncovered_pins")
        or (when.astimezone(NY).date() - dt.date.fromisoformat(day)).days > engine.POLICY["max_age_days"]
    ):
        outcome, stop = None, "共同基准行情已过期、缺失或存在未覆盖持仓"
    elif not any(
        c.get("models")
        and c["status"] not in ("missing", "stale")
        or c["status"] == "risk_exit"
        and c["symbol"] in past
        for c in candidates
    ):
        outcome, stop = None, "本批没有取得足够的财务与行情证据"
    else:
        outcome, stop = policy.allocate(candidates, series, ledger)
    targets, risk = outcome if outcome else ({}, {})
    by = {c["symbol"]: c for c in candidates}
    positions = []
    for symbol in sorted(set(past) | {s for s, q in targets.items() if q}):
        c = by.get(symbol, {})
        old = past.get(symbol, 0)
        qty = targets.get(symbol, 0) if outcome else old
        side = engine.classify(old, qty)
        px = c.get("price")
        clocked = ledger["equity"] is not None and bool(ledger["equity"]) and px is not None
        weight = qty * px / ledger["equity"] if clocked else None
        positions.append(
            dict(
                symbol=symbol,
                name=c.get("name", symbol),
                action=side,
                quantity=qty - old,
                target_quantity=qty,
                current_weight=old * px / ledger["equity"] if clocked else None,
                target_weight=weight,
                quote=px,
                price_url=c.get("price_url"),
                reason=stop
                or c.get("reason", "")
                + ("。重新与现金和本批候选比较后调整仓位。" if side != "hold" else "。本次维持仓位。"),
            )
        )
        if c:
            c["weight"] = weight
    actions = {p["action"] for p in positions if p["action"] != "hold"}
    action = (
        "defer"
        if not outcome
        else "cash"
        if not positions
        else "hold"
        if not actions
        else next(iter(actions))
        if len(actions) == 1
        else "rebalance"
    )
    summaries = {
        "cash": "维持现金，本批候选在模型收益、证据与组合约束下未形成买入仓位。",
        "hold": "维持现有持仓，本次调仓的预期改善不足以覆盖风险与成本。",
        "defer": stop,
        "exit": "建议退出所列持仓，按统一机会成本重新分配资金。",
        "buy": "建议建立所列模拟仓位。",
        "increase": "建议增持所列模拟仓位。",
        "reduce": "建议降低所列持仓权重。",
        "rebalance": "建议在所列标的间调整模拟仓位。",
    }
    computed = sum(bool(c["models"]) for c in candidates)
    rationale = [
        f"本批核对 {len(candidates)} 家，{computed} 家得到可比较的双模型估值。缺项按未知处理。",
        "核验同比营收和经营利润，再检验经营假设对估值的影响。按 63 个交易日的超额概率、收益幅度、方差和调仓成本比较仓位。",
        "单独记录每个候选及其可能出错的原因。即使不买入，可估值候选仍进入前瞻验证。",
    ]
    if stop:
        rationale.insert(0, stop)
    identifier = st.uid()
    payload = dict(
        id=identifier,
        created_at=engine.iso(when),
        as_of=day,
        expires_at=engine.iso(when + dt.timedelta(hours=24)),
        action=action,
        summary=summaries[action],
        rationale=rationale,
        positions=positions,
        risk=risk,
        candidates=candidates,
        policy_version=policy.POLICY["version"],
        policy=policy.POLICY,
        model_version=validation.get("model_version"),
        calibration_version=validation["version"],
        coverage=coverage(bundle),
        edition=edition,
        book_at_generation={k: ledger[k] for k in ("cash", "equity", "as_of", "positions")},
        warnings=bundle.get("warnings", []) + ([] if not stop else [stop]),
    )
    db.execute(
        "INSERT INTO strategy_decisions VALUES(?,?,?,?,?,?,?)",
        (identifier, edition, engine.iso(when), day, key, book_key, st.dump(payload)),
    )
    st.put(db, "strategy_latest", identifier)
    adaptive.freeze(db, identifier, candidates, when)
    evidence_policy.freeze(db, identifier, candidates, when)
    method_lab.freeze(db, identifier, candidates, bundle, when)
    return identifier


def view(db, ident, when=None):
    row = db.execute("SELECT * FROM strategy_decisions WHERE id=?", (ident,)).fetchone()
    if not row:
        raise KeyError("找不到该决策")
    p = st.load(row["payload"])
    review = db.execute("SELECT * FROM strategy_reviews WHERE decision_id=?", (ident,)).fetchone()
    if review:
        status = review["status"]
        p.update(reviewed_at=review["at"], review_reason=review["reason"], reviewer=review["reviewer"])
    elif st.meta(db, "strategy_latest") != ident or row["book_key"] != book.signature(db):
        status = "superseded"
    elif p.get("policy_version") == policy.POLICY["version"] and (
        p["calibration_version"] != adaptive.context(db, when or now())["version"]
        or any(
            (c.get("chain") or {}).get("state") in ("applied", "neutral")
            and any(
                engine.date_utc(t) < (when or now())
                for t in (c["chain"]["proof"]["valid_until"], c["chain"].get("coverage_valid_until"))
                if t
            )
            for c in p["candidates"]
        )
    ):
        status = "superseded"
    elif (when or now()) >= engine.date_utc(p["expires_at"]) or current_day(db, when or now()) != p["as_of"]:
        status = "expired"
    else:
        status = "pending"
    p.update(
        status=status,
        can_approve=status == "pending" and p["action"] != "defer",
        can_reject=status == "pending",
    )
    p["executions"] = [
        dict(r)
        for r in db.execute(
            "SELECT symbol,status,execution_day,price,fee,reason FROM strategy_orders WHERE decision_id=? ORDER BY symbol",
            (ident,),
        )
    ]
    return p


def review(db, ident, action, data, username, when=None):
    when = when or now()
    p = view(db, ident, when)
    status = "approved" if action == "approve" else "rejected"
    if p["status"] == status:
        return p
    if p["status"] != "pending" or (action == "approve" and not p["can_approve"]):
        raise Conflict("这份方案已处理、已过期或当前不可执行。请重新读取。")
    reason = st.text_field(data.get("reason") or "", "拒绝理由", 500, action == "reject")
    at = engine.iso(when)
    db.execute("INSERT INTO strategy_reviews VALUES(?,?,?,?,?)", (ident, status, at, username, reason))
    if action == "approve":
        for pos in p["positions"]:
            q = pos["quantity"]
            if not q:
                continue
            db.execute(
                """INSERT INTO strategy_orders(id,decision_id,symbol,side,quantity,status,requested_at,reference_date,reason)
                      VALUES(?,?,?,?,?,'pending',?,?,'已批准，等待下一交易日执行价格核验')""",
                (st.uid(), ident, pos["symbol"], "buy" if q > 0 else "sell", abs(q), at, p["as_of"]),
            )
    return view(db, ident, when)


def settings(db, when=None):
    day = (when or now()).date().isoformat()
    used = db.execute(
        "SELECT count(*) FROM strategy_jobs WHERE substr(created_at,1,10)=?", (day,)
    ).fetchone()[0]
    return dict(
        enabled=st.meta(db, "strategy_enabled", True),
        used_today=used,
        daily_limit=LIMIT,
        frequency="纽约工作日 16:40 后每日一次。持仓、待成交和前瞻跟踪按需更新。",
    )


def enqueue(db, auto=False, when=None, observation_only=False):
    when = when or now()
    row = db.execute("SELECT id FROM strategy_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone()
    if row:
        return row[0]
    if settings(db, when)["used_today"] >= LIMIT:
        raise Invalid("今日策略资料任务预算已用完（UTC 每日三批）")
    ident = st.uid()
    at = engine.iso(when)
    db.execute(
        """INSERT INTO strategy_jobs(id,kind,query,dkey,status,stage,attempts,message,created_at,updated_at,available,automatic)
            VALUES(?,'strategy',?,?,'queued',0,0,'等待后台领取',?,?,0,?)""",
        (
            ident,
            "观察已批准的模拟账本" if observation_only else "更新机会与策略资料",
            "strategy:observe" if observation_only else "strategy:research",
            at,
            at,
            int(auto),
        ),
    )
    st.assign_job(db, ident, auto)
    return ident


def schedule(db, when):
    local = when.astimezone(NY)
    if (
        local.weekday() >= 5
        or local.time() < dt.time(16, 40)
        or st.meta(db, "strategy_last_auto") == local.date().isoformat()
    ):
        return
    cfg = settings(db, when)
    if (
        cfg["used_today"] >= LIMIT
        or not cfg["enabled"]
        and not (
            book.pins(db)
            or method_lab.observations_due(db, when, limit=1)
            or db.execute("""SELECT 1 FROM adaptive_forecasts f LEFT JOIN adaptive_outcomes o
                USING(symbol,as_of) WHERE o.symbol IS NULL LIMIT 1""").fetchone()
            or db.execute(
                "SELECT 1 FROM strategy_forecasts f WHERE NOT EXISTS(SELECT 1 FROM strategy_outcomes o WHERE (o.decision_id,o.symbol)=(f.decision_id,f.symbol)) LIMIT 1"
            ).fetchone()
        )
    ):
        return
    enqueue(db, True, when, observation_only=not cfg["enabled"])
    st.put(db, "strategy_last_auto", local.date().isoformat())


def opportunities(db):
    row = db.execute(
        "SELECT payload FROM strategy_decisions WHERE id=?", (st.meta(db, "strategy_latest"),)
    ).fetchone()
    p = st.load(row[0])
    selected = p["coverage"].get("event_selected", [])
    candidates = {c["symbol"]: c for c in p["candidates"]}
    items = []
    for s in selected:
        c = candidates.get(s, {})
        h = c.get("chain") or {}
        proof = h.get("proof")
        items.append(
            dict(
                symbol=s,
                name=c.get("name"),
                state=h.get("state"),
                reason=h.get("reason"),
                hypothesis=h.get("hypothesis"),
                proof=proof,
                model_status=c.get("reason"),
            )
        )
    return dict(
        collected=p["coverage"]["updated_at"], items=items, coverage=p["coverage"].get("event_coverage", {})
    )


def dashboard(db):
    import strategy_replay

    when = now()
    latest = view(db, st.meta(db, "strategy_latest"), when)
    hist = []
    for r in db.execute("SELECT id FROM strategy_decisions ORDER BY rowid DESC LIMIT 40"):
        p = view(db, r[0], when)
        hist.append({k: p[k] for k in ("id", "created_at", "as_of", "action", "status", "summary")})
    b = book.ledger(db, current_day(db, when))
    perf = book.performance(db)
    b["performance"] = perf
    b["forward_v2"] = book.forward_report(db)
    observed = adaptive.context(db, when)
    observed = {
        k: v for k, v in observed.items() if not k.startswith("_") and k not in ("model", "challenger")
    }
    observed["operating"] = evidence_policy.stats(db, when)
    excess = perf["annualized_excess"]
    observed["rows"].append(
        dict(
            name="扣费组合相对 SPY",
            value="样本不足" if excess is None else f"{excess:.2%} / 年",
            detail=f"已记录 {perf['periods']} 个前瞻收盘区间，满 252 个才报告日超额收益均值年化和 HAC 区间。"
            + (
                f" 95% 区间 {perf['interval'][0]:.2%} 至 {perf['interval'][1]:.2%}。"
                if excess is not None
                else ""
            ),
        )
    )
    row = db.execute("SELECT * FROM strategy_jobs ORDER BY rowid DESC LIMIT 1").fetchone()
    return dict(
        latest=latest,
        history=hist,
        book=b,
        policy=policy.POLICY,
        learning=observed,
        replay=strategy_replay.report(),
        coverage=latest["coverage"],
        settings=settings(db, when),
        job=st.job_dict(row) if row else None,
    )
