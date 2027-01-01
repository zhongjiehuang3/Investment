"""Investment private JSON API and static application."""

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from http.cookies import SimpleCookie
from http import HTTPStatus
from urllib.parse import urlsplit

import finance
import dispatch_load
from finance import Invalid
import portfolio
import storage as st
import strategy
import workbench
from worker import model_ready

STATIC = st.ROOT / "static"
ASSETS = {
    "style.css",
    "app.js",
    "language.js",
    "research-text.js",
    "research.js",
    "research.css",
    "workbench.js",
    "workbench.css",
    "mark.svg",
}
SESSION_TTL = 43200
PBKDF_ROUNDS = 600000


class HttpError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF_ROUNDS).hex()


def password(db, value, username=None):
    if not isinstance(value, str) or not 10 <= len(value) <= 512:
        raise Invalid("网站密码长度须为 10 至 512 个字符")
    accounts = [row[0] for row in db.execute("SELECT username FROM users LIMIT 2")]
    if len(accounts) > 1:
        raise Invalid("账户数量与私人工作区的单账户配置不一致")
    if accounts:
        existing = accounts[0]
    else:
        existing = None
    name = st.text_field(username if username is not None else existing or "owner", "账户", 254)
    if any(c.isspace() or not c.isprintable() for c in name):
        raise Invalid("账户名不能包含空格或控制字符")
    salt = secrets.token_hex(18)
    digest = derive(value, salt)
    if existing:
        db.execute("DELETE FROM sessions WHERE username=?", (existing,))
        db.execute(
            "UPDATE users SET username=?,salt=?,hash=? WHERE username=?",
            (name, salt, digest, existing),
        )
    else:
        db.execute("INSERT INTO users VALUES(?,?,?)", (name, salt, digest))
    db.execute("DELETE FROM failures")


def cookie_id(env):
    c = SimpleCookie()
    try:
        c.load(env.get("HTTP_COOKIE", ""))
        value = c["inv_session"].value
        if re.fullmatch(r"[a-f0-9]{64}", value):
            return hashlib.sha256(value.encode()).hexdigest()
        return ""
    except Exception:
        return ""


def cookie(token, age):
    return f"inv_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}" + (
        "" if os.environ.get("INV_DEV") == "1" else "; Secure"
    )


def principal(db, env):
    return db.execute(
        "SELECT * FROM sessions WHERE token=? AND expires>?", (cookie_id(env), time.time())
    ).fetchone()


def session_info(username=None, csrf=None, expires=None):
    if expires is not None:
        until = dt.datetime.fromtimestamp(expires, dt.timezone.utc)
    else:
        until = None
    return {
        "authenticated": username is not None,
        "username": username,
        "csrf": csrf,
        "expires_at": until.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if until
        else None,
        "server_time": dt.datetime.now(dt.timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z"),
    }


def login(env, data):
    name = st.text_field(data.get("username"), "账户", 254)
    secret = data.get("password")
    if not isinstance(secret, str) or not 1 <= len(secret) <= 512:
        raise HttpError(401, "Incorrect username or password")
    now = time.time()
    # Account-independent buckets limit guesses, including unknown usernames.
    bucket = hashlib.sha256(
        env.get("HTTP_X_REAL_IP", env.get("REMOTE_ADDR", "local")).encode()
    ).hexdigest()
    with st.session(True) as db:
        for key, limit in ((bucket, 10), ("all", 40)):
            r = db.execute("SELECT * FROM failures WHERE bucket=?", (key,)).fetchone()
            if r and r["since"] + 900 > now and r["count"] >= limit:
                raise HttpError(429, "Too many sign-in attempts. Please try again later.")
        u = db.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
        good = secrets.compare_digest(
            derive(secret, u["salt"] if u else "00" * 18), u["hash"] if u else "00" * 32
        )
        if good and u:
            token, csrf = secrets.token_hex(32), secrets.token_hex(24)
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), name, csrf, now + SESSION_TTL),
            )
            db.execute("DELETE FROM failures WHERE bucket=?", (bucket,))
            return session_info(name, csrf, now + SESSION_TTL), [
                ("Set-Cookie", cookie(token, SESSION_TTL))
            ]
        db.execute("DELETE FROM failures WHERE since<?", (now - 900,))
        for key in (bucket, "all"):
            db.execute(
                "INSERT INTO failures VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET count=failures.count+1",
                (key, now),
            )
    raise HttpError(401, "Incorrect username or password")


def state(db):
    company = st.company(db)
    account = portfolio.portfolio(db)
    quote = account["quote"]
    valuation = finance.valuation(
        company,
        reference=quote["price"] if quote and not quote["stale"] else None,
        reference_date=quote["date"] if quote and not quote["stale"] else None,
        research_at=st.utc(),
    )
    warnings = st.meta(db, "financial_warnings", [])
    report_age_days = (dt.date.today() - dt.date.fromisoformat(company["as_of"])).days
    if warnings:
        financial = "partial"
    elif report_age_days > 460:
        financial = "stale"
    else:
        financial = "ready"
    if warnings:
        financial_detail = "；".join(warnings)
    else:
        financial_detail = "五份原始年度披露，来源与报表项目逐项绑定。"
    last_research_job = db.execute(
        "SELECT status,message FROM jobs WHERE kind='research' ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    if last_research_job and last_research_job["status"] == "failed":
        financial, financial_detail = "failed", "最近刷新失败，继续展示上次核验的版本。"
    if not quote:
        market_status = "missing"
    elif quote["stale"]:
        market_status = "stale"
    else:
        market_status = "ready"
    last_market = db.execute(
        "SELECT status FROM jobs WHERE kind='market' ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    if last_market and last_market[0] == "failed":
        market_status = "failed"
    model_status = "unconfigured"
    model_detail = "尚未设置模型凭据，当前可使用资料采集、手动研究与确定性估值。"
    if model_ready():
        model_status, model_detail = (
            "configured",
            "服务端已配置，等待获准的模型调用。每日设有次数上限，每次最多 700 个输出 token。",
        )
        recent = db.execute(
            "SELECT output,updated_at FROM jobs WHERE kind='research' AND status IN ('done','partial') ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        if recent:
            note = st.load(recent["output"]).get("model_status", "")
            if "失败" in note or "已生成" in note:
                if "失败" in note:
                    model_status = "failed"
                else:
                    model_status = "ready"
                model_detail = note + " · " + recent["updated_at"]
    return dict(
        company=company,
        portfolio=account,
        valuation=valuation,
        snapshots=st.snapshot_list(db),
        jobs=[
            st.job_dict(r)
            for r in db.execute(
                "SELECT * FROM (SELECT * FROM jobs UNION ALL SELECT * FROM strategy_jobs) AS combined_jobs ORDER BY created_at DESC,id DESC LIMIT 60"
            )
        ],
        notes=[dict(r) for r in db.execute("SELECT * FROM notes ORDER BY rowid DESC LIMIT 150")],
        changes=[dict(r) for r in db.execute("SELECT * FROM changes ORDER BY rowid DESC LIMIT 50")],
        settings=st.meta(db, "settings", st.DEFAULTS),
        as_of=st.utc(),
        connections=dict(
            financial=dict(status=financial, detail=financial_detail),
            market=dict(
                status=market_status,
                detail=("AAPL、SPY 的共同收盘日 " + quote["date"] + "，来源为 Yahoo Finance。")
                if quote
                else "等待采集",
            ),
            model=dict(status=model_status, detail=model_detail),
        ),
    )


def new_hypothesis(db, data):
    ident = st.uid()
    source = st.link(data.get("source_url"), True)
    h = {
        k: st.text_field(data.get(k), label, n)
        for k, label, n in [
            ("title", "假设标题", 160),
            ("claim", "假设", 1500),
            ("indicator", "可观察指标", 1000),
            ("invalidation", "失效条件", 1000),
        ]
    }
    try:
        deadline = dt.date.fromisoformat(data["deadline"]).isoformat()
    except (ValueError, KeyError, TypeError):
        raise Invalid("请提供有效验证日期")
    h.update(
        id=ident,
        deadline=deadline,
        kind="用户假设",
        status="待验证",
        user_source=dict(
            id=ident,
            title="用户提交的原始来源",
            publisher="用户记录",
            url=source,
            retrieved_at=st.utc(),
            filed_at=None,
            period="用户指定",
            kind="待人工核验",
        ),
    )
    for key, label in (("evidence", "依据"), ("counterevidence", "反证")):
        h[key] = [dict(text=st.text_field(data.get(key), label, 1800), source_id=ident)]
    db.execute("INSERT INTO hypotheses VALUES(?,?)", (ident, st.dump(h)))
    st.change(db, "新增待验证假设", h["title"], ident)
    return {"id": ident}


def review(db, data):
    ident, sid = st.uid(), st.text_field(data.get("snapshot_id"), "快照", 40)
    row = db.execute("SELECT payload FROM snapshots WHERE id=?", (sid,)).fetchone()
    if not row:
        raise Invalid("找不到指定快照")
    h = data.get("hypothesis_id")
    if h not in [v["id"] for v in st.load(row[0])["company"]["hypotheses"]]:
        raise Invalid("该假设不属于此历史快照")
    outcome = data.get("outcome")
    if outcome not in ("confirmed", "contradicted", "inconclusive"):
        raise Invalid("未知验证状态")
    actual = st.text_field(data.get("actual"), "可观察事实", 4500)
    url = st.link(data.get("source_url"), outcome != "inconclusive")
    db.execute(
        "INSERT INTO reviews VALUES(?,?,?,?,?,?,?)", (ident, sid, h, actual, outcome, url, st.utc())
    )
    st.change(db, "新增复盘观察", actual[:100])
    return {"id": ident}


def settings(db, data):
    if not isinstance(data.get("enabled"), bool):
        raise Invalid("启用状态无效")
    scope = st.text_field(data.get("scope"), "研究范围", 200)
    scope = [x.strip() for x in re.split("[,，、\n]", scope) if x.strip()]
    if not 1 <= len(scope) <= 8 or any(len(x) > 80 for x in scope):
        raise Invalid("研究范围限 1 至 8 个对象，以逗号分隔")
    new = dict(enabled=data["enabled"], scope=",".join(scope))
    for key, high, low in [
        ("interval_hours", 8760, 1),
        ("daily_limit", 24, 0),
        ("model_daily_limit", 12, 0),
    ]:
        n = finance.number(data.get(key), key, low, high)
        if not n.is_integer():
            raise Invalid("频率与预算须为整数")
        new[key] = int(n)
    st.put(db, "settings", new)
    return new


def mutate(db, path, data, username=None):
    if path == "/api/decisions/model/rollback":
        try:
            current = strategy.adaptive.context(db, strategy.now())["version"]
            if not hmac.compare_digest(
                str(data.get("expected", "")), workbench.approval_token(current)
            ):
                raise strategy.Conflict("模型状态已有变化，请重新核对。")
            return workbench.public_record(
                strategy.rollback_model(db, data.get("reason"), username, current)
            )
        except strategy.Conflict as exc:
            raise HttpError(409, str(exc)) from None
    if path == "/api/decisions/generate":
        return {"id": strategy.generate(db)}
    if path == "/api/decisions/settings":
        if type(data.get("enabled")) is not bool:
            raise Invalid("自动研究开关须为布尔值")
        st.put(db, "strategy_enabled", data["enabled"])
        return strategy.settings(db)
    approval = re.fullmatch(r"/api/decisions/([0-9a-f]{24})/(approve|reject)", path)
    if approval:
        try:
            return workbench.public_record(
                strategy.review(db, approval[1], approval[2], data, username)
            )
        except KeyError:
            raise HttpError(404, "Decision not found") from None
        except strategy.Conflict as exc:
            raise HttpError(409, str(exc)) from None
    if path == "/api/valuation" or path == "/api/snapshots":
        company, quote = st.company(db), portfolio.quotes(db).get("AAPL")
        expected = data.get("expected_dataset")
        if expected is not None and expected not in (
            company["dataset_id"],
            company["source_fingerprint"],
        ):
            raise HttpError(409, "财报资料已更新，请重新读取并核对后保存")
        if "expected_hypotheses" in data and data["expected_hypotheses"] != [
            h["id"] for h in company["hypotheses"]
        ]:
            raise HttpError(409, "假设清单已变化，请刷新并核对后保存")
        if "expected_quote_id" in data and (
            not quote or quote["id"] != data["expected_quote_id"] or quote["stale"]
        ):
            raise HttpError(409, "参考行情已变化或过期，请重新核对")
        if quote and not quote["stale"]:
            price_usd = quote["price"]
        else:
            price_usd = None
        valuation = finance.valuation(
            company,
            data.get("inputs"),
            price_usd,
            reference_date=quote["date"] if price_usd else None,
            research_at=st.utc(),
        )
        if path.endswith("/valuation"):
            return valuation
        data["_reference"] = (
            quote
            if quote
            and valuation["inputs"]["reference_price"] == price_usd
            and price_usd is not None
            else {"price": valuation["inputs"]["reference_price"], "kind": "用户假设"}
        )
        return {"id": st.snapshot(db, data, company, valuation)}
    if path == "/api/jobs":
        return {"id": st.enqueue(db, data.get("query"), data.get("kind"))}
    cancel = re.fullmatch(r"/api/jobs/([0-9a-f]{24})/cancel", path)
    if cancel:
        table = (
            "strategy_jobs"
            if db.execute("SELECT 1 FROM strategy_jobs WHERE id=?", (cancel[1],)).fetchone()
            else "jobs"
        )
        if not db.execute(f"SELECT 1 FROM {table} WHERE id=?", (cancel[1],)).fetchone():
            raise HttpError(404, "Task not found")
        db.execute(
            f"UPDATE {table} SET status='cancelled',message='用户已取消',lease=NULL,lease_until=NULL,updated_at=? WHERE id=? AND status IN ('queued','running')",
            (st.utc(), cancel[1]),
        )
        if table == "strategy_jobs":
            dispatch_load.clear_bundle(db, cancel[1])
        return {"id": cancel[1]}
    if path == "/api/settings":
        return settings(db, data)
    if path == "/api/notes":
        ident = st.uid()
        db.execute(
            "INSERT INTO notes VALUES(?,?,?,?,?)",
            (
                ident,
                st.text_field(data.get("query"), "研究对象", 240),
                st.text_field(data.get("text"), "研究笔记", 8000),
                st.link(data.get("source_url")),
                st.utc(),
            ),
        )
        return {"id": ident}
    if path == "/api/hypotheses":
        return new_hypothesis(db, data)
    if path == "/api/reviews":
        return review(db, data)
    if path == "/api/trades":
        raise HttpError(410, "人工账本已归档。新模拟委托须从系统决策提交审批。")
    if path == "/api/backtest":
        return portfolio.backtest(db, data)
    raise HttpError(404, "API endpoint not found")


def parse_body(env):
    if env.get("CONTENT_TYPE", "").split(";")[0].strip() != "application/json":
        raise HttpError(415, "Only JSON requests are supported")
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
        if not 0 <= size <= 73000:
            raise HttpError(413, "Request too large")

        def invalid_float(x):
            raise ValueError(x)

        value = json.loads(env["wsgi.input"].read(size), parse_constant=invalid_float)
        if not isinstance(value, dict):
            raise ValueError("object")
        return value
    except (ValueError, UnicodeError, RecursionError):
        raise HttpError(400, "Invalid JSON")


def dispatch(env):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    hdr = []
    if method not in ("GET", "HEAD", "POST"):
        raise HttpError(405, "Invalid request method")
    if method in ("GET", "HEAD") and (path == "/" or path.startswith("/static/")):
        if path == "/":
            asset = "index.html"
        else:
            asset = path.removeprefix("/static/")
        if (path != "/" and asset not in ASSETS) or not (STATIC / asset).is_file():
            raise HttpError(404, "File not found")
        mime = {
            "js": "text/javascript",
            "css": "text/css",
            "html": "text/html",
            "svg": "image/svg+xml",
        }[asset.rsplit(".", 1)[-1]]
        return (STATIC / asset).read_bytes(), mime + "; charset=utf-8", hdr
    if path == "/healthz" and method in ("GET", "HEAD"):
        with st.session() as db:
            version = st.schema_version(db)
            last = st.meta(db, st.heartbeat_key())
            task = db.execute(
                """SELECT status,stage,attempts,updated_at,
                   (SELECT MAX(updated_at) FROM strategy_jobs WHERE status IN ('partial','done')) AS last_result
                   FROM strategy_jobs WHERE automatic=1 ORDER BY created_at DESC LIMIT 1"""
            ).fetchone()
        # A task issue must be visible without taking down the read-only UI.
        return (
            {
                "ok": version == 1,
                "schema": version,
                "worker_heartbeat": last,
                "last_auto": dict(task) if task else None,
            },
            None,
            hdr,
        )
    if not path.startswith("/api/"):
        raise HttpError(404, "Page not found")
    if method == "POST":
        origin = env.get("HTTP_ORIGIN")
        if origin and (
            urlsplit(origin).netloc != env.get("HTTP_HOST")
            or urlsplit(origin).scheme
            not in (("http", "https") if os.environ.get("INV_DEV") == "1" else ("https",))
        ):
            raise HttpError(403, "Invalid request origin")
        data = parse_body(env)
        if path == "/api/login":
            response, hdr = login(env, data)
            return response, None, hdr
    # Valuation and backtest accept POST bodies but only read the stored inputs.
    with st.session(method == "POST" and path not in ("/api/valuation", "/api/backtest")) as db:
        user = principal(db, env)
        if path == "/api/session" and method in ("GET", "HEAD"):
            if user:
                data = session_info(user["username"], user["csrf"], user["expires"])
            else:
                data = session_info()
            return data, None, hdr
        if not user:
            raise HttpError(401, "Sign in to your private research workspace")
        if method == "POST":
            if not hmac.compare_digest(env.get("HTTP_X_CSRF_TOKEN", ""), user["csrf"]):
                raise HttpError(403, "Session verification expired. Reload the page.")
            if path == "/api/logout":
                db.execute("DELETE FROM sessions WHERE token=?", (user["token"],))
                return session_info(), None, [("Set-Cookie", cookie("", 0))]
            return mutate(db, path, data, user["username"]), None, hdr
        if path == "/api/workspace":
            return workbench.view(db, model_ready()), None, hdr
        series = re.fullmatch(r"/api/validation/curve/([a-z0-9_]+)", path)
        if series:
            try:
                return workbench.curve(db, series[1]), None, hdr
            except KeyError:
                raise HttpError(404, "Equity series not found") from None
        if path == "/api/opportunities":
            return strategy.opportunities(db), None, hdr
        if path == "/api/decisions":
            return workbench.public_record(strategy.dashboard(db)), None, hdr
        archived = re.fullmatch(r"/api/decisions/([0-9a-f]{24})", path)
        if archived:
            try:
                return workbench.public_record(strategy.view(db, archived[1])), None, hdr
            except KeyError:
                raise HttpError(404, "Decision not found") from None
        if path == "/api/state":
            return state(db), None, hdr
        view = re.fullmatch(r"/api/snapshots/([0-9a-f]{24})/observations", path)
        if view:
            r = db.execute(
                "SELECT title,payload,created_at FROM snapshots WHERE id=?", (view[1],)
            ).fetchone()
            if not r:
                raise HttpError(404, "Snapshot not found")
            current = st.company(db)
            rows = portfolio.observations(st.load(r["payload"]), current, r["created_at"])
            return (
                {"snapshot_title": r["title"], "as_of": current["retrieved_at"], "rows": rows},
                None,
                hdr,
            )
        match = re.fullmatch(r"/api/snapshots/([0-9a-f]{24})", path)
        if match:
            r = db.execute("SELECT * FROM snapshots WHERE id=?", (match[1],)).fetchone()
            if not r:
                raise HttpError(404, "Snapshot not found")
            return (
                {
                    **st.load(r["payload"]),
                    **{k: r[k] for k in ("id", "title", "created_at", "price")},
                },
                None,
                hdr,
            )
        raise HttpError(404, "API endpoint not found")


def application(env, respond):
    status = 200
    try:
        value, mime, hdr = dispatch(env)
    except (Invalid, HttpError) as e:
        if isinstance(e, HttpError):
            status = e.status
        else:
            status = 422
        value, mime, hdr = {"error": str(e.message if isinstance(e, HttpError) else e)}, None, []
    except Exception as e:
        print("Investment request failure:", type(e).__name__, file=sys.stderr, flush=True)
        status, value, mime, hdr = (
            500,
            {"error": "The request failed. Your research records are safe."},
            None,
            [],
        )
    if mime:
        body = value
    else:
        body = st.dump(value).encode()
    headers = [
        ("Content-Type", mime or "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("X-Investment-App-Node", str(st.node_id())),
        ("Cache-Control", "private, no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
        ("X-Frame-Options", "DENY"),
        ("X-Robots-Tag", "noindex, nofollow"),
        (
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        ),
    ]
    respond(f"{status} {HTTPStatus(status).phrase}", headers + hdr)
    if env["REQUEST_METHOD"] != "HEAD":
        return [body]
    return []


if __name__ == "__main__":
    from waitress import serve

    st.initialize()
    serve(
        application,
        host="127.0.0.1",
        port=int(os.environ.get("INV_PORT", "19473")),
        threads=4,
        max_request_body_size=78000,
        max_request_header_size=16384,
        channel_timeout=35,
        ident="Investment",
    )
